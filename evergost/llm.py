"""Bounded OpenAI-compatible inference over a loopback connection only.

No model weights are bundled. This client also works with a local llama-server.
It does not execute tool calls or treat generated text as executable code.
"""
from __future__ import annotations

import ipaddress
import json
import math
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class ModelError(RuntimeError):
    """The local model did not return a usable, complete response."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        fp.close()
        raise ModelError("The local inference endpoint attempted a redirect")


def _local_url(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("base_url must be a non-empty local URL")
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError as exc:
        raise ValueError("Invalid local inference URL") from exc
    if parts.scheme not in {"http", "https"}:
        raise ValueError("Only HTTP(S) local inference URLs are supported")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Credentials must not be embedded in the inference URL")
    if parts.query or parts.fragment:
        raise ValueError("The inference base URL cannot have a query or fragment")
    host = parts.hostname
    if host == "localhost":
        host = "127.0.0.1"  # Do not resolve a name that could point off-device.
    try:
        address = ipaddress.ip_address(host or "")
    except ValueError as exc:
        raise ValueError("The inference endpoint must use a loopback IP") from exc
    if not address.is_loopback:
        raise ValueError("The inference endpoint must stay on the local machine")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Invalid local inference port")
    host = f"[{host}]" if address.version == 6 else host
    netloc = host if port is None else f"{host}:{port}"
    path = parts.path.rstrip("/")
    if any(segment in {".", ".."} for segment in path.split("/")):
        raise ValueError("The inference path cannot contain relative segments")
    return urlunsplit((parts.scheme, netloc, path, "", ""))


class LocalLLM:
    """Small local chat client, with explicit timeout and request/response bounds."""

    def __init__(self, base_url="http://127.0.0.1:8080/v1", model="local",
                 timeout=30, max_tokens=1024, temperature=0.2,
                 max_response_bytes=4_000_000, max_request_bytes=2_000_000):
        self.base_url = _local_url(base_url)
        if not isinstance(model, str) or not model.strip() or len(model) > 256:
            raise ValueError("model must be a non-empty name of at most 256 characters")
        for name, value in (("timeout", timeout), ("temperature", temperature)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError(f"{name} must be finite")
        if not 0 < timeout <= 300:
            raise ValueError("timeout must be in (0, 300] seconds")
        if not 0 <= temperature <= 2:
            raise ValueError("temperature must be between 0 and 2")
        for name, value, maximum in (("max_tokens", max_tokens, 131072),
                                     ("max_response_bytes", max_response_bytes, 32_000_000),
                                     ("max_request_bytes", max_request_bytes, 32_000_000)):
            if type(value) is not int or not 1 <= value <= maximum:
                raise ValueError(f"{name} must be a positive integer no greater than {maximum}")
        self.model = model
        self.timeout = float(timeout)
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.max_response_bytes = max_response_bytes
        self.max_request_bytes = max_request_bytes
        # A local endpoint must not send private conversation data through HTTP_PROXY.
        self._opener = build_opener(ProxyHandler({}), _NoRedirect())

    def complete(self, messages: list[dict]) -> str:
        if not isinstance(messages, list) or not messages:
            raise ValueError("messages must be a non-empty list")
        clean = []
        for item in messages:
            if not isinstance(item, dict) or item.get("role") not in {"system", "user", "assistant"}:
                raise ValueError("Each message needs a supported role")
            if not isinstance(item.get("content"), str):
                raise ValueError("Each message needs string content")
            clean.append({"role": item["role"], "content": item["content"]})
        payload = json.dumps({"model": self.model, "messages": clean,
                              "temperature": self.temperature,
                              "max_tokens": self.max_tokens, "stream": False},
                             ensure_ascii=False).encode("utf-8")
        if len(payload) > self.max_request_bytes:
            raise ValueError("The inference request exceeds the configured byte budget")
        request = Request(self.base_url + "/chat/completions", data=payload,
                          headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                data = response.read(self.max_response_bytes + 1)
        except ModelError:
            raise
        except HTTPError as exc:
            exc.close()
            raise ModelError(f"Local inference returned HTTP {exc.code}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise ModelError("Cannot complete local inference; check the server and timeout") from exc
        if len(data) > self.max_response_bytes:
            raise ModelError("The inference response exceeds the configured byte budget")
        try:
            body = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ModelError("Local inference returned invalid JSON") from exc
        if not isinstance(body, dict) or not isinstance(body.get("choices"), list) or not body["choices"]:
            raise ModelError("Local inference returned no choices")
        choice = body["choices"][0]
        if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
            raise ModelError("Local inference returned a malformed choice")
        if choice.get("finish_reason") == "length":
            raise ModelError("Local inference stopped at the token budget; no complete answer is available")
        message = choice["message"]
        if message.get("tool_calls") or message.get("function_call"):
            raise ModelError("Tool calls are not supported by this local text client")
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ModelError("Local inference returned no text")
        return content.strip()

    def complete_json(self, messages: list[dict]) -> dict:
        """Require a single JSON object; malformed or truncated output is rejected."""
        raw = self.complete(messages)
        try:
            result = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ModelError("The model did not return the requested JSON object") from exc
        if not isinstance(result, dict):
            raise ModelError("The model result must be a JSON object")
        return result
