# Behavioral evaluation backlog

The earlier retrospective 2/8 result and flagged-policy 9/9 are not independent fidelity measurements. Neither is used as a score for the raw-situation predictor.

## Implemented in 0.3

- [x] Predict a likely reply, objections, next actions and explorations from a raw situation through a real model interface.
- [x] Preserve source status, request hashes and explicit uncertainty; allow abstention.
- [x] Exclude context from unrelated projects when its scope is supplied.
- [x] Provide a generic mode that never reads personal memory or context.
- [x] Provide read-only MCP stdio tools, including a prepare → host model → validate path.
- [x] Freeze predictions before receiving actual replies; preserve originals and reject duplicate samples.
- [x] Report pending cases without manufacturing agreement scores; pair modes only on the same raw situation.
- [x] Exercise the host-model bridge on a private pilot; retain an initial context failure and its development retest.

## Implementation tasks
- [ ] Retrieve related project memories with provenance and suggest relevant reuse.
- [ ] Generate alternative hypotheses and cross-domain analogies, explicitly distinguishing hypotheses from evidence.
- [ ] Propose next experiments after successful validation.
- [ ] Identify missing source URLs and missing measurements.
- [ ] Suggest collaboration options without contacting third parties.
- [ ] Model completion criteria and unresolved questions.
- [ ] Compare generic and personalized predictions against actual replies across independent held-out cases.
- [ ] Measure semantic agreement using user-confirmed assessments, with sufficient sample size and uncertainty.
- [ ] Enforce chronological retrieval isolation automatically; current callers must use history snapshots.
- [ ] Deploy an authenticated remote MCP connector if remote access becomes necessary; stdio currently relies on local process access.
- [ ] Validate prediction quality longitudinally with user-confirmed examples.

Keep private examples outside the public repository. Do not treat synthetic tests as personal fidelity evidence.
