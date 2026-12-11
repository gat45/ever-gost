import json
import unittest

from evergost.followup import candidates, public_reference
from evergost.memory import Store
from evergost.sources import SourceError
from evergost.workflow import Runner
from tests.test_workflow import ScriptedModel, answers

START = "https://arxiv.org/abs/2304.03442"
FIRST = "https://github.com/example/research"
SECOND = "https://arxiv.org/abs/2401.12345"


class Documents:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def fetch(self, url):
        self.calls.append(url)
        if self.fail and url == FIRST:
            raise SourceError("Fixture failure")
        links = {START: [FIRST], FIRST: [SECOND], SECOND: []}
        return {"url": url, "text": "Synthetic document", "links": links[url],
                "sha256": "a" * 64, "status": "retrieved_unverified"}


def explorer(url=None):
    return {"alternatives": ["Compare evidence"], "questions": ["What remains?"],
            "followup_urls": [url] if url else []}


class FollowupTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def test_candidate_restrictions_and_source_provenance(self):
        source = {"url": START, "links": [FIRST, FIRST, "http://127.0.0.1/",
                  "https://api.github.com/user", FIRST+"?secret=bad",
                  "https://github.com/example/research/settings"],
                  "text": "Also http://arxiv.org/abs/2401.12345."}
        self.assertEqual(candidates([source], [START]), [
            {"url": FIRST, "found_in": START}, {"url": SECOND, "found_in": START}])
        self.assertIsNone(public_reference("https://example.invalid/path", START))

    def test_two_rounds_supply_new_evidence_to_engine(self):
        outputs = answers([SECOND])
        outputs[1] = explorer(FIRST)
        outputs.insert(2, explorer(SECOND))
        model, docs = ScriptedModel(outputs), Documents()
        report = Runner(self.store, model, docs).start("Public research", urls=[START], iterative=True)
        self.assertEqual(report["state"], "completed")
        self.assertEqual(docs.calls, [START, FIRST, SECOND])
        self.assertEqual(len(report["followup_rounds"]), 2)
        self.assertEqual(report["completed_stages"][2], "explore_more")
        context = json.loads(model.messages[3][1]["content"])
        self.assertEqual([x["url"] for x in context["sources"]], [START, FIRST, SECOND])
        self.assertEqual(report["citations"], [SECOND])

    def test_invented_link_not_fetched(self):
        outputs = answers()
        outputs[1] = explorer(SECOND)
        docs = Documents()
        report = Runner(self.store, ScriptedModel(outputs), docs).start("Public research", urls=[START], iterative=True)
        self.assertEqual(report["state"], "waiting_model")
        self.assertEqual(docs.calls, [START])
        self.assertIn("not discovered", report["last_error"])

    def test_no_opt_in_never_follows_model_urls(self):
        outputs = answers()
        outputs[1] = explorer(FIRST)
        docs = Documents()
        report = Runner(self.store, ScriptedModel(outputs), docs).start("Public research", urls=[START])
        self.assertEqual(report["state"], "completed")
        self.assertEqual(docs.calls, [START])
        self.assertEqual(report["followup_rounds"], [])

    def test_budget_resume_does_not_repeat_reads(self):
        outputs = answers()
        outputs[1] = explorer(FIRST)
        outputs.insert(2, explorer(SECOND))
        docs = Documents()
        runner = Runner(self.store, ScriptedModel(outputs), docs)
        paused = runner.start("Public research", urls=[START], max_calls=2, iterative=True)
        self.assertEqual(paused["state"], "budget_exhausted")
        self.assertEqual(docs.calls, [START, FIRST])
        final = runner.resume(paused["run_id"], extra_calls=4)
        self.assertEqual(final["state"], "completed")
        self.assertEqual(docs.calls, [START, FIRST, SECOND])

    def test_failed_followup_forces_review(self):
        outputs = answers()
        outputs[1] = explorer(FIRST)
        report = Runner(self.store, ScriptedModel(outputs), Documents(fail=True)).start(
            "Public research", urls=[START], iterative=True)
        self.assertEqual(report["state"], "needs_review")
        self.assertEqual(report["followup_rounds"][0]["failed"], [FIRST])
        self.assertEqual(report["governance"]["verdict"], "REVISE")
