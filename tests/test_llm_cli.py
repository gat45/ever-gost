"""Exercise model health checks with synthetic loopback servers only."""
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from evergost import mcp
from tests.test_llm import endpoint


ROOT = Path(__file__).resolve().parents[1]
KEY = "synthetic-cli-fixture-token"


class LocalModelCLITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)
        self.db = self.directory / "unused" / "personal.sqlite"
        self.env = dict(os.environ, PYTHONIOENCODING="utf-8")
        for name in ("EVERGOST_API_KEY", "EVERGOST_MODEL", "EVERGOST_BASE_URL", "EVERGOST_DB",
                     "EVERGOST_TEST_KEY"):
            self.env.pop(name, None)

    def tearDown(self):
        self.tmp.cleanup()

    def call(self, *args, expected=0, extra_env=None):
        env = dict(self.env, **(extra_env or {}))
        result = subprocess.run([sys.executable, "-m", "evergost", "--db", str(self.db), *args],
                                cwd=ROOT, env=env, text=True, encoding="utf-8",
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn(KEY, result.stdout + result.stderr)
        self.assertFalse(self.db.parent.exists(), "A health check must not open the personal database")
        return json.loads(result.stdout if expected == 0 else result.stderr)

    def test_metadata_check_uses_env_key_without_opening_memory(self):
        with endpoint() as (url, received):
            result = self.call("model-check", "--base-url", url, "--api-key-env", "EVERGOST_TEST_KEY",
                               extra_env={"EVERGOST_TEST_KEY": KEY})
        self.assertEqual(result, {"status": "ok", "models": ["fixture"], "model": "fixture",
                                  "completion_checked": False, "catalog": [{"id": "fixture"}],
                                  "catalog_source": "server_declared"})
        self.assertEqual([row["path"] for row in received], ["/v1/models"])
        self.assertEqual(received[0]["headers"]["Authorization"], "Bearer " + KEY)

    def test_default_key_env_and_optional_completion_never_print_generated_text(self):
        body = {"choices": [{"message": {"content": "Synthetic completion text"}, "finish_reason": "stop"}]}
        with endpoint(body) as (url, received):
            result = self.call("model-check", "--base-url", url, "--completion",
                               extra_env={"EVERGOST_API_KEY": KEY})
        self.assertTrue(result["completion_checked"])
        self.assertNotIn("Synthetic completion text", json.dumps(result))
        self.assertEqual([row["method"] for row in received], ["GET", "POST"])
        self.assertTrue(all(row["headers"]["Authorization"] == "Bearer " + KEY for row in received))
        self.assertEqual(received[1]["body"]["messages"], [{"role": "user", "content": "Reply with OK only."}])

    def test_missing_and_invalid_key_env_are_safe_and_send_nothing(self):
        with endpoint() as (url, received):
            error = self.call("model-check", "--base-url", url, "--api-key-env", "EVERGOST_TEST_KEY", expected=2)
            self.assertIn("not set", error["error"])
            error = self.call("model-check", "--base-url", url, "--api-key-env", "BAD=NAME", expected=2)
            self.assertIn("environment-variable name", error["error"])
            error = self.call("model-check", "--base-url", url, expected=2,
                              extra_env={"EVERGOST_API_KEY": KEY + "\n"})
            self.assertIn("valid bearer token", error["error"])
        self.assertEqual(received, [])

    def test_private_endpoint_is_denied_without_explicit_cli_flag(self):
        error = self.call("model-check", "--base-url", "http://192.168.10.20:8080/v1", expected=2,
                          extra_env={"EVERGOST_ALLOW_PRIVATE_NETWORK": "true"})
        self.assertIn("allow_private_network", error["error"])

    def test_remote_cli_permission_is_forwarded_without_contacting_endpoint(self):
        # Missing explicit key fails in construction after URL validation, before DNS or HTTP.
        error = self.call("model-check", "--base-url", "https://inference.example.org/v1",
                          "--allow-remote-host", "inference.example.org",
                          "--api-key-env", "EVERGOST_TEST_KEY", expected=2)
        self.assertIn("not set", error["error"])
        error = self.call("model-check", "--base-url", "http://inference.example.org/v1",
                          "--allow-remote-host", "inference.example.org", expected=2)
        self.assertIn("requires HTTPS", error["error"])

    def test_multiple_models_are_listed_but_completion_needs_a_choice(self):
        models = {"data": [{"id": "fixture-a"}, {"id": "fixture-b"}]}
        with endpoint(models_body=models) as (url, received):
            result = self.call("model-check", "--base-url", url)
            error = self.call("model-check", "--base-url", url, "--completion", expected=2)
        self.assertEqual(result["status"], "selection_required")
        self.assertEqual(result["models"], ["fixture-a", "fixture-b"])
        self.assertIsNone(result["model"])
        self.assertIn("Multiple chat models", error["error"])
        self.assertTrue(all(row["method"] == "GET" for row in received))

    def test_remote_catalog_requires_explicit_choice_and_prints_only_bounded_metadata(self):
        models = {"data": [{"id": "fixture-remote", "owned_by": "remote", "context_length": 8192,
                            "meta": {"n_ctx": 8192, "ignored": KEY}, "ignored": KEY}]}
        with endpoint(models_body=models) as (url, received):
            result = self.call("model-check", "--base-url", url)
            error = self.call("model-check", "--base-url", url, "--completion", expected=2)
        self.assertEqual(result["status"], "selection_required")
        self.assertEqual(result["catalog"], [{"id": "fixture-remote", "owned_by": "remote",
                                             "context_length": 8192, "meta": {"n_ctx": 8192}}])
        self.assertEqual(result["catalog_source"], "server_declared")
        self.assertIn("explicit chat model", error["error"])
        self.assertTrue(all(row["method"] == "GET" for row in received))

    def test_explicit_embedding_model_is_rejected_before_chat_request(self):
        models = {"data": [{"id": "fixture-embedding", "owned_by": "atomic-embedding"}]}
        with endpoint(models_body=models) as (url, received):
            error = self.call("model-check", "--base-url", url, "--model", "fixture-embedding",
                              "--completion", expected=2)
        self.assertIn("embeddings", error["error"])
        self.assertEqual([row["method"] for row in received], ["GET"])

    def test_explicit_model_selection_is_sent_to_the_server(self):
        models = {"data": [{"id": "fixture-a"}, {"id": "fixture-b"}]}
        with endpoint(models_body=models) as (url, received):
            result = self.call("model-check", "--base-url", url, "--model", "fixture-b", "--completion")
        self.assertEqual(result["model"], "fixture-b")
        self.assertEqual(received[1]["body"]["model"], "fixture-b")

    def test_http_error_is_bounded_and_does_not_echo_server_reason(self):
        with endpoint(status=401, reason=KEY, models_body=KEY.encode()) as (url, _):
            error = self.call("model-check", "--base-url", url,
                              extra_env={"EVERGOST_API_KEY": KEY}, expected=2)
        self.assertEqual(error, {"error": "Local inference returned HTTP 401"})

    def test_successful_http_completion_with_echoed_key_is_rejected(self):
        body = {"choices": [{"message": {"content": "Echo: " + KEY}, "finish_reason": "stop"}]}
        with endpoint(body) as (url, received):
            error = self.call("model-check", "--base-url", url, "--completion",
                              extra_env={"EVERGOST_API_KEY": KEY}, expected=2)
        self.assertEqual(error, {"error": "Local inference returned unsafe response content"})
        self.assertEqual([row["method"] for row in received], ["GET", "POST"])

    def test_standalone_mcp_passes_explicit_network_and_key_options(self):
        with patch.dict(os.environ, {"EVERGOST_TEST_KEY": KEY}):
            with patch.object(mcp, "serve_stdio", return_value=0) as serve:
                result = mcp.main(["--db", str(self.db), "--base-url", "http://192.168.10.20:8080/v1",
                                   "--allow-private-network", "--api-key-env", "EVERGOST_TEST_KEY",
                                   "--model", "auto"])
        self.assertEqual(result, 0)
        client = serve.call_args.args[1]
        self.assertEqual(client.base_url, "http://192.168.10.20:8080/v1")
        self.assertEqual(client.model, "auto")
        self.assertNotIn(KEY, repr(vars(client)))
        self.assertFalse(self.db.parent.exists())

    def test_standalone_mcp_keeps_private_network_disabled_by_default(self):
        output = io.StringIO()
        with redirect_stderr(output), patch.object(mcp, "serve_stdio") as serve:
            result = mcp.main(["--base-url", "http://192.168.10.20:8080/v1"])
        self.assertEqual(result, 2)
        self.assertIn("allow_private_network", output.getvalue())
        serve.assert_not_called()

    def test_standalone_mcp_passes_exact_https_host_permission(self):
        with patch.object(mcp, "serve_stdio", return_value=0) as serve:
            result = mcp.main(["--base-url", "https://inference.example.org/v1",
                               "--allow-remote-host", "inference.example.org", "--model", "auto"])
        self.assertEqual(result, 0)
        client = serve.call_args.args[1]
        self.assertEqual(client.base_url, "https://inference.example.org/v1")
        self.assertEqual(client._allow_remote_host, "inference.example.org")


if __name__ == "__main__":
    unittest.main()
