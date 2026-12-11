"""Exercise the raw-reaction CLI across processes without a live model."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class ReactionCLITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)
        self.db = self.directory / "private.sqlite"

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, *args, expected=0):
        run = subprocess.run([sys.executable, "-m", "evergost", "--db", str(self.db), *args],
                             cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                             env=dict(os.environ, PYTHONIOENCODING="utf-8"), timeout=15)
        self.assertEqual(run.returncode, expected, run.stderr)
        self.assertNotIn("Traceback", run.stderr)
        return json.loads(run.stdout) if run.stdout else json.loads(run.stderr)

    def write_json(self, name, value):
        path = self.directory / name
        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
        return str(path)

    def test_prepare_validate_freeze_and_pending_score_across_processes(self):
        situation = self.directory / "situation.txt"
        situation.write_text("Un rapport annonce une validation sur le mauvais appareil.", encoding="utf-8")
        context = self.write_json("context.json", [{"id": "u1", "content": "Teste sur mon appareil cible.",
            "source": "synthetic:user-message", "status": "user_statement"}])
        request_file = self.directory / "request.json"
        request = self.call("react", "prepare", str(situation), "--context", context,
                            "--output", str(request_file))
        self.assertTrue(request_file.is_file())
        response = {"request_id": request["request_id"], "abstain": False,
                    "likely_reply": "Teste sur l'appareil demandé.",
                    "evidence_ids": ["situation", "context:u1"],
                    "objections": ["La cible du rapport diffère de la demande."],
                    "next_actions": ["Vérifier sur la cible."], "explorations": [],
                    "uncertainties": ["Exemple synthétique sans réaction humaine connue."]}
        response_file = self.write_json("response.json", response)
        prediction_file = self.directory / "prediction.json"
        prediction = self.call("react", "validate", str(request_file), response_file,
                               "--model-label", "synthetic-fixture", "--output", str(prediction_file))
        self.assertEqual(prediction["fidelity_status"], "not_measured")
        frozen = self.directory / "frozen.json"
        self.call("react", "freeze", str(request_file), str(prediction_file), str(frozen),
                  "--case-id", "synthetic-case")
        score = self.call("react", "score", str(frozen))
        self.assertEqual(score["overall"]["pending"], 1)
        self.assertIsNone(score["overall"]["exact_text_agreement"])
        self.call("react", "freeze", str(request_file), str(prediction_file), str(frozen),
                  "--case-id", "synthetic-case", expected=2)
        self.assertTrue(frozen.is_file())

    def test_generic_does_not_read_supplied_private_context_and_rejects_mismatch(self):
        situation = self.directory / "raw.txt"
        situation.write_text("Le rapport indique des résultats préliminaires.", encoding="utf-8")
        request_file = self.directory / "generic.json"
        request = self.call("react", "prepare", str(situation), "--generic", "--context",
                            str(self.directory / "missing-private-context.json"), "--output", str(request_file))
        self.assertEqual([r["id"] for r in request["evidence"]], ["situation"])
        self.assertIsNone(request["profile_version"])
        response_file = self.write_json("wrong.json", {"request_id": "wrong", "abstain": False,
            "likely_reply": "Continue.", "evidence_ids": ["situation"], "objections": [],
            "next_actions": [], "explorations": [], "uncertainties": []})
        error = self.call("react", "validate", str(request_file), response_file,
                          "--model-label", "synthetic", expected=2)
        self.assertIn("different", error["error"])


if __name__ == "__main__":
    unittest.main()
