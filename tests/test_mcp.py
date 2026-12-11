"""MCP wire tests with synthetic memories; these do not measure fidelity."""
import copy
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evergost import mcp
from evergost.memory import Store


ROOT = Path(__file__).resolve().parents[1]


def request(ident, method, params=None):
    value = {"jsonrpc": "2.0", "id": ident, "method": method}
    if params is not None:
        value["params"] = params
    return value


def initialization(version=mcp.PROTOCOL_VERSION):
    return [request(1, "initialize", {"protocolVersion": version, "capabilities": {},
                                     "clientInfo": {"name": "fixture", "version": "1"}}),
            {"jsonrpc": "2.0", "method": "notifications/initialized"}]


def tool(ident, name, arguments=None):
    return request(ident, "tools/call", {"name": name, "arguments": arguments or {}})


class FixtureModel:
    model = "synthetic-mcp-test"

    def __init__(self):
        self.calls = []

    def complete_json(self, messages):
        self.calls.append(messages)
        context = json.loads(messages[-1]["content"])
        return {"request_id": context["request_id"], "abstain": False,
                "likely_reply": "Verify the reported measurement.",
                "evidence_ids": [row["id"] for row in context["evidence"]],
                "objections": [], "next_actions": ["Request a measurement log."],
                "explorations": [], "uncertainties": ["Synthetic model fixture."]}


class MCPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "fixture.sqlite")
        with Store(self.db) as store:
            store.add_memory("PRIVATE_MARKER alpha measurement", "fixture:memory")
            ident = store.add_observations([{"rule": "verify_evidence", "context": "fixture",
                "correction": "Check measurement logs", "source": "fixture:review"}])[0]
            store.review_observation(ident, True, reason="Synthetic fixture approval")
            self.before = store.stats(), store.profile()["version"]

    def tearDown(self):
        self.tmp.cleanup()

    def run_messages(self, messages, llm=None):
        raw = "".join(json.dumps(value) + "\n" for value in messages)
        return self.run_raw(raw, llm)

    def run_raw(self, raw, llm=None):
        source = io.BytesIO(raw) if isinstance(raw, bytes) else io.StringIO(raw)
        destination = io.BytesIO()
        self.assertEqual(mcp.serve_stdio(self.db, llm, source, destination), 0)
        return [json.loads(line) for line in destination.getvalue().splitlines()]

    def assert_unchanged(self):
        with Store(self.db) as store:
            self.assertEqual((store.stats(), store.profile()["version"]), self.before)

    def test_subprocess_handshake_lists_tools_and_reads_database(self):
        messages = initialization() + [request(2, "tools/list"),
            tool(3, "evergost_profile"), tool(4, "evergost_recall", {"query": "alpha"}),
            request(5, "ping")]
        result = subprocess.run([sys.executable, "-m", "evergost.mcp", "--db", self.db],
            input="".join(json.dumps(value) + "\n" for value in messages), text=True,
            encoding="utf-8", capture_output=True, cwd=ROOT, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        replies = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual([row["id"] for row in replies], [1, 2, 3, 4, 5])
        self.assertEqual(replies[0]["result"]["protocolVersion"], "2025-11-25")
        tools = replies[1]["result"]["tools"]
        self.assertEqual(len(tools), 6)
        self.assertTrue(all(item["annotations"]["readOnlyHint"] for item in tools))
        profile = replies[2]["result"]["structuredContent"]
        self.assertEqual(profile["preferences"][0]["rule"], "verify_evidence")
        self.assertEqual(replies[3]["result"]["structuredContent"]["memories"][0]["source"], "fixture:memory")
        self.assertEqual(replies[4]["result"], {})
        self.assert_unchanged()

    def test_version_fallback_is_explicit(self):
        replies = self.run_messages(initialization("2099-01-01") + [request(2, "tools/list")])
        self.assertEqual(replies[0]["result"]["protocolVersion"], mcp.PROTOCOL_VERSION)
        self.assertIn("2025-11-25 only", replies[0]["result"]["instructions"])
        self.assertIn("tools", replies[1]["result"])

    def test_initialization_and_ready_notification_required(self):
        messages = [request(9, "ping"), request(10, "tools/list"), initialization()[0],
                    request(11, "tools/list"), initialization()[1], request(12, "tools/list")]
        replies = self.run_messages(messages)
        self.assertEqual(replies[0]["result"], {})
        self.assertEqual(replies[1]["error"]["code"], -32002)
        self.assertEqual(replies[3]["error"]["code"], -32002)
        self.assertIn("tools", replies[4]["result"])

    def test_notifications_never_invoke_tools_or_receive_responses(self):
        model = FixtureModel()
        messages = initialization() + [
            {"jsonrpc": "2.0", "method": "tools/call", "params": {
                "name": "evergost_predict_reaction", "arguments": {"situation": "A report."}}},
            {"jsonrpc": "2.0", "method": "unknown/notification", "params": []},
            request(2, "ping")]
        replies = self.run_messages(messages, model)
        self.assertEqual([row["id"] for row in replies], [1, 2])
        self.assertEqual(model.calls, [])
        self.assert_unchanged()

    def test_invalid_requests_do_not_end_session(self):
        messages = initialization() + [request(2, "unknown"),
            tool(3, "missing_tool"), tool(4, "evergost_recall", {"query": "x", "limit": True}),
            tool(5, "evergost_profile", {"delete": True}), request(6, "tools/list", {"cursor": "bad"}),
            request(7, "tools/call", {"name": "evergost_profile", "arguments": []}),
            request(8, "ping")]
        replies = self.run_messages(messages)
        self.assertEqual([row["error"]["code"] for row in replies[1:-1]],
                         [-32601, -32602, -32602, -32602, -32602, -32602])
        self.assertEqual(replies[-1]["result"], {})
        self.assert_unchanged()

    def test_malformed_utf8_json_batch_and_nan_are_rejected(self):
        raw = b"\xff\n{bad\n[]\n{\"x\":NaN}\n" + json.dumps(request(3, "ping")).encode() + b"\n"
        replies = self.run_raw(raw)
        self.assertEqual([row["error"]["code"] for row in replies[:-1]],
                         [-32700, -32700, -32600, -32700])
        self.assertEqual(replies[-1]["result"], {})

    def test_oversized_line_is_drained_before_next_message(self):
        raw = b"x" * (mcp.MAX_MESSAGE_BYTES + 20) + b"\n" + json.dumps(request(4, "ping")).encode() + b"\n"
        replies = self.run_raw(raw)
        self.assertEqual(replies[0]["error"]["code"], -32700)
        self.assertEqual(replies[1]["id"], 4)
        self.assertEqual(replies[1]["result"], {})

    def test_duplicate_keys_at_any_depth_are_rejected_without_ending_session(self):
        raw = ('{"jsonrpc":"2.0","id":1,"method":"ping","method":"tools/list"}\n'
               '{"jsonrpc":"2.0","id":2,"method":"ping","params":{"x":1,"x":2}}\n'
               + json.dumps(request(3, "ping")) + "\n")
        replies = self.run_raw(raw)
        self.assertEqual([row["error"]["code"] for row in replies[:-1]], [-32700, -32700])
        self.assertEqual(replies[-1]["id"], 3)
        self.assertEqual(replies[-1]["result"], {})

    def test_empty_input_exits_and_invalid_ids_are_not_echoed(self):
        self.assertEqual(self.run_raw(""), [])
        replies = self.run_messages([request(True, "ping"), request(None, "ping")])
        self.assertTrue(all(row["id"] is None and row["error"]["code"] == -32600 for row in replies))

    def test_generic_prepare_omits_personal_memory_and_context(self):
        arguments = {"situation": "An alpha measurement report.", "personalized": False,
                     "context": [{"id": "ctx", "content": "CONTEXT_SECRET", "source": "fixture:x", "status": "observed"}]}
        with patch("socket.create_connection", side_effect=AssertionError("Unexpected network")):
            replies = self.run_messages(initialization() + [tool(2, "evergost_prepare_reaction", arguments)])
        body = replies[-1]["result"]
        self.assertFalse(body["isError"])
        encoded = json.dumps(body)
        self.assertNotIn("PRIVATE_MARKER", encoded)
        self.assertNotIn("CONTEXT_SECRET", encoded)
        self.assertEqual(body["structuredContent"]["fidelity_status"], "not_measured")
        self.assert_unchanged()

    def test_prepare_and_host_validation_flow(self):
        prepared = self.run_messages(initialization() + [tool(2, "evergost_prepare_reaction", {
            "situation": "An alpha measurement report."})])[-1]["result"]["structuredContent"]
        answer = {"request_id": prepared["request_id"], "abstain": False,
                  "likely_reply": "Verify the reported measurement.",
                  "evidence_ids": [row["id"] for row in prepared["evidence"]],
                  "objections": [], "next_actions": [], "explorations": [], "uncertainties": []}
        good = {"request": prepared, "response": answer, "model": "synthetic-host-fixture"}
        bad = copy.deepcopy(good)
        bad["request"]["messages"][0]["content"] += " altered"
        replies = self.run_messages(initialization() + [tool(2, "evergost_validate_reaction", good),
                                                        tool(3, "evergost_validate_reaction", bad)])
        self.assertFalse(replies[1]["result"]["isError"])
        self.assertEqual(replies[1]["result"]["structuredContent"]["model"], "synthetic-host-fixture")
        self.assertTrue(replies[2]["result"]["isError"])
        self.assert_unchanged()

    def test_prepare_filters_context_to_global_and_current_project(self):
        context = [
            {"id": "global", "content": "GLOBAL_SYNTHETIC_CONTEXT", "source": "fixture:global", "status": "observed"},
            {"id": "current", "content": "CURRENT_SYNTHETIC_CONTEXT", "source": "fixture:current", "status": "observed",
             "scope": "project:watch"},
            {"id": "unrelated", "content": "UNRELATED_SYNTHETIC_CONTEXT", "source": "fixture:unrelated", "status": "observed",
             "scope": "project:phone"},
        ]
        replies = self.run_messages(initialization() + [tool(2, "evergost_prepare_reaction", {
            "situation": "A synthetic report.", "scope": "project:watch", "context": context})])
        body = replies[-1]["result"]
        self.assertFalse(body["isError"], body)
        encoded = json.dumps(body)
        self.assertIn("GLOBAL_SYNTHETIC_CONTEXT", encoded)
        self.assertIn("CURRENT_SYNTHETIC_CONTEXT", encoded)
        self.assertNotIn("UNRELATED_SYNTHETIC_CONTEXT", encoded)
        self.assert_unchanged()

    def test_direct_prediction_uses_configured_model_once(self):
        model = FixtureModel()
        replies = self.run_messages(initialization() + [tool(2, "evergost_predict_reaction", {
            "situation": "An alpha measurement report."})], model)
        self.assertFalse(replies[-1]["result"]["isError"], replies[-1])
        self.assertEqual(len(model.calls), 1)
        self.assertEqual(replies[-1]["result"]["structuredContent"]["fidelity_status"], "not_measured")
        self.assert_unchanged()

    def test_missing_model_is_tool_error_and_connection_remains_usable(self):
        replies = self.run_messages(initialization() + [tool(2, "evergost_predict_reaction", {
            "situation": "A report."}), request(3, "ping")])
        self.assertTrue(replies[1]["result"]["isError"])
        self.assertIn("No local model configured", replies[1]["result"]["structuredContent"]["error"])
        self.assertEqual(replies[2]["result"], {})

    def test_context_schema_rejects_missing_provenance(self):
        replies = self.run_messages(initialization() + [tool(2, "evergost_prepare_reaction", {
            "situation": "A report.", "context": [{"id": "ctx", "content": "No source."}]})])
        self.assertEqual(replies[-1]["error"]["code"], -32602)


if __name__ == "__main__":
    unittest.main()
