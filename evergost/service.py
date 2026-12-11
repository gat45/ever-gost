"""Loopback-only web interface. Each API request requires a launch-scoped token."""

import hmac
import json
import secrets
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .memory import Store
from .workflow import Runner


def make_server(db_path, port=0, llm=None, token=None):
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("Invalid web port")
    if str(db_path) == ":memory:":
        raise ValueError("Web service requires a persistent database file")
    token = token or secrets.token_urlsafe(32)
    if not isinstance(token, str) or len(token) < 24 or not token.isascii():
        raise ValueError("API token is too short")
    with Store(db_path):
        pass
    run_lock = threading.Lock()
    ui = Path(__file__).with_name("ui.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # Avoid logging task text, tokens or local paths.

        def _send(self, status, value, html=False):
            body = value if html else json.dumps(value, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _local_origin(self):
            port = self.server.server_address[1]
            hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (origin is None or origin in {"http://" + h for h in hosts})

        def _authorized(self):
            supplied = self.headers.get("Authorization", "")
            return self._local_origin() and supplied.isascii() and hmac.compare_digest(supplied, "Bearer " + token)

        def do_GET(self):
            parts = urlsplit(self.path)
            if parts.path == "/" and self._local_origin():
                self._send(200, ui, html=True)
                return
            if not self._authorized():
                self._send(401, {"error": "Local authentication required"})
                return
            params = parse_qs(parts.query)
            scope = params.get("scope", ["global"])[0]
            try:
                with Store(db_path) as store:
                    if parts.path == "/api/status":
                        value = {"counts": store.stats(), "model_configured": llm is not None}
                    elif parts.path == "/api/profile":
                        value = store.profile(scope)
                    elif parts.path == "/api/observations":
                        value = store.observations(params.get("status", [None])[0])
                    elif parts.path == "/api/runs":
                        runner = Runner(store)
                        value = runner.report(params["id"][0]) if "id" in params else runner.list()
                    elif parts.path == "/api/progress":
                        from .progress import progress_report
                        value = progress_report(store, scope, params.get("cohort", [None])[0])
                    elif parts.path == "/api/lessons":
                        from .learning import relevant_feedback
                        value = relevant_feedback(store, params.get("q", [""])[0], scope)
                    elif parts.path == "/api/recall":
                        value = store.recall(params.get("q", [""])[0], scope)
                    else:
                        self._send(404, {"error": "Unknown route"}); return
                self._send(200, value)
            except (ValueError, sqlite3.Error) as exc:
                self._send(400, {"error": str(exc)})

        def do_POST(self):
            if not self._authorized():
                self._send(401, {"error": "Local authentication required"}); return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 1 <= size <= 100_000 or self.headers.get_content_type() != "application/json":
                    raise ValueError("Send a JSON body of at most 100000 bytes")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("JSON body must be an object")
                with Store(db_path) as store:
                    if self.path == "/api/review":
                        if type(data.get("id")) is not int or type(data.get("accepted")) is not bool:
                            raise ValueError("Review requires integer id and boolean accepted")
                        found = next((o for o in store.observations() if o["id"] == data["id"]), None)
                        if found is None:
                            raise ValueError("Unknown observation")
                        value = store.review_observation(data["id"], data["accepted"],
                            scope=data.get("scope", found["scope"]), reason=data.get("reason", ""))
                    elif self.path == "/api/grade":
                        from .progress import review_run
                        if set(data) != {"run_id", "scores", "cohort", "source"}:
                            raise ValueError("Explicit run rating requires run_id, scores, cohort and source")
                        value = review_run(store, **data)
                    elif self.path == "/api/learn":
                        from .learning import record_feedback
                        fields = ("scope", "situation", "method", "outcome", "lesson", "source")
                        if set(data) != set(fields):
                            raise ValueError("Explicit user feedback requires all six fields")
                        value = record_feedback(store, **data)
                    elif self.path == "/api/cancel":
                        value = Runner(store).cancel(data.get("id", ""))
                    elif self.path in ("/api/run", "/api/resume"):
                        if not run_lock.acquire(blocking=False):
                            self._send(409, {"error": "A research run is active. You can still cancel it."}); return
                        try:
                            runner = Runner(store, llm)
                            if self.path == "/api/run":
                                offline = data.get("offline", False)
                                if type(offline) is not bool:
                                    raise ValueError("offline must be a boolean")
                                value = runner.start(data.get("task", ""), data.get("scope", "global"),
                                                     data.get("sources", []), data.get("max_calls", 7), offline,
                                                     iterative=data.get("iterative", False))
                            else:
                                value = runner.resume(data.get("id", ""), data.get("extra_calls", 0))
                        finally:
                            run_lock.release()
                    else:
                        self._send(404, {"error": "Unknown route"}); return
                self._send(200, value)
            except (ValueError, TypeError, sqlite3.Error) as exc:
                self._send(400, {"error": str(exc)})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.auth_token = token
    server.daemon_threads = True
    return server


def serve(db_path, port=8787, llm=None):
    server = make_server(db_path, port, llm)
    print(f"Open http://127.0.0.1:{server.server_address[1]}/#token={server.auth_token}", flush=True)
    print("Local service running. Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
