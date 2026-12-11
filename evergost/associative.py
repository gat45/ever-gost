"""Bounded local vector recall and one-hop associative retrieval.

The default vectors are lexical feature hashes, not semantic embeddings.
An explicitly configured local sentence-transformer supplies semantic vectors.
No vector data is persisted separately, so deletion cannot leave a vector index
containing forgotten memories. Nothing is sent to an external embedding service.
"""
import hashlib
import math
import os
from functools import lru_cache
from pathlib import Path

from .memory import _tokens

DIM = 512
MAX_CANDIDATES = 256
EXCLUDED = ("strategy_feedback", "transfer_method", "run_rating")


def _unit(values):
    result = [float(x) for x in values]
    if not 1 <= len(result) <= 8192 or not all(math.isfinite(x) for x in result):
        raise ValueError("Invalid embedding")
    norm = math.hypot(*result)
    if not math.isfinite(norm):
        raise ValueError("Invalid embedding norm")
    return [x / norm for x in result] if norm else result


def _dot(a, b):
    if len(a) != len(b):
        raise ValueError("Embedding dimensions changed")
    return max(-1.0, min(1.0, sum(x*y for x, y in zip(a, b))))


def lexical_vector(text):
    """Deterministic word and character-gram feature hashing."""
    vector = [0.0] * DIM
    for word in sorted(_tokens(text[:12000])):
        if len(word) < 3:
            continue
        token = "^" + word + "$"
        features = [("w:" + word, 2.0)]
        features += [("g:" + token[i:i+3], 0.5) for i in range(len(token)-2)]
        for feature, weight in features:
            digest = hashlib.blake2b(feature.encode(), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "little") % DIM
            vector[index] += weight if digest[4] & 1 else -weight
    return _unit(vector)


@lru_cache(maxsize=2)
def _load_encoder(path):
    try:
        from sentence_transformers import SentenceTransformer
    except ImportError as exc:
        raise ValueError("Install the optional embeddings dependency first") from exc
    # An installed local directory is required. Never download or execute
    # repository-provided custom Python code.
    try:
        return SentenceTransformer(path, local_files_only=True, trust_remote_code=False)
    except Exception as exc:
        raise ValueError("Could not load the explicitly configured local embedding model") from exc


def configured_encoder():
    value = os.environ.get("EVERGOST_EMBEDDING_MODEL", "").strip()
    if not value:
        return None
    path = Path(value).expanduser().resolve()
    if not path.is_dir():
        raise ValueError("EVERGOST_EMBEDDING_MODEL must point to an existing local directory")
    model = _load_encoder(str(path))

    def encode(texts):
        try:
            return model.encode(texts, batch_size=16, show_progress_bar=False,
                                convert_to_numpy=True).tolist()
        except Exception as exc:
            raise ValueError("Local embedding inference failed") from exc
    return encode


def associative_recall(store, query, scope="global", limit=5, *, encoder=None,
                       use_local=True):
    """Retrieve original evidence, optionally expanding one similarity hop.

    An injected encoder is useful for tests. The result marks why each item
    was selected. A vector similarity is not a factual or causal relationship.
    """
    if not isinstance(query, str) or not isinstance(scope, str):
        raise ValueError("Query and scope must be text")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Recall limit must be between 1 and 100")
    if not query.strip():
        return []
    lexical = [r for r in store.recall(query, scope, limit=min(100, max(limit, 16)))
               if r["kind"] not in EXCLUDED]
    recent = [dict(r) for r in store.db.execute(
        """SELECT * FROM eg_memories WHERE scope IN (?,?)
           AND kind NOT IN ('archived','strategy_feedback','transfer_method','run_rating')
           ORDER BY id DESC LIMIT ?""", ("global", scope, MAX_CANDIDATES))]
    candidates = {r["id"]: r for r in lexical}
    for r in recent:
        if len(candidates) >= MAX_CANDIDATES:
            break
        candidates.setdefault(r["id"], r)
    if not candidates:
        return []
    rows = list(candidates.values())
    if encoder is None and use_local:
        encoder = configured_encoder()
    mode = "local_embedding" if encoder else "lexical_vector"
    texts = [query[:12000]] + [r["content"][:12000] for r in rows]
    raw = encoder(texts) if encoder else [lexical_vector(t) for t in texts]
    if len(raw) != len(texts):
        raise ValueError("Embedding batch length mismatch")
    vectors = [_unit(v) for v in raw]
    q, memory = vectors[0], vectors[1:]
    similarities = [_dot(q, v) for v in memory]
    # Keep lexical matches and add vector neighbours. With no local semantic
    # encoder, avoid claiming semantic matches or accepting weak collisions.
    direct_threshold = 0.45 if encoder else 0.45
    lexical_ids = {r["id"] for r in lexical}
    order = sorted(range(len(rows)), key=lambda i: (similarities[i], rows[i]["id"]), reverse=True)
    seeds = [i for i in order if rows[i]["id"] in lexical_ids or similarities[i] >= direct_threshold]
    related = {}
    for i in seeds[:3]:
        for j in order:
            if i == j or j in seeds or similarities[j] < 0.10:
                continue
            relation = _dot(memory[i], memory[j])
            if relation >= 0.75 and (j not in related or relation > related[j][0]):
                related[j] = (relation, rows[i]["id"])
    selected = []
    # Preserve the existing lexical ranking while allowing a semantic candidate
    # to enter even when several lexical hits already exist.
    direct = [i for i in order if similarities[i] >= direct_threshold]
    indices = []
    if direct:
        indices.append(direct[0])
    indices.extend(next(i for i, r in enumerate(rows) if r["id"] == old["id"]) for old in lexical)
    indices.extend(direct)
    indices = list(dict.fromkeys(indices))
    if related and limit > 1:
        indices = indices[:limit-1]
        indices.append(max(related, key=lambda j: (related[j][0], similarities[j], rows[j]["id"])))
    for i in indices[:limit]:
        row = dict(rows[i])
        row["retrieval"] = {"mode": mode, "similarity": round(similarities[i], 6),
                            "reason": "association" if i in related else
                            "lexical" if row["id"] in lexical_ids else "vector"}
        if i in related:
            row["retrieval"].update({"via_memory_id": related[i][1],
                                     "relation_similarity": round(related[i][0], 6)})
        selected.append(row)
    return selected
