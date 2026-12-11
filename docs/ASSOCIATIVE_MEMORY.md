# Associative memory and method transfer

The default vector encoder uses deterministic word and character n-gram hashing.
It is lexical, not a trained semantic model. The bounded recall combines ordinary
lexical matches, vector similarity and one-hop associations. Each result keeps the
original memory ID, source, status, scope and a retrieval explanation. Similarity
does not establish causality or truth.

Optional semantic retrieval: install the optional embeddings extra, install a
compatible sentence-transformer model locally, then set EVERGOST_EMBEDDING_MODEL
to its existing local directory. The runtime never downloads a model and disables
custom model code. A configured model that fails to load produces an error rather
than silently claiming semantic recall. Example commands:

    python -m pip install ".[embeddings]"
    python -m evergost associate "calibration" --scope project:demo

The candidate set is capped at 256 memories (recent plus lexical candidates).
Vectors are computed locally and not retained in a second persistent index.
Forgetting a memory therefore removes its eligibility immediately. This first
implementation is not an exhaustive ANN index for a large corpus.

Cross-project transfer requires a user-approved abstract method. It never
automatically opens another project's raw memories. Only the explicit method,
its scope, source, conditions and limits may be recalled in a different project.
A matching topic tag is a candidate analogy to validate, not proof.

    python -m evergost transfer --scope project:alpha --method "Measure the baseline first" --applicability "Comparable experiments" --limitations "Same protocol required" --tag calibration --source "fixture:transfer"
    python -m evergost transfers calibration --scope project:beta

The ordinary research and personalized reaction pipelines reserve context for
relevant feedback and one approved transferable method. Generic reaction mode
does not read personal memory. All examples are synthetic.
