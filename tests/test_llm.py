import io
import json
import os
import ssl
import threading
import time
import traceback
import unittest
from contextlib import contextmanager
from http.client import BadStatusLine
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import HTTPSHandler

from evergost.llm import LocalLLM, ModelError


MESSAGES = [{"role": "user", "content": "Bonjour"}]


@contextmanager
def endpoint(body=None, status=200, headers=None, delay=0, models_body=None, reason=None):
    received = []
    if body is None:
        body = {"choices": [{"message": {"content": "Réponse locale"}, "finish_reason": "stop"}]}
    payload = body if isinstance(body, bytes) else json.dumps(body).encode()
    if models_body is None:
        models_body = {"data": [{"id": "fixture"}]}
    models_payload = (models_body if isinstance(models_body, bytes)
                      else json.dumps(models_body).encode())

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            received.append({"method": "POST", "path": self.path, "body": json.loads(data),
                             "headers": dict(self.headers)})
            self.respond(payload)

        def do_GET(self):
            received.append({"method": "GET", "path": self.path, "body": None,
                             "headers": dict(self.headers)})
            self.respond(models_payload)

        def respond(self, response):
            if delay:
                time.sleep(delay)
            try:
                self.send_response(status, message=reason)
                self.send_header("Content-Type", "application/json")
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(response)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    try:
        yield "http://127.0.0.1:" + str(server.server_port) + "/v1", received
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=1)


class LocalLLMTests(unittest.TestCase):
    def test_real_http_protocol(self):
        with endpoint() as (url, received):
            result = LocalLLM(url, model="fixture", max_tokens=120).complete(MESSAGES)
        self.assertEqual(result, "Réponse locale")
        self.assertEqual(received[0]["path"], "/v1/chat/completions")
        self.assertEqual(received[0]["body"]["model"], "fixture")
        self.assertEqual(received[0]["body"]["max_tokens"], 120)
        self.assertEqual(received[0]["body"]["messages"], MESSAGES)
        self.assertIs(received[0]["body"]["stream"], False)

    def test_proxy_environment_cannot_redirect_private_requests(self):
        with endpoint() as (url, _), patch.dict("os.environ", {"HTTP_PROXY": "http://127.0.0.1:1", "NO_PROXY": ""}):
            self.assertEqual(LocalLLM(url).complete(MESSAGES), "Réponse locale")

    def test_redirect_is_blocked(self):
        with endpoint(status=302, headers={"Location": "https://example.org/collect"}) as (url, _):
            with self.assertRaisesRegex(ModelError, "redirect"):
                LocalLLM(url).complete(MESSAGES)

    def test_timeout_is_reported(self):
        with endpoint(delay=0.15) as (url, _):
            with self.assertRaisesRegex(ModelError, "timeout"):
                LocalLLM(url, timeout=0.02).complete(MESSAGES)

    def test_http_failure(self):
        with endpoint(status=503) as (url, _):
            with self.assertRaisesRegex(ModelError, "HTTP 503"):
                LocalLLM(url).complete(MESSAGES)

    def test_invalid_json_and_shapes(self):
        bad = [b"not json", b"\xff", [], {}, {"choices": []}, {"choices": [None]},
               {"choices": [{"message": {"content": ""}}]},
               {"choices": [{"message": {"content": ["not text"]}}]}]
        for value in bad:
            with self.subTest(value=value), endpoint(value) as (url, _):
                with self.assertRaises(ModelError):
                    LocalLLM(url).complete(MESSAGES)

    def test_truncation_and_tool_calls_are_not_answers(self):
        for choice in [{"finish_reason": "length", "message": {"content": "truncated"}},
                       {"message": {"content": "call", "tool_calls": [{"id": "1"}]}},
                       {"message": {"content": "call", "function_call": {"name": "x"}}}]:
            with self.subTest(choice=choice), endpoint({"choices": [choice]}) as (url, _):
                with self.assertRaises(ModelError):
                    LocalLLM(url).complete(MESSAGES)

    def test_response_bound(self):
        with endpoint(b"x" * 101) as (url, _):
            with self.assertRaisesRegex(ModelError, "byte budget"):
                LocalLLM(url, max_response_bytes=100).complete(MESSAGES)

    def test_request_bound(self):
        with self.assertRaisesRegex(ValueError, "byte budget"):
            LocalLLM(max_request_bytes=10).complete(MESSAGES)

    def test_local_url_validation(self):
        for url in ["https://example.com/v1", "http://192.168.1.1/v1", "file:///tmp/x",
                    "http://127.0.0.1:0", "http://127.0.0.1:65536", "http://127.0.0.1?a=1",
                    "http://user:pass@127.0.0.1/v1", "http://127.0.0.1/../v1", "", None]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                LocalLLM(url)
        self.assertEqual(LocalLLM("http://localhost:9000/v1/").base_url, "http://127.0.0.1:9000/v1")
        self.assertEqual(LocalLLM("http://[::1]:8080/v1").base_url, "http://[::1]:8080/v1")

    def test_parameter_validation(self):
        for kwargs in [{"timeout": 0}, {"timeout": float("nan")}, {"timeout": True},
                       {"max_tokens": True}, {"max_tokens": -1}, {"temperature": 9},
                       {"model": " "}, {"max_response_bytes": 0},
                       {"allow_private_network": "true"}, {"model": "bad\nname"}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                LocalLLM(**kwargs)

    def test_messages_validation(self):
        for messages in [[], None, ["user"], [{"role": "tool", "content": "x"}],
                         [{"role": "user", "content": None}]]:
            with self.subTest(messages=messages), self.assertRaises(ValueError):
                LocalLLM().complete(messages)

    def test_complete_json_accepts_object_only(self):
        for value in ["[]", "```json\n{}\n```", "{", "42"]:
            with self.subTest(value=value), patch.object(LocalLLM, "complete", return_value=value):
                with self.assertRaises(ModelError):
                    LocalLLM().complete_json(MESSAGES)
        with patch.object(LocalLLM, "complete", return_value='{"ok":true}'):
            self.assertEqual(LocalLLM().complete_json(MESSAGES), {"ok": True})

    def test_rfc1918_requires_explicit_opt_in(self):
        for host in ("10.0.0.1", "10.255.255.254", "172.16.0.1", "172.31.255.254",
                     "192.168.0.1", "192.168.255.254"):
            url = f"http://{host}:8080/v1"
            with self.subTest(host=host), self.assertRaises(ValueError):
                LocalLLM(url)
            self.assertEqual(LocalLLM(url, allow_private_network=True).base_url, url)
        with patch.dict(os.environ, {"EVERGOST_ALLOW_PRIVATE_NETWORK": "1"}):
            with self.assertRaises(ValueError):
                LocalLLM("http://192.168.10.20:8080/v1")

    def test_private_opt_in_rejects_public_special_mapped_and_named_hosts(self):
        hosts = ("8.8.8.8", "100.64.0.1", "169.254.169.254", "0.0.0.0", "198.18.0.1",
                 "192.0.2.1", "224.0.0.1", "255.255.255.255", "172.15.0.1", "172.32.0.1",
                 "192.167.1.1", "private.example", "localhost.example", "localhost.", "10.1",
                 "2130706433", "0177.0.0.1", "0x7f000001", "[::]", "[fc00::1]",
                 "[fe80::1]", "[2001:db8::1]", "[::ffff:192.168.10.20]",
                 "[::ffff:127.0.0.1]", "[::1%lo0]")
        for host in hosts:
            with self.subTest(host=host), self.assertRaises(ValueError):
                LocalLLM(f"http://{host}/v1", allow_private_network=True)

    def test_exact_remote_https_host_requires_explicit_opt_in(self):
        url = "https://inference.example.org/v1"
        with self.assertRaises(ValueError):
            LocalLLM(url)
        with patch.dict(os.environ, {"EVERGOST_ALLOW_REMOTE_HOST": "inference.example.org"}):
            with self.assertRaises(ValueError):
                LocalLLM(url)
        client = LocalLLM(url + "/", allow_remote_host="INFERENCE.EXAMPLE.ORG")
        self.assertEqual(client.base_url, url)
        self.assertEqual(client._allow_remote_host, "inference.example.org")
        client = LocalLLM("https://inference.example.org:8443/api/v1",
                          allow_remote_host="inference.example.org")
        self.assertEqual(client.base_url, "https://inference.example.org:8443/api/v1")

    def test_remote_opt_in_denies_http_mismatch_wildcards_and_url_components(self):
        host = "inference.example.org"
        for value in ("", True, "*", "*.example.org", "https://inference.example.org",
                      "inference.example.org:443", "inference.example.org/v1", "user@inference.example.org",
                      "inference.example.org.", "inference.example.org?x=1", "inference.example.org#x",
                      "inference.example.org\n", "inférence.example.org", "127.0.0.1", "[::1]"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                LocalLLM("https://inference.example.org/v1", allow_remote_host=value)
        for url in ("http://inference.example.org/v1", "https://other.inference.example.org/v1",
                    "https://user:pass@inference.example.org/v1", "https://inference.example.org/v1?x=1",
                    "https://inference.example.org/v1?", "https://inference.example.org/v1#",
                    "http://127.0.0.1/v1", "https://127.0.0.1/v1"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                LocalLLM(url, allow_remote_host=host, allow_private_network=True)

    def test_remote_requests_keep_auth_scoped_and_certificate_errors_safe(self):
        key = "synthetic-fixture-token"
        with patch.dict(os.environ, {"EVERGOST_TEST_KEY": key}):
            client = LocalLLM("https://inference.example.org/v1", model="auto",
                              allow_remote_host="inference.example.org", api_key_env="EVERGOST_TEST_KEY")
            # A local response fixture proves request construction; no DNS/TLS connection is made.
            with patch.object(client._opener, "open", return_value=io.BytesIO(b'{"data":[{"id":"fixture"}]}')) as opened:
                self.assertEqual(client.check()["model"], "fixture")
            request = opened.call_args.args[0]
            self.assertEqual(request.full_url, "https://inference.example.org/v1/models")
            self.assertEqual(request.get_header("Authorization"), "Bearer " + key)
            self.assertNotIn(key, repr(request.header_items()))
            handler = next(item for item in client._opener.handlers if isinstance(item, HTTPSHandler))
            # None uses urllib's verified default; a supplied context must also verify TLS.
            if handler._context is not None:
                self.assertTrue(handler._context.check_hostname)
                self.assertEqual(handler._context.verify_mode, ssl.CERT_REQUIRED)
            with patch.object(client._opener, "open", side_effect=URLError(ssl.SSLCertVerificationError(key))):
                try:
                    client.complete(MESSAGES)
                except ModelError as error:
                    self.assertNotIn(key, "".join(traceback.format_exception(type(error), error, error.__traceback__)))
                else:
                    self.fail("A certificate error must not be bypassed")

    def test_remote_hostname_permission_is_rechecked_before_every_request(self):
        client = LocalLLM("https://inference.example.org/v1", allow_remote_host="inference.example.org")
        with patch.object(client._opener, "open") as opened:
            for url in ("https://other.inference.example.org/v1", "http://inference.example.org/v1"):
                client.base_url = url
                with self.assertRaises(ValueError):
                    client.list_models()
            opened.assert_not_called()

    def test_url_controls_and_encoded_relative_paths_are_rejected(self):
        for url in (" http://127.0.0.1/v1", "http://127.0.0.1/\nv1",
                    "http://127.0.0.1/\tv1", "http://127.0.0.1/\\v1",
                    "http://127.0.0.1/%2e%2e/v1", "http://127.0.0.1/%0d/v1",
                    "http://127.0.0.1/%5c/v1", "http://127.0.0.1/v1#key"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                LocalLLM(url, allow_private_network=True)

    def test_authentication_reaches_both_methods_and_is_absent_from_diagnostics(self):
        key = "synthetic-fixture-token"
        body = {"choices": [{"message": {"content": "Synthetic completion text"}, "finish_reason": "stop"}]}
        with patch.dict(os.environ, {"EVERGOST_TEST_KEY": key}), endpoint(body) as (url, received):
            client = LocalLLM(url, model="auto", api_key_env="EVERGOST_TEST_KEY")
            with patch.object(client._opener, "open", wraps=client._opener.open) as opened:
                result = client.check(completion=True)
        self.assertEqual([row["method"] for row in received], ["GET", "POST"])
        self.assertTrue(all(row["headers"]["Authorization"] == f"Bearer {key}" for row in received))
        self.assertNotIn(key, repr(client))
        self.assertNotIn(key, repr(vars(client)))
        for call in opened.call_args_list:
            request = call.args[0]
            self.assertNotIn(key, repr(request.unredirected_hdrs))
            self.assertNotIn(key, repr(request.header_items()))
        self.assertNotIn(key, json.dumps(result))
        self.assertNotIn("Synthetic completion text", json.dumps(result))
        self.assertEqual(result, {"status": "ok", "models": ["fixture"],
                                  "model": "fixture", "completion_checked": True,
                                  "catalog": [{"id": "fixture"}], "catalog_source": "server_declared"})

    def test_library_authentication_is_explicit(self):
        with patch.dict(os.environ, {"EVERGOST_API_KEY": "synthetic-fixture-token"}), endpoint() as (url, received):
            LocalLLM(url).complete(MESSAGES)
        self.assertNotIn("Authorization", received[0]["headers"])

    def test_invalid_key_environment_fails_without_exposing_values(self):
        for name in ("", "9INVALID", "bad name", "bad\nname", "BAD=NAME", "é", "x" * 129):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "environment-variable name"):
                LocalLLM(api_key_env=name)
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "not set"):
                LocalLLM(api_key_env="EVERGOST_TEST_KEY")
        for key in ("", " ", "Bearer synthetic-token", "synthetic\r\nInjected: yes",
                    "synthetic\ttoken", "é", "abc=def", "x" * 4097):
            with self.subTest(kind=repr(key[:20])), patch.dict(os.environ, {"EVERGOST_TEST_KEY": key}):
                with self.assertRaises(ValueError) as raised:
                    LocalLLM(api_key_env="EVERGOST_TEST_KEY")
                if key.strip():
                    self.assertNotIn(key, str(raised.exception))

    def test_http_and_protocol_errors_do_not_echo_keys_or_raw_responses(self):
        key = "synthetic-fixture-token"
        with patch.dict(os.environ, {"EVERGOST_TEST_KEY": key}):
            with endpoint(body=key.encode(), status=401, reason=key) as (url, _):
                client = LocalLLM(url, api_key_env="EVERGOST_TEST_KEY")
                try:
                    client.complete(MESSAGES)
                except ModelError as error:
                    self.assertIn("HTTP 401", str(error))
                    self.assertNotIn(key, "".join(traceback.format_exception(type(error), error, error.__traceback__)))
                else:
                    self.fail("An HTTP failure must be reported")
            client = LocalLLM(api_key_env="EVERGOST_TEST_KEY")
            with patch.object(client._opener, "open", side_effect=BadStatusLine(key)):
                try:
                    client.complete(MESSAGES)
                except ModelError as error:
                    self.assertNotIn(key, "".join(traceback.format_exception(type(error), error, error.__traceback__)))
                else:
                    self.fail("A malformed HTTP response must be reported")

    def test_authenticated_model_probe_cannot_redirect(self):
        with endpoint() as (target, target_requests):
            with endpoint(status=302, headers={"Location": target + "/models"}) as (url, received):
                with patch.dict(os.environ, {"EVERGOST_TEST_KEY": "synthetic-fixture-token"}):
                    client = LocalLLM(url, api_key_env="EVERGOST_TEST_KEY")
                    with self.assertRaisesRegex(ModelError, "redirect"):
                        client.list_models()
        self.assertEqual(len(received), 1)
        self.assertEqual(target_requests, [])

    def test_models_probe_and_completion_ignore_proxy_environment(self):
        proxy_env = {"HTTP_PROXY": "http://127.0.0.1:1", "http_proxy": "http://127.0.0.1:1",
                     "HTTPS_PROXY": "http://127.0.0.1:1", "ALL_PROXY": "http://127.0.0.1:1",
                     "NO_PROXY": "", "no_proxy": ""}
        with patch.dict(os.environ, proxy_env), endpoint() as (url, received):
            self.assertTrue(LocalLLM(url, model=None).check(completion=True)["completion_checked"])
        self.assertEqual([row["path"] for row in received], ["/v1/models", "/v1/chat/completions"])

    def test_auto_model_uses_unique_server_identifier_and_caches_it(self):
        with endpoint(models_body={"data": [{"id": "synthetic/model-v1"}]}) as (url, received):
            client = LocalLLM(url, model="auto")
            client.complete(MESSAGES)
            client.complete(MESSAGES)
        self.assertEqual([row["method"] for row in received], ["GET", "POST", "POST"])
        self.assertTrue(all(row["body"]["model"] == "synthetic/model-v1" for row in received[1:]))
        self.assertEqual(client.model, "synthetic/model-v1")

    def test_auto_model_rejects_ambiguous_or_empty_lists_before_generation(self):
        for models in ([], [{"id": "fixture-a"}, {"id": "fixture-b"}]):
            with self.subTest(models=models), endpoint(models_body={"data": models}) as (url, received):
                with self.assertRaises(ModelError):
                    LocalLLM(url, model="auto").complete(MESSAGES)
            self.assertEqual([row["method"] for row in received], ["GET"])

    def test_explicit_model_check_requires_a_listed_id_and_handles_duplicates(self):
        models = {"data": [{"id": "fixture-a"}, {"id": "fixture-b"}, {"id": "fixture-a"}]}
        with endpoint(models_body=models) as (url, received):
            result = LocalLLM(url, model="fixture-b").check()
            with self.assertRaisesRegex(ModelError, "not listed"):
                LocalLLM(url, model="missing-fixture").check()
        self.assertEqual(result["model"], "fixture-b")
        self.assertEqual(result["models"], ["fixture-a", "fixture-b"])
        self.assertFalse(result["completion_checked"])
        self.assertTrue(all(row["method"] == "GET" for row in received))

    def test_metadata_check_can_report_choices_without_selecting_or_generating(self):
        models = {"data": [{"id": "fixture-a"}, {"id": "fixture-b"}]}
        with endpoint(models_body=models) as (url, received):
            client = LocalLLM(url, model="auto")
            result = client.check()
            with self.assertRaisesRegex(ModelError, "Multiple chat models"):
                client.check(completion=True)
        self.assertEqual(result, {"status": "selection_required", "models": ["fixture-a", "fixture-b"],
                                  "model": None, "completion_checked": False,
                                  "catalog": models["data"], "catalog_source": "server_declared"})
        self.assertEqual(client.model, "auto")
        self.assertTrue(all(row["method"] == "GET" for row in received))

    def test_atomic_catalog_preserves_declared_metadata_without_extra_fields(self):
        models = {"data": [{"id": "fixture-chat", "owned_by": "llama.cpp-upstream",
                            "context_length": 8192, "meta": {"n_ctx": 8192, "unused": "ignore"},
                            "unused": "ignore"}]}
        with endpoint(models_body=models) as (url, _):
            client = LocalLLM(url, model="auto")
            result = client.check()
            self.assertEqual(client.list_models(), ["fixture-chat"])
        self.assertEqual(result["catalog"], [{"id": "fixture-chat", "owned_by": "llama.cpp-upstream",
                                             "context_length": 8192, "meta": {"n_ctx": 8192}}])
        self.assertEqual(result["catalog_source"], "server_declared")
        self.assertEqual(result["model"], "fixture-chat")
        self.assertFalse(result["completion_checked"])

    def test_auto_selection_skips_atomic_embedding_and_remote_entries(self):
        models = {"data": [{"id": "fixture-embedding", "owned_by": "atomic-embedding"},
                            {"id": "fixture-remote", "owned_by": "remote"},
                            {"id": "fixture-chat", "owned_by": "llama.cpp"}]}
        with endpoint(models_body=models) as (url, received):
            client = LocalLLM(url, model="auto")
            client.complete(MESSAGES)
        self.assertEqual(client.model, "fixture-chat")
        self.assertEqual(received[1]["body"]["model"], "fixture-chat")

    def test_remote_or_embedding_only_catalog_requires_selection_without_post(self):
        catalogs = [[{"id": "fixture-remote", "owned_by": "remote"}],
                    [{"id": "fixture-embedding", "owned_by": "atomic-embedding"}],
                    [{"id": "fixture-remote", "owned_by": "remote"},
                     {"id": "fixture-embedding", "owned_by": "atomic-embedding"}]]
        for entries in catalogs:
            with self.subTest(entries=entries), endpoint(models_body={"data": entries}) as (url, received):
                client = LocalLLM(url, model="auto")
                result = client.check()
                self.assertEqual(result["status"], "selection_required")
                self.assertIsNone(result["model"])
                self.assertEqual(result["catalog"], entries)
                with self.assertRaisesRegex(ModelError, "explicit chat model"):
                    client.check(completion=True)
                with self.assertRaisesRegex(ModelError, "explicit chat model"):
                    client.complete(MESSAGES)
            self.assertTrue(all(row["method"] == "GET" for row in received))

    def test_explicit_remote_is_allowed_but_checked_embedding_is_refused(self):
        models = {"data": [{"id": "fixture-remote", "owned_by": "remote"},
                            {"id": "fixture-embedding", "owned_by": "atomic-embedding"}]}
        with endpoint(models_body=models) as (url, received):
            result = LocalLLM(url, model="fixture-remote").check(completion=True)
            embedding = LocalLLM(url, model="fixture-embedding")
            with self.assertRaisesRegex(ModelError, "embeddings"):
                embedding.check(completion=True)
            # A caller that inspected metadata through list_models gets the same guard.
            embedding.list_models()
            with self.assertRaisesRegex(ModelError, "embeddings"):
                embedding.complete(MESSAGES)
        self.assertEqual(result["model"], "fixture-remote")
        posts = [row for row in received if row["method"] == "POST"]
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["body"]["model"], "fixture-remote")

    def test_unknown_legacy_provider_is_compatible_without_local_execution_claim(self):
        with endpoint(models_body={"data": [{"id": "fixture", "owned_by": "legacy-provider"}]}) as (url, _):
            result = LocalLLM(url, model="auto").check(completion=True)
        self.assertEqual(result["model"], "fixture")
        self.assertEqual(result["catalog_source"], "server_declared")
        self.assertNotIn("local_execution_verified", result)

    def test_auto_choice_does_not_become_explicit_when_provider_metadata_changes(self):
        with endpoint(models_body={"data": [{"id": "fixture", "owned_by": "llama.cpp"}]}) as (url, _):
            client = LocalLLM(url, model="auto")
            self.assertEqual(client.check()["model"], "fixture")
        with endpoint(models_body={"data": [{"id": "fixture", "owned_by": "remote"}]}) as (url, received):
            client.base_url = url
            self.assertEqual(client.check()["status"], "selection_required")
            with self.assertRaisesRegex(ModelError, "explicit chat model"):
                client.check(completion=True)
            with self.assertRaisesRegex(ModelError, "explicit chat model"):
                client.complete(MESSAGES)
        self.assertTrue(all(row["method"] == "GET" for row in received))

    def test_catalog_bounds_conflicts_and_provider_credential_echo(self):
        entries = [{"id": "fixture", "owned_by": "x" * 129},
                   {"id": "fixture", "owned_by": "bad\nprovider"},
                   {"id": "fixture", "owned_by": ["remote"]},
                   {"id": "fixture", "context_length": 0},
                   {"id": "fixture", "context_length": True},
                   {"id": "fixture", "context_length": 10_000_001},
                   {"id": "fixture", "meta": {"n_ctx": "8192"}}]
        for entry in entries:
            with self.subTest(entry=entry), endpoint(models_body={"data": [entry]}) as (url, received):
                with self.assertRaises(ModelError):
                    LocalLLM(url, model="auto").check(completion=True)
            self.assertEqual([row["method"] for row in received], ["GET"])
        conflict = [{"id": "fixture", "owned_by": "llama.cpp"}, {"id": "fixture", "owned_by": "remote"}]
        with endpoint(models_body={"data": conflict}) as (url, _):
            with self.assertRaisesRegex(ModelError, "conflicting"):
                LocalLLM(url).list_models()
        key = "synthetic-fixture-token"
        with patch.dict(os.environ, {"EVERGOST_TEST_KEY": key}):
            with endpoint(models_body={"data": [{"id": "fixture", "owned_by": key}]}) as (url, _):
                with self.assertRaisesRegex(ModelError, "unsafe model metadata") as raised:
                    LocalLLM(url, api_key_env="EVERGOST_TEST_KEY").check()
        self.assertNotIn(key, str(raised.exception))

    def test_model_metadata_shape_and_entry_budgets(self):
        invalid = [b"not json", b"\xff", b"null", [], {}, {"data": {}}, {"data": [None]},
                   {"data": [{"id": ""}]}, {"data": [{"id": "bad\nname"}]},
                   {"data": [{"id": "x" * 257}]}, {"data": [{"id": "fixture"}] * 257}]
        for body in invalid:
            with self.subTest(body=repr(body)[:80]), endpoint(models_body=body) as (url, _):
                with self.assertRaises(ModelError):
                    LocalLLM(url).list_models()

    def test_probe_honors_response_and_timeout_limits(self):
        with endpoint(models_body=b"x" * 101) as (url, _):
            with self.assertRaisesRegex(ModelError, "byte budget"):
                LocalLLM(url, max_response_bytes=100).list_models()
        with endpoint(models_body=b"x" * 1_000_001) as (url, _):
            with self.assertRaisesRegex(ModelError, "byte budget"):
                LocalLLM(url).list_models()
        with endpoint(delay=0.15) as (url, _):
            with self.assertRaisesRegex(ModelError, "timeout"):
                LocalLLM(url, timeout=0.02).list_models()

    def test_probe_refuses_a_credential_echo_in_model_metadata(self):
        key = "synthetic-fixture-token"
        with patch.dict(os.environ, {"EVERGOST_TEST_KEY": key}):
            with endpoint(models_body={"data": [{"id": "echo-" + key}]}) as (url, _):
                with self.assertRaisesRegex(ModelError, "unsafe model metadata") as raised:
                    LocalLLM(url, api_key_env="EVERGOST_TEST_KEY").check()
        self.assertNotIn(key, str(raised.exception))

    def test_completion_refuses_a_credential_echo_before_returning_to_callers(self):
        key = "synthetic-fixture-token"
        for content in ("Echo: " + key, json.dumps({"answer": key})):
            body = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
            with self.subTest(content_type=content[:1]), patch.dict(os.environ, {"EVERGOST_TEST_KEY": key}):
                with endpoint(body) as (url, _):
                    client = LocalLLM(url, api_key_env="EVERGOST_TEST_KEY")
                    for method in (client.complete, client.complete_json):
                        with self.assertRaisesRegex(ModelError, "unsafe response content") as raised:
                            method(MESSAGES)
                        self.assertNotIn(key, str(raised.exception))

    def test_completion_probe_uses_only_fixed_prompt_and_small_token_budget(self):
        with endpoint() as (url, received):
            client = LocalLLM(url, model="auto", max_tokens=1024)
            client.check(completion=True)
        self.assertEqual(received[1]["body"]["messages"], [{"role": "user", "content": "Reply with OK only."}])
        self.assertEqual(received[1]["body"]["max_tokens"], 32)
        self.assertEqual(client.max_tokens, 1024)
        with self.assertRaises(ValueError):
            client.check(completion="yes")

    def test_invalid_messages_and_changed_public_url_fail_without_network(self):
        client = LocalLLM(model="auto")
        with patch.object(client._opener, "open") as opened:
            with self.assertRaises(ValueError):
                client.complete([])
            client.base_url = "https://example.com/v1"
            with self.assertRaises(ValueError):
                client.list_models()
            opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
