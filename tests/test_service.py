"""Exercise the local HTTP API and the complete local-model wire protocol."""

import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from evergost.llm import LocalLLM
from evergost.memory import Store
from evergost.service import make_server


class ModelHandler(BaseHTTPRequestHandler):
    calls = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ModelHandler.calls.append(data)
        system = data["messages"][0]["content"]
        if 'Return {"steps"' in system:
            answer = {"steps": ["Use the explicitly reviewed method"]}
        elif 'Return {"alternatives"' in system:
            answer = {"alternatives": ["Keep the generic baseline"], "questions": ["Which observations are available?"]}
        elif 'Return {"issues"' in system:
            answer = {"issues": [], "needs_revision": False}
        elif 'Return {"verdict"' in system:
            answer = {"verdict": "ACCEPT", "reasons": ["No empirical result has been invented"]}
        else:
            answer = {"answer": "Synthetic plan. Measure before concluding.", "citations": [], "uncertainties": ["No real experiment run"]}
        body = json.dumps({"choices": [{"message": {"role": "assistant", "content": json.dumps(answer)},
                                      "finish_reason": "stop"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.temp.name) / "profile.sqlite")
        ModelHandler.calls = []
        self.model = ThreadingHTTPServer(("127.0.0.1", 0), ModelHandler)
        self.model_thread = threading.Thread(target=lambda: self.model.serve_forever(poll_interval=.01), daemon=True)
        self.model_thread.start()
        llm = LocalLLM(base_url=f"http://127.0.0.1:{self.model.server_port}/v1", model="test-fixture", timeout=2)
        self.server = make_server(self.db, llm=llm)
        self.thread = threading.Thread(target=lambda: self.server.serve_forever(poll_interval=.01), daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.opener = build_opener(ProxyHandler({}))

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join()
        self.model.shutdown(); self.model.server_close(); self.model_thread.join()
        self.temp.cleanup()

    def request(self, path, value=None, authorized=True, headers=None):
        h = {"Content-Type": "application/json"}
        if authorized:
            h["Authorization"] = "Bearer " + self.server.auth_token
        h.update(headers or {})
        req = Request(self.url + path, data=None if value is None else json.dumps(value).encode(), headers=h)
        try:
            response = self.opener.open(req, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            return response.status, response.read()

    def test_ui_public_but_private_api_requires_token(self):
        status, page = self.request("/", authorized=False)
        self.assertEqual(status, 200); self.assertIn(b"Ever-Gost", page)
        self.assertNotIn(self.server.auth_token.encode(), page)
        for path in ("/api/status", "/api/profile", "/api/observations", "/api/runs"):
            self.assertEqual(self.request(path, authorized=False)[0], 401)
        self.assertEqual(self.request("/api/status")[0], 200)

    def test_foreign_origins_and_hosts_rejected_even_with_token(self):
        self.assertEqual(self.request("/api/profile", headers={"Origin": "https://example.invalid"})[0], 401)
        self.assertEqual(self.request("/api/profile", headers={"Host": "example.invalid"})[0], 401)
        self.assertEqual(self.request("/api/profile", headers={"Authorization": "Bearer é"})[0], 401)

    def test_review_persists_and_conditions_real_http_model_requests(self):
        with Store(self.db) as store:
            ident = store.add_observations([{"rule": "verify_evidence", "context": "synthetic", "correction": "Verify measurements", "source": "fixture:1"}])[0]
        self.assertEqual(self.request("/api/review", {"id": ident, "accepted": "yes"})[0], 400)
        self.assertEqual(self.request("/api/review", {"id": ident, "accepted": True})[0], 200)
        profile = json.loads(self.request("/api/profile")[1])
        self.assertEqual(profile["preferences"][0]["rule"], "verify_evidence")
        status, raw = self.request("/api/run", {"task": "Prepare a measurement plan"})
        report = json.loads(raw)
        self.assertEqual(status, 200); self.assertEqual(report["state"], "completed")
        self.assertEqual(report["calls_used"], 5); self.assertEqual(len(ModelHandler.calls), 5)
        for call in ModelHandler.calls:
            context = json.loads(call["messages"][1]["content"])
            self.assertEqual(context["confirmed_preferences"][0]["rule"], "verify_evidence")
        loaded = json.loads(self.request("/api/runs?id=" + report["run_id"])[1])
        self.assertEqual(loaded["answer"], report["answer"])

    def test_offline_preview_cancel_and_unknown_route(self):
        status, raw = self.request("/api/run", {"task": "Prepare research", "offline": True})
        report = json.loads(raw)
        self.assertEqual(status, 200); self.assertEqual(report["calls_used"], 0)
        self.assertEqual(ModelHandler.calls, [])
        stopped = json.loads(self.request("/api/cancel", {"id": report["run_id"]})[1])
        self.assertEqual(stopped["state"], "cancelled")
        resumed = json.loads(self.request("/api/resume", {"id": report["run_id"]})[1])
        self.assertEqual(resumed["state"], "cancelled")
        self.assertEqual(self.request("/api/unknown")[0], 404)

    def test_explicit_feedback_http_roundtrip_and_future_model_context(self):
        data = {"scope": "project:demo", "situation": "Synthetic calibration",
                "method": "Method A", "outcome": "failed",
                "lesson": "Measure the baseline first", "source": "fixture:feedback"}
        self.assertEqual(self.request("/api/learn", data, authorized=False)[0], 401)
        self.assertEqual(self.request("/api/lessons", authorized=False)[0], 401)
        self.assertEqual(self.request("/api/learn", dict(data, outcome="invalid"))[0], 400)
        self.assertEqual(self.request("/api/learn", dict(data, unexpected=True))[0], 400)
        status, raw = self.request("/api/learn", data)
        self.assertEqual(status, 200)
        ident = json.loads(raw)["id"]
        self.assertEqual(json.loads(self.request("/api/learn", data)[1])["id"], ident)
        same = json.loads(self.request("/api/lessons?scope=project%3Ademo&q=unrelated")[1])
        self.assertEqual([x["id"] for x in same], [ident])
        other = json.loads(self.request("/api/lessons?scope=project%3Aother&q=calibration")[1])
        self.assertEqual(other, [])
        status, raw = self.request("/api/run", {"task": "New task", "scope": "project:demo"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["state"], "completed")
        for call in ModelHandler.calls:
            context = json.loads(call["messages"][1]["content"])
            self.assertIn(ident, [x["id"] for x in context["memories"]])
        self.assertEqual(json.loads(self.request("/api/profile?scope=project%3Ademo")[1])["preferences"], [])

    def test_invalid_run_body_is_clear_error(self):
        for body in ({"task": ""}, {"task": "x", "offline": "false"}, {"task": "x", "max_calls": 100}):
            self.assertEqual(self.request("/api/run", body)[0], 400)
        self.assertEqual(ModelHandler.calls, [])


if __name__ == "__main__":
    unittest.main()
