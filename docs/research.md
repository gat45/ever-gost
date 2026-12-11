# Research foundations

- Generative Agents: https://arxiv.org/abs/2304.03442 — memory, reflection, planning.
- Generative Agent Simulations of 1,000 People: https://arxiv.org/abs/2411.10109 — evaluate against human test-retest consistency; reported 85% relative accuracy on survey responses, not general cognitive fidelity.
- MemGPT: https://arxiv.org/abs/2310.08560 — hierarchical memory.

## Next experiments
Compare generic LLM, retrieval-only, and personalized decision retrieval on held-out tasks. Record decision agreement, evidence quality, uncertainty calibration, and correction retention. Use chronological splits to avoid leakage. Keep personal data local. The current CLI is a memory prototype, not an autonomous agent. Planned adapters: local inference and memLLM; no external actions without explicit authorization.
