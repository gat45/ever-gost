# Learning from explicit feedback

A different answer can be more useful, accurate or original than imitation.
Evaluate factual support, goal alignment, novelty and outcomes independently
of reaction prediction.

Record explicit situation, method, outcome, lesson, source and scope:

    python -m evergost learn --scope project:demo --situation "Calibration" --method "Method A" --outcome failed --lesson "Measure the baseline first" --source "fixture:feedback-1"
    python -m evergost lessons "Calibration" --scope project:demo

Examples are synthetic. Store only explicit human reports, not a model's
self-assessment. Outcomes are useful, mixed, failed or unresolved. Identical
records deduplicate; competing outcomes remain distinct. Up to three lessons
enter subsequent research and reaction context. Exact project feedback is
eligible without lexical overlap; unrelated projects remain isolated.
Existing memory forgetting and purge apply.

The authenticated loopback web interface offers the same learning form. Select
“Donner un retour” on an existing research run to prefill the project, situation
and run reference. The user supplies the method, reported outcome and lesson.
The local API provides POST /api/learn and GET /api/lessons; both require the
existing session token and local origin. No background collection is performed.

The research pipeline rechecks a revised answer before governance. Unresolved
flaws in the second critique force REVISE, even if governance says ACCEPT.
Reports expose exploration alternatives and open questions.

This is contextual learning, not model-weight training or proof of improved
model behavior. The user must submit feedback; future work includes importing
reviewed experience from conversation history and prospective evaluation.
The reaction path is still a separate hypothesis-only prediction.
