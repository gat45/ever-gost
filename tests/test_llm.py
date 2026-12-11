import json
import threading
import time
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from evergost.llm import LocalLLM, ModelError


MESSAGES = [{"role": "user", "content": "Bonjour"}]


@contextmanager
def endpoint(body=None, status=200, headers=None, delay=0):
    received = []
    if body is None:
        body = {"choices": [{"message": {"content": "Réponse locale"}, "finish_reason": "stop"}]}
    payload = body if isinstance(body, bytes) else json.dumps(body).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            received.append({"path": self.path, "body": json.loads(data)})
            if delay:
                time.sleep(delay)
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                for key, value in (headers or {}).items():
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(payload)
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
                       {"model": " "}, {"max_response_bytes": 0}]:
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


if __name__ == "__main__":
    unittest.main()
