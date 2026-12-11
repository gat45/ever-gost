# Goal-aware memory — design and evidence, 2026-12-11

## Research cross-check

- DCPM, latent intentions and cognitive hierarchy: https://arxiv.org/abs/2606.09483 (reported benchmark findings, not reproduced).
- The Horizon Gap, distinction between long horizon, long context and persistent memory: https://arxiv.org/abs/2608.06663.
- Letta core memory always present: https://github.com/letta-ai/skills/blob/main/letta/agent-development/references/memory-architecture.md.
- Graphiti temporal record fields: https://github.com/getzep/graphiti/blob/main/graphiti_core/edges.py. Reported temporal retrieval and project assignment issues: https://github.com/getzep/graphiti/issues/1625 and https://github.com/getzep/graphiti/issues/1841. An upstream issue is not proof every backend is affected.
- Memora, outdated memory and forgetting-aware accuracy: https://arxiv.org/abs/2604.20006.
- PerMemBench, selective personalized storage: https://arxiv.org/abs/2605.25535.
- LongMemEval: https://arxiv.org/abs/2410.10813 and https://github.com/xiaowu0162/longmemeval.
- LongMemEval-V2, workflow knowledge, premise awareness and environment experience: https://github.com/xiaowu0162/LongMemEval-V2 and https://huggingface.co/datasets/xiaowu0162/longmemeval-v2.
- Community accounts (anecdotal, not controlled benchmarks): https://www.reddit.com/r/LocalLLaMA/comments/1r25chl/finally_got_my_local_agent_to_remember_stuff/ and https://www.reddit.com/r/LocalLLaMA/comments/1wl3828/what_are_you_all_using_for_long_term/.

## Decision

Use an explicit, bounded, project-scoped core brief in existing SQLite storage, not a second vector database. Keep the six fields separate: objective, subgoals, resources, constraints, unknowns, success criteria. Inject by scope before lexical retrieval. No automatic promotion from chat, reports, retrieved documents or model output. Preserve frozen predictions; never treat a revised prediction on a revealed case as a blind test. A new brief changes its revision, and in-progress research must stop for review rather than silently combine different goals. Goal text is untrusted data and never grants authorization or execution capability.

## Evaluation

Synthetic regression tests check persistence, exact scope, generic baseline isolation, provenance, update/clear/purge, goal citation and stale-run rejection. They cannot establish semantic goal alignment. Next evaluation: sample independent held-out reports from multiple benign projects, provide a dated snapshot excluding future replies, compare generic vs episodic-only vs project-brief-conditioned predictions using the same model, and freeze before revealing the user's reaction. Measure primary-intent coverage, unsupported assumptions, cross-project contamination, alignment to explicit objectives, new useful investigation proposals, and completion-criteria awareness. Keep human judgments separate from literal text match. Run repeated trials and report denominators and uncertainty. Private project briefs and personal examples must stay out of public repositories.

## Limits

The selected scope and confirmed brief are supplied by the user; no automatic objective discovery, corpus-wide chronological filtering, semantic validator, remote connector deployment or model training is claimed. The papers and repositories are design references, not reproduced performance claims.
