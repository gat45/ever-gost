# Progression, not imitation

Every research report contains deterministic process metrics: calls, documents
retrieved and cited, failed retrievals, revision, second critique, unresolved
critique and governance verdict. None establishes factual accuracy or novelty.

The user can separately rate a finished response (0–4 each):
goal alignment, evidence quality, novelty and usefulness. An original response
can receive a higher rating than a literal imitation.

    python -m evergost grade RUN_ID --cohort demo-v1 --goal 4 --evidence 3 --novelty 2 --usefulness 4 --source fixture:rating
    python -m evergost progress --scope project:demo --cohort demo-v1 --window 5

The local web interface supports both actions. Ratings are explicitly reported
by the user and retain the original run ID, source, timestamp and cohort.
Repeating the current rating deduplicates. A changed assessment is retained and
the most recent assessment per run is used. Missing ratings do not count as
success. Deleting a research run also deletes its ratings by foreign key.
Memory forgetting conservatively deletes derived runs, including their ratings.

The report compares two complete windows only when their cohort and known
single model match. The delta is descriptive, not a causal demonstration of
learning; comparable held-out cases and matched conditions are still required.
Old runs without model metadata cannot be used for that comparison. All
examples are synthetic; no measured improvement is claimed.
