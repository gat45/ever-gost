"""Read-only interview audit and explicit proposals about work/decision preferences.

No psychological diagnosis or inferred sensitive attributes. Coverage describes
reviewed decision rules, not the completeness of a person's personality.
Questions are templates, not independent LLM outputs.
"""
from .goals import bounded_text

# Ordered by expected usefulness for goal-directed research. The ordering is
# a product design assumption, not a measured information-gain ranking.
AXES = (
    ("next_move", "Quand un résultat est correct mais ne répond pas encore au but final, qu'est-ce qui te fait choisir la prochaine piste : le plus gros obstacle, l'expérience qui apporte le plus d'information, ou une occasion inattendue ? Donne un exemple.",
     "Choisir la prochaine investigation sans simplement suivre une TODO.",
     ("stay_on_target", "deepen_research")),
    ("curiosity", "Qu'est-ce qui déclenche le plus ta curiosité : une anomalie, une contradiction, une possibilité d'optimisation, ou une analogie avec un autre projet ? Comment choisis-tu de creuser ?",
     "Comprendre la génération et le tri des nouvelles hypothèses.",
     ("deepen_research",)),
    ("tradeoff", "Si une solution rapide est moins fiable qu'une solution lente, à partir de quel écart de qualité, de coût ou de temps changes-tu de stratégie ?",
     "Apprendre les arbitrages, pas seulement la préférence pour des preuves.",
     ("verify_evidence", "quality_unmeasured")),
    ("failure", "Quand plusieurs expériences échouent, comment décides-tu de persister, de changer d'approche ou d'abandonner temporairement une piste ?",
     "Distinguer persévérance, réorientation et arrêt.",
     ("correct_error",)),
    ("completion", "À quel moment considères-tu qu'un projet est terminé : objectif atteint, preuve reproduite, limites comprises, ou absence de nouvelle piste rentable ?",
     "Apprendre les critères de clôture.",
     ("verify_evidence", "execute_requested")),
    ("initiative", "Quand tu donnes un objectif à une IA, quelles décisions peut-elle prendre seule dans le cadre autorisé, et lesquelles veux-tu garder pour toi ?",
     "Clarifier les limites d'initiative sans créer de nouvelles permissions.",
     ("execute_requested",)),
    ("contradiction", "Si une mesure fiable contredit ton intuition, comment veux-tu que l'IA t'expose le désaccord et propose de départager les explications ?",
     "Apprendre la forme utile d'une contradiction argumentée.",
     ("verify_evidence", "correct_error")),
    ("transfer", "Lorsque deux projets ont un problème qui se ressemble, quels indices te suffisent pour réutiliser une idée de l'un dans l'autre, et quand refuses-tu cette analogie ?",
     "Éviter le mélange de projets tout en conservant le transfert utile.",
     ("recover_context",)),
    ("motivation", "Dans un projet personnel, qu'est-ce qui te satisfait le plus : comprendre un mécanisme, obtenir un résultat inédit, créer un outil utile, ou améliorer ce qui existe ? Qu'est-ce qui départage ces objectifs ?",
     "Comprendre la motivation déclarée sans la déduire d'un comportement isolé.",
     ()),
    ("learning", "Quand tu découvres un sujet nouveau, préfères-tu partir du fonctionnement global, des preuves concrètes, du code ou des mathématiques ? Dans quels cas changes-tu d'ordre ?",
     "Adapter la méthode d'apprentissage et le niveau d'explication.",
     ("deepen_research",)),
    ("collaboration", "Qu'est-ce qui te fait préférer une collaboration à un travail indépendant ? Quels critères te font accorder ou retirer ta confiance dans un partenaire ?",
     "Comprendre les préférences de collaboration déclarées.",
     ()),
    ("communication", "Dans quelles situations veux-tu une réponse très courte, et dans lesquelles veux-tu les détails, les objections et toutes les sources ?",
     "Distinguer une consigne locale d'une préférence durable.",
     ("reduce_verbosity",)),
)
_BY_ID = {axis[0]: axis for axis in AXES}
PREFIX = "profile:"


def audit_profile(store, scope="global", limit=3):
    """Report unconfirmed dimensions and select bounded questions, without writes."""
    scope = bounded_text(scope, "scope", 256)
    if type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError("limit must be between 1 and 5")
    profile = store.profile(scope)
    active = {row["rule"]: row for row in profile["preferences"]}
    proposed = store.observations("proposed")
    applicable = [row for row in proposed if row["scope"] in ("global", scope)]
    dimensions, questions = [], []
    for ident, question, reason, related in AXES:
        rule = PREFIX + ident
        current = active.get(rule)
        pending = [row for row in applicable if row["rule"] == rule]
        signals = [{"rule": name, "source": active[name]["source"]} for name in related if name in active]
        # An accepted explicit interview answer is required to mark a decision
        # dimension documented. A related preference is not a full answer.
        status = "confirmed_answer" if current else "pending_review" if pending else "unresolved"
        row = {"id": ident, "status": status, "reason": reason, "related_confirmed_preferences": signals}
        if current:
            row["source"] = current["source"]
            row["observation_id"] = current["observation_id"]
        if pending:
            row["pending_observation_ids"] = [p["id"] for p in pending]
        dimensions.append(row)
        if status == "unresolved" and len(questions) < limit:
            questions.append({"id": ident, "question": question, "why": reason})
    return {"scope": scope, "profile_version": profile["version"], "dimensions": dimensions,
            "questions": questions, "question_method": "ordered_scenario_templates",
            "confirmed_count": sum(row["status"] == "confirmed_answer" for row in dimensions),
            "pending_count": sum(row["status"] == "pending_review" for row in dimensions),
            "total_dimensions": len(dimensions), "fidelity_status": "not_measured",
            "note": "Unresolved means no reviewed answer in this database, not that the person lacks a trait. "
                    "Questions are optional. No clinical or sensitive profiling. "
                    "The caller should omit a question already answered in known history."}


def propose_answer(store, dimension, reply, source, scope="global"):
    """Save an explicit user response as a proposal; review remains separate."""
    if not isinstance(dimension, str) or dimension not in _BY_ID:
        raise ValueError("Unknown interview dimension")
    reply = bounded_text(reply, "reply", 8000)
    source = bounded_text(source, "source", 1024)
    scope = bounded_text(scope, "scope", 256)
    ident = store.add_observations([{"rule": PREFIX + dimension,
        "context": _BY_ID[dimension][1], "correction": reply,
        "source": source, "scope": scope, "kind": "interview",
        "reason": "Explicit answer supplied by caller; requires local review."}])[0]
    return {"observation_id": ident, "status": "proposed", "dimension": dimension,
            "scope": scope, "note": "Use the existing review command to accept or reject this proposal."}
