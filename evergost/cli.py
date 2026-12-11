"""Command line for importing, reviewing, researching and evaluating locally."""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from . import __version__
from .analysis import analyze
from .evaluation import (chronological_split, compare_predictions, export_dpo_preferences,
                         load_cases, score_predictions)
from .importers import import_markdown, load_conversations
from .llm import LocalLLM, ModelError
from .memory import Store
from .sources import discovery_urls
from .workflow import Runner


def _json_file(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(20 * 1024 * 1024 + 1)
    if len(raw) > 20 * 1024 * 1024:
        raise ValueError("JSON file exceeds 20 MiB")
    return json.loads(raw.decode("utf-8-sig"))


def _text_file(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(200_001)
    if len(raw) > 200_000:
        raise ValueError("Text file exceeds 200000 bytes")
    return raw.decode("utf-8-sig")


def _output(value):
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _write_private(path, value):
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Refuse accidental overwrite of an existing dataset or database.
    with target.open("x", encoding="utf-8") as stream:
        target.chmod(0o600)
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def _model_options(parser):
    parser.allow_abbrev = False
    parser.add_argument("--base-url", default=os.environ.get("EVERGOST_BASE_URL", "http://127.0.0.1:8080/v1"))
    parser.add_argument("--model", default=os.environ.get("EVERGOST_MODEL", "local"))
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument("--allow-private-network", action="store_true",
                        help="Explicitly allow the selected RFC1918 IPv4 model endpoint")
    parser.add_argument("--api-key-env", default="EVERGOST_API_KEY" if "EVERGOST_API_KEY" in os.environ else None,
                        help="Name of the environment variable holding the API key; never the key itself")
    parser.add_argument("--allow-remote-host", help="Explicit exact DNS host for a remote HTTPS model endpoint")


def _model(args):
    return LocalLLM(base_url=args.base_url, model=args.model, timeout=args.timeout, max_tokens=args.max_tokens,
                    allow_private_network=args.allow_private_network, api_key_env=args.api_key_env,
                    allow_remote_host=args.allow_remote_host)


def parser():
    p = argparse.ArgumentParser(description="Ever-Gost: personal research with traceable memory")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--db", default=os.environ.get("EVERGOST_DB", str(Path.home() / ".ever-gost.sqlite")))
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="Initialize the local database and show counts")
    sub.add_parser("migrate-legacy", help="Import prototype tables as memories and unconfirmed proposals")
    a = sub.add_parser("import", help="Import conversations and propose preferences")
    a.add_argument("file"); a.add_argument("--format", default="auto", choices=("auto", "json", "jsonl", "chatgpt"))
    a.add_argument("--no-analyze", action="store_true"); a.add_argument("--semantic", action="store_true")
    _model_options(a)
    a = sub.add_parser("import-markdown", help="Import a local memellm corpus with provenance")
    a.add_argument("path")
    a = sub.add_parser("import-memellm", help="Import a memellm schema-1 snapshot")
    a.add_argument("file")
    a = sub.add_parser("import-bundle", help="Import scoped evidence without accepting preferences")
    a.add_argument("file")
    a = sub.add_parser("model-check", help="Identify the selected local model without reading personal memory")
    _model_options(a)
    a.set_defaults(model=os.environ.get("EVERGOST_MODEL"))
    a.add_argument("--completion", action="store_true", help="Also send a fixed harmless test prompt")
    a = sub.add_parser("observations", help="Inspect proposed, accepted or rejected corrections")
    a.add_argument("--status", choices=("proposed", "accepted", "rejected"))
    a = sub.add_parser("observe", help="Record one explicit preference proposal")
    for field in ("rule", "context", "correction", "source"):
        a.add_argument("--" + field, required=True)
    a.add_argument("--scope", default="global"); a.add_argument("--polarity", choices=("support", "oppose"), default="support")
    a = sub.add_parser("review", help="Accept or reject an extracted preference")
    a.add_argument("id", type=int)
    choice = a.add_mutually_exclusive_group(required=True)
    choice.add_argument("--accept", action="store_true"); choice.add_argument("--reject", action="store_true")
    a.add_argument("--scope"); a.add_argument("--reason", default="")
    a = sub.add_parser("profile", help="Show explicitly confirmed preferences")
    a.add_argument("--scope", default="global")
    a = sub.add_parser("interview", help="Audit decision preferences and suggest questions")
    a.add_argument("--scope", default="global"); a.add_argument("--limit", type=int, default=3)
    a = sub.add_parser("interview-answer", help="Propose an explicit answer for later review")
    a.add_argument("dimension"); a.add_argument("reply"); a.add_argument("--source", required=True)
    a.add_argument("--scope", default="global")
    a = sub.add_parser("goal", help="Manage explicitly confirmed project objectives locally")
    goals = a.add_subparsers(dest="goal_command", required=True)
    for action in ("set", "show", "clear"):
        g = goals.add_parser(action)
        g.add_argument("--scope", required=True)
        if action == "set":
            g.add_argument("file", help="JSON project brief confirmed by the user")
            g.add_argument("--source", required=True)
    a = sub.add_parser("learn", help="Record an explicit, scoped user report of a useful or failed strategy")
    a.add_argument("--scope", required=True)
    for field in ("situation", "method", "lesson", "source"):
        a.add_argument("--" + field, required=True)
    a.add_argument("--outcome", required=True, choices=("useful", "mixed", "failed", "unresolved"))
    a = sub.add_parser("lessons", help="Inspect relevant strategy feedback locally")
    a.add_argument("query"); a.add_argument("--scope", default="global"); a.add_argument("--limit", type=int, default=3)
    a = sub.add_parser("associate", help="Inspect local vector and associative recall")
    a.add_argument("query"); a.add_argument("--scope", default="global"); a.add_argument("--limit", type=int, default=5)
    a = sub.add_parser("transfer", help="Approve an abstract method for reuse across projects")
    a.add_argument("--scope", required=True)
    for field in ("method", "applicability", "limitations", "source"):
        a.add_argument("--" + field, required=True)
    a.add_argument("--tag", action="append", required=True)
    a = sub.add_parser("transfers", help="Inspect relevant cross-project methods")
    a.add_argument("query"); a.add_argument("--scope", required=True)
    a = sub.add_parser("remember", help="Add a memory with its source")
    a.add_argument("text"); a.add_argument("--source", required=True)
    a.add_argument("--scope", default="global"); a.add_argument("--kind", default="episodic")
    a.add_argument("--status", default="observed")
    a = sub.add_parser("recall"); a.add_argument("query"); a.add_argument("--scope", default="global")
    a.add_argument("--limit", type=int, default=5)
    a = sub.add_parser("forget", help="Delete memory and invalidate derived research checkpoints")
    choice = a.add_mutually_exclusive_group(required=True)
    choice.add_argument("--memory", type=int); choice.add_argument("--conversation")
    a = sub.add_parser("run", help="Start bounded research with a local model")
    a.add_argument("task"); a.add_argument("--scope", default="global")
    a.add_argument("--source", action="append", default=[])
    a.add_argument("--discover", action="store_true", help="Search arXiv, GitHub and Hugging Face")
    a.add_argument("--iterate", action="store_true", help="Allow up to two bounded rounds following retrieved public document links")
    a.add_argument("--offline", action="store_true", help="Prepare a preview without model or network")
    a.add_argument("--max-calls", type=int, default=7); _model_options(a)
    a = sub.add_parser("resume"); a.add_argument("id"); a.add_argument("--extra-calls", type=int, default=0)
    _model_options(a)
    a = sub.add_parser("cancel"); a.add_argument("id")
    a = sub.add_parser("runs"); a.add_argument("--id")
    a = sub.add_parser("grade", help="Record a human quality rating for a finished run")
    a.add_argument("id"); a.add_argument("--cohort", required=True); a.add_argument("--source", required=True)
    for dimension in ("goal", "evidence", "novelty", "usefulness"):
        a.add_argument("--" + dimension, type=int, required=True)
    a = sub.add_parser("progress", help="Measure process history and human-rated quality separately")
    a.add_argument("--scope", default="global"); a.add_argument("--cohort"); a.add_argument("--window", type=int, default=5)
    a = sub.add_parser("backup"); a.add_argument("path")
    sub.add_parser("purge", help="Delete ALL local personal records and compact the database; backups are separate")
    a = sub.add_parser("evaluate"); a.add_argument("cases"); a.add_argument("predictions"); a.add_argument("--generic")
    a = sub.add_parser("split"); a.add_argument("cases")
    a.add_argument("--train", required=True); a.add_argument("--test", required=True)
    a.add_argument("--fraction", type=float, default=.7)
    a = sub.add_parser("dpo-export"); a.add_argument("file"); a.add_argument("output")
    a = sub.add_parser("serve", help="Serve a local web interface and authenticated API")
    a.add_argument("--port", type=int, default=8787); _model_options(a)
    a = sub.add_parser("mcp", help="Serve read-only agent tools over local stdio")
    _model_options(a)
    a = sub.add_parser("react", help="Predict a reaction from a raw situation and record a blind comparison")
    reactions = a.add_subparsers(dest="reaction_command", required=True)
    for action in ("prepare", "predict"):
        r = reactions.add_parser(action)
        r.add_argument("situation", help="UTF-8 file containing the raw situation")
        r.add_argument("--context", help="JSON array of sourced context records")
        r.add_argument("--scope", default="global")
        r.add_argument("--generic", action="store_true", help="Exclude all personal memory and context")
        r.add_argument("--output", help="Create a private JSON output; refuse overwrites")
        if action == "predict":
            _model_options(r)
    r = reactions.add_parser("validate", help="Validate an external model response against its prepared request")
    r.add_argument("request"); r.add_argument("response")
    r.add_argument("--model-label", required=True); r.add_argument("--output")
    r = reactions.add_parser("freeze", help="Record the prediction before the actual reply is known")
    r.add_argument("request"); r.add_argument("prediction"); r.add_argument("output")
    r.add_argument("--case-id", required=True)
    r = reactions.add_parser("actual", help="Attach the later actual reply without changing the prediction")
    r.add_argument("prediction"); r.add_argument("output")
    r.add_argument("--reply", required=True, help="UTF-8 file containing the actual user reply")
    r.add_argument("--source", required=True); r.add_argument("--observed-at", required=True)
    r.add_argument("--assessment", help="Optional explicit human assessment JSON")
    r = reactions.add_parser("score", help="Count pending records and score only observed replies")
    r.add_argument("records", nargs="+")
    return p


def _reaction_command(args):
    from .reactions import prepare_reaction, predict_reaction, validate_reaction
    from .reaction_evaluation import freeze_prediction, attach_actual, load_record, evaluate_records
    action = args.reaction_command
    if action in ("prepare", "predict"):
        situation = _text_file(args.situation)
        context = _json_file(args.context) if args.context and not args.generic else None
        with Store(args.db) as store:
            kwargs = {"scope": args.scope, "personalized": not args.generic, "context": context}
            if action == "prepare":
                result = prepare_reaction(store, situation, **kwargs)
            else:
                result = predict_reaction(store, situation, _model(args), **kwargs)
    elif action == "validate":
        result = validate_reaction(_json_file(args.request), _json_file(args.response), model=args.model_label)
    elif action == "freeze":
        return freeze_prediction(args.output, _json_file(args.request), _json_file(args.prediction), args.case_id)
    elif action == "actual":
        return attach_actual(args.prediction, args.output, _text_file(args.reply), args.source,
                             args.observed_at, assessment=_json_file(args.assessment) if args.assessment else None)
    else:
        return evaluate_records([load_record(path) for path in args.records])
    if args.output:
        _write_private(args.output, result)
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "react":
            result = _reaction_command(args)
        elif args.command == "model-check":
            result = _model(args).check(completion=args.completion)
        elif args.command == "mcp":
            from .mcp import serve_stdio
            serve_stdio(args.db, llm=_model(args))
            return 0
        elif args.command == "evaluate":
            cases, predictions = load_cases(args.cases), _json_file(args.predictions)
            result = compare_predictions(cases, _json_file(args.generic), predictions) if args.generic else score_predictions(cases, predictions)
        elif args.command == "split":
            train, test = chronological_split(load_cases(args.cases), args.fraction)
            if Path(args.train).resolve() == Path(args.test).resolve():
                raise ValueError("Training and test outputs must be different files")
            if Path(args.train).exists() or Path(args.test).exists():
                raise ValueError("Split output already exists")
            _write_private(args.train, train); _write_private(args.test, test)
            result = {"train_count": len(train), "test_count": len(test), "note": "Groups kept apart; no model has been evaluated yet."}
        elif args.command == "dpo-export":
            result = export_dpo_preferences(_json_file(args.file), args.output)
        elif args.command == "serve":
            from .service import serve
            serve(args.db, args.port, _model(args))
            return 0
        else:
            with Store(args.db) as store:
                if args.command == "init":
                    result = {"version": __version__, "counts": store.stats()}
                elif args.command == "migrate-legacy":
                    from .legacy import migrate
                    result = migrate(store)
                elif args.command == "import":
                    conversations = load_conversations(args.file, format=args.format)
                    result = {"conversations": [], "proposed_observations": 0, "analysis_mode": "semantic" if args.semantic else "heuristic"}
                    llm = _model(args) if args.semantic else None
                    for conversation in conversations:
                        result["conversations"].append(store.import_conversation(conversation))
                        if not args.no_analyze:
                            result["proposed_observations"] += len(store.add_observations(analyze(conversation, llm=llm)))
                elif args.command == "import-markdown":
                    result = import_markdown(store, args.path)
                elif args.command == "import-memellm":
                    from .importers import import_memellm_snapshot
                    result = import_memellm_snapshot(store, args.file)
                elif args.command == "import-bundle":
                    from .bundles import import_bundle
                    result = import_bundle(store, args.file)
                elif args.command == "observations":
                    result = store.observations(args.status)
                elif args.command == "observe":
                    observation = {key: getattr(args, key) for key in ("rule", "context", "correction", "source", "scope", "polarity")}
                    result = {"ids": store.add_observations([observation]), "status": "proposed"}
                elif args.command == "review":
                    found = next((o for o in store.observations() if o["id"] == args.id), None)
                    if found is None:
                        raise ValueError("Unknown observation")
                    result = store.review_observation(args.id, args.accept, scope=args.scope or found["scope"], reason=args.reason)
                elif args.command == "profile":
                    result = store.profile(args.scope)
                elif args.command == "interview":
                    from .interview import audit_profile
                    result = audit_profile(store, args.scope, args.limit)
                elif args.command == "interview-answer":
                    from .interview import propose_answer
                    result = propose_answer(store, args.dimension, args.reply, args.source, args.scope)
                elif args.command == "goal":
                    from .goals import require_project_scope
                    require_project_scope(args.scope)
                    if args.goal_command == "set":
                        result = store.set_project_brief(args.scope, _json_file(args.file), args.source)
                    elif args.goal_command == "show":
                        result = {"scope": args.scope, "goal": store.get_project_brief(args.scope)}
                    else:
                        result = {"deleted": store.clear_project_brief(args.scope)}
                elif args.command == "learn":
                    from .learning import record_feedback
                    result = record_feedback(store, **{key: getattr(args, key) for key in ("scope", "situation", "method", "outcome", "lesson", "source")})
                elif args.command == "lessons":
                    from .learning import relevant_feedback
                    result = relevant_feedback(store, args.query, args.scope, args.limit)
                elif args.command == "associate":
                    from .associative import associative_recall
                    result = associative_recall(store, args.query, args.scope, args.limit)
                elif args.command == "transfer":
                    from .transfer import approve_transfer
                    result = approve_transfer(store, scope=args.scope, method=args.method, applicability=args.applicability, limitations=args.limitations, tags=args.tag, source=args.source)
                elif args.command == "transfers":
                    from .transfer import transferable_methods
                    result = transferable_methods(store, args.query, args.scope)
                elif args.command == "remember":
                    result = {"id": store.add_memory(args.text, args.source, args.kind, args.scope, args.status)}
                elif args.command == "recall":
                    result = store.recall(args.query, args.scope, args.limit)
                elif args.command == "forget":
                    result = store.forget_conversation(args.conversation) if args.conversation else {"deleted": store.forget_memory(args.memory)}
                elif args.command == "run":
                    urls = args.source + (discovery_urls(args.task) if args.discover else [])
                    result = Runner(store, None if args.offline else _model(args)).start(args.task, args.scope, urls, args.max_calls, args.offline, iterative=args.iterate)
                elif args.command == "resume":
                    result = Runner(store, _model(args)).resume(args.id, args.extra_calls)
                elif args.command == "cancel":
                    result = Runner(store).cancel(args.id)
                elif args.command == "runs":
                    runner = Runner(store)
                    result = runner.report(args.id) if args.id else runner.list()
                elif args.command == "grade":
                    from .progress import review_run, DIMENSIONS
                    result = review_run(store, args.id, {d: getattr(args, d) for d in DIMENSIONS}, args.cohort, args.source)
                elif args.command == "progress":
                    from .progress import progress_report
                    result = progress_report(store, args.scope, args.cohort, args.window)
                elif args.command == "backup":
                    store.backup(args.path); result = {"backup": str(Path(args.path).resolve())}
                elif args.command == "purge":
                    result = store.purge()
        _output(result)
        if isinstance(result, dict) and result.get("state") in ("waiting_model", "budget_exhausted"):
            return 3
        if isinstance(result, dict) and result.get("state") == "needs_review":
            return 4
        return 0
    except (ValueError, OSError, sqlite3.Error, ModelError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
