"""Bounded inference over loopback, an opted-in LAN or one named HTTPS host.

No model weights are bundled. This client also works with a local llama-server.
It does not execute tool calls or treat generated text as executable code.
"""
from __future__ import annotations

import ipaddress
import json
import math
import os
import re
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit, urlunsplit
from urllib.request import (HTTPHandler, HTTPRedirectHandler, HTTPSHandler,
                            ProxyHandler, Request, build_opener)


_PRIVATE_NETWORKS = tuple(ipaddress.ip_network(value) for value in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
_MAX_MODELS = 256
_MAX_MODELS_BYTES = 1_000_000
_MAX_MODEL_CONTEXT = 10_000_000
# Atomic Chat's public model catalog uses these provider labels. They are
# server declarations, not proof of where inference executes.
_EMBEDDING_PROVIDERS = frozenset({"atomic-embedding"})
_REMOTE_PROVIDERS = frozenset({"remote"})


class _Authorization(str):
    """Keep a bearer header out of ordinary request/client repr diagnostics."""

    def __repr__(self):
        return "'<redacted>'"


def _authorization_from_env(name):
    if name is None:
        return None
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", name):
        raise ValueError("api_key_env must be an environment-variable name")
    key = os.environ.get(name)
    if key is None:
        raise ValueError("The API-key environment variable is not set")
    # RFC 6750 bearer-token syntax also rejects spaces, CR/LF and non-ASCII text.
    if not key or len(key) > 4096 or not re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", key):
        raise ValueError("The API-key environment variable must contain a valid bearer token")
    return _Authorization("Bearer " + key)


def _valid_model(value):
    return (isinstance(value, str) and 1 <= len(value) <= 256 and bool(value.strip())
            and not any(ord(char) < 32 or ord(char) == 127 for char in value))


def _remote_hostname(value):
    if value is None:
        return None
    if not isinstance(value, str) or not 1 <= len(value) <= 253 or not value.isascii():
        raise ValueError("allow_remote_host must be one exact ASCII DNS hostname")
    labels = value.split(".")
    if (len(labels) < 2 or not labels[-1][0:1].isalpha()
            or any(not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                   for label in labels)):
        raise ValueError("allow_remote_host must be one exact DNS hostname without a scheme, port or wildcard")
    return value.lower()


class ModelError(RuntimeError):
    """The local model did not return a usable, complete response."""


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        fp.close()
        raise ModelError("The local inference endpoint attempted a redirect")


def _local_url(value: str, *, allow_private_network=False, allow_remote_host=None) -> str:
    if type(allow_private_network) is not bool:
        raise ValueError("allow_private_network must be a boolean")
    remote_host = _remote_hostname(allow_remote_host)
    if not isinstance(value, str) or not value or len(value) > 4096:
        raise ValueError("base_url must be a non-empty local URL")
    # urlsplit silently removes some controls; reject them before parsing.
    if any(ord(char) <= 32 or ord(char) >= 127 for char in value) or "\\" in value:
        raise ValueError("The inference URL contains invalid characters")
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise ValueError("Invalid local inference URL") from None
    if parts.scheme not in {"http", "https"}:
        raise ValueError("Only HTTP(S) local inference URLs are supported")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Credentials must not be embedded in the inference URL")
    if parts.query or parts.fragment or (remote_host is not None and ("?" in value or "#" in value)):
        raise ValueError("The inference base URL cannot have a query or fragment")
    host = parts.hostname
    if remote_host is not None:
        if parts.scheme != "https":
            raise ValueError("An explicitly allowed remote host requires HTTPS")
        if host != remote_host:
            raise ValueError("The inference URL must match allow_remote_host exactly")
        host = remote_host
    else:
        if host == "localhost":
            host = "127.0.0.1"  # Do not resolve a name that could point off-device.
        if not host or "%" in host:
            raise ValueError("The inference endpoint must use an allowed IP literal or an explicitly allowed HTTPS host")
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            raise ValueError("The inference endpoint must use an allowed IP literal or an explicitly allowed HTTPS host") from None
        # is_private also includes special-purpose ranges. Use RFC 1918 explicitly.
        loopback = (address.is_loopback if address.version == 4
                    else address == ipaddress.IPv6Address("::1"))
        private = address.version == 4 and any(address in network for network in _PRIVATE_NETWORKS)
        if not loopback and not (allow_private_network and private):
            raise ValueError("The endpoint requires loopback, or an RFC 1918 IPv4 literal with "
                             "allow_private_network enabled")
        host = f"[{address}]" if address.version == 6 else str(address)
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Invalid local inference port")
    netloc = host if port is None else f"{host}:{port}"
    path = parts.path.rstrip("/")
    try:
        decoded_path = unquote(path, errors="strict")
    except UnicodeError:
        raise ValueError("The inference URL has an invalid path") from None
    if (any(segment in {".", ".."} for segment in decoded_path.split("/"))
            or "\\" in decoded_path
            or any(ord(char) < 32 or ord(char) == 127 for char in decoded_path)):
        raise ValueError("The inference path cannot contain relative segments")
    return urlunsplit((parts.scheme, netloc, path, "", ""))


class LocalLLM:
    """Small chat client for explicitly permitted endpoints, with bounded I/O."""

    def __init__(self, base_url="http://127.0.0.1:8080/v1", model="local",
                 timeout=30, max_tokens=1024, temperature=0.2,
                 max_response_bytes=4_000_000, max_request_bytes=2_000_000,
                 *, allow_private_network=False, api_key_env=None, allow_remote_host=None):
        self.base_url = _local_url(base_url, allow_private_network=allow_private_network,
                                   allow_remote_host=allow_remote_host)
        if model is None:
            model = "auto"
        if not _valid_model(model):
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
        self._allow_private_network = allow_private_network
        self._allow_remote_host = _remote_hostname(allow_remote_host)
        self._authorization = _authorization_from_env(api_key_env)
        self._checked_catalog = None
        self._catalog_base_url = None
        self._auto_selected_model = None
        # No proxy discovery (including Windows system proxies), redirects or
        # HTTP wire debugging. All authenticated requests use this same opener.
        self._opener = build_opener(ProxyHandler({}), _NoRedirect(),
                                    HTTPHandler(debuglevel=0), HTTPSHandler(debuglevel=0))

    def _request_json(self, suffix, payload=None, *, response_limit=None):
        # Validate again if application code has changed the public base_url.
        base_url = _local_url(self.base_url, allow_private_network=self._allow_private_network,
                              allow_remote_host=self._allow_remote_host)
        headers = {"Accept": "application/json"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        request = Request(base_url + suffix, data=payload, headers=headers,
                          method="GET" if payload is None else "POST")
        if self._authorization is not None:
            # Never copy authorization to a redirected request, even if an
            # application's opener is changed later.
            request.add_unredirected_header("Authorization", self._authorization)
        limit = min(self.max_response_bytes, response_limit or self.max_response_bytes)
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                data = response.read(limit + 1)
        except ModelError:
            raise
        except HTTPError as exc:
            code = exc.code
            exc.close()
            # Do not include an error body, reason, headers or chained exception:
            # a server can echo the Authorization value in any of them.
            raise ModelError(f"Local inference returned HTTP {code}") from None
        except (URLError, OSError, HTTPException, ValueError):
            raise ModelError("Cannot complete local inference; check the server and timeout") from None
        if len(data) > limit:
            raise ModelError("The inference response exceeds the configured byte budget")
        try:
            return json.loads(data.decode("utf-8"))
        except (UnicodeError, ValueError, RecursionError):
            raise ModelError("Local inference returned invalid JSON") from None

    def list_models(self) -> list[str]:
        """Read bounded metadata from /models; never load or download a model."""
        return [entry["id"] for entry in self._list_model_catalog()]

    def _list_model_catalog(self):
        body = self._request_json("/models", response_limit=_MAX_MODELS_BYTES)
        if not isinstance(body, dict) or not isinstance(body.get("data"), list):
            raise ModelError("Local inference returned a malformed model list")
        entries = body["data"]
        if len(entries) > _MAX_MODELS:
            raise ModelError("The model list exceeds the configured entry budget")
        catalog = {}
        for entry in entries:
            if not isinstance(entry, dict) or not _valid_model(entry.get("id")):
                raise ModelError("Local inference returned a malformed model identifier")
            identifier = entry["id"]
            # Model metadata is printable by the health command. Refuse an
            # endpoint's echoed credential instead of returning it to stdout.
            if self._authorization is not None and self._authorization[7:] in identifier:
                raise ModelError("Local inference returned unsafe model metadata")
            item = {"id": identifier}
            owner = entry.get("owned_by")
            if owner is not None:
                if not _valid_model(owner) or len(owner) > 128:
                    raise ModelError("Local inference returned malformed provider metadata")
                if self._authorization is not None and self._authorization[7:] in owner:
                    raise ModelError("Local inference returned unsafe model metadata")
                item["owned_by"] = owner.strip()
            meta = entry.get("meta")
            for name, value in (("context_length", entry.get("context_length")),
                                ("n_ctx", meta.get("n_ctx") if isinstance(meta, dict) else None)):
                if value is None:
                    continue
                if type(value) is not int or not 1 <= value <= _MAX_MODEL_CONTEXT:
                    raise ModelError("Local inference returned malformed context metadata")
                if name == "n_ctx":
                    item["meta"] = {"n_ctx": value}
                else:
                    item[name] = value
            if identifier in catalog and catalog[identifier] != item:
                raise ModelError("Local inference returned conflicting model metadata")
            catalog[identifier] = item
        self._checked_catalog = list(catalog.values())
        self._catalog_base_url = self.base_url
        return self._checked_catalog

    @staticmethod
    def _auto_candidates(catalog):
        return [entry for entry in catalog
                if entry.get("owned_by", "").casefold() not in _EMBEDDING_PROVIDERS | _REMOTE_PROVIDERS]

    def _uses_auto_selection(self):
        return self.model == "auto" or self.model == self._auto_selected_model

    def _select_model(self, catalog):
        if not catalog:
            raise ModelError("Local inference returned no available models")
        if self._uses_auto_selection():
            candidates = self._auto_candidates(catalog)
            if not candidates:
                raise ModelError("No model is eligible for automatic chat selection; "
                                 "set an explicit chat model name")
            if len(candidates) != 1:
                raise ModelError("Multiple chat models are available; set an explicit model name")
            self.model = candidates[0]["id"]
            self._auto_selected_model = self.model
        else:
            selected = next((entry for entry in catalog if entry["id"] == self.model), None)
            if selected is None:
                raise ModelError("The requested model is not listed by the local server")
            if selected.get("owned_by", "").casefold() in _EMBEDDING_PROVIDERS:
                raise ModelError("The requested model is advertised for embeddings, not chat")
        return self.model

    def check(self, completion=False) -> dict:
        """Inspect model metadata and optionally test one fixed, harmless prompt.

        The result never contains generated text, request headers, or a key.
        A successful metadata check alone does not demonstrate generation.
        """
        if type(completion) is not bool:
            raise ValueError("completion must be a boolean")
        catalog = self._list_model_catalog()
        result = {"status": "ok", "models": [entry["id"] for entry in catalog],
                  "catalog": catalog, "catalog_source": "server_declared",
                  "model": None, "completion_checked": False}
        if self._uses_auto_selection() and catalog and len(self._auto_candidates(catalog)) != 1 and not completion:
            result["status"] = "selection_required"
            return result
        selected = self._select_model(catalog)
        if completion:
            self._complete([{"role": "user", "content": "Reply with OK only."}],
                           max_tokens=min(self.max_tokens, 32))
        result.update(model=selected, completion_checked=completion)
        return result

    def complete(self, messages: list[dict]) -> str:
        return self._complete(messages, max_tokens=self.max_tokens)

    def _complete(self, messages: list[dict], *, max_tokens) -> str:
        if not isinstance(messages, list) or not messages:
            raise ValueError("messages must be a non-empty list")
        clean = []
        for item in messages:
            if not isinstance(item, dict) or item.get("role") not in {"system", "user", "assistant"}:
                raise ValueError("Each message needs a supported role")
            if not isinstance(item.get("content"), str):
                raise ValueError("Each message needs string content")
            clean.append({"role": item["role"], "content": item["content"]})
        if self.model == "auto":
            self._select_model(self._list_model_catalog())
        elif self._checked_catalog is not None and self._catalog_base_url == self.base_url:
            # An explicit identifier still works without a metadata route; once
            # metadata is checked, do not send a chat request to a known embedder.
            self._select_model(self._checked_catalog)
        payload = json.dumps({"model": self.model, "messages": clean,
                              "temperature": self.temperature,
                              "max_tokens": max_tokens, "stream": False},
                             ensure_ascii=False).encode("utf-8")
        if len(payload) > self.max_request_bytes:
            raise ValueError("The inference request exceeds the configured byte budget")
        body = self._request_json("/chat/completions", payload)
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
        if self._authorization is not None and self._authorization[7:] in content:
            # Callers may save generated text as a workflow result. Stop a
            # credential echoed by the server before it reaches those callers.
            raise ModelError("Local inference returned unsafe response content")
        return content.strip()

    def complete_json(self, messages: list[dict]) -> dict:
        """Require a single JSON object; malformed or truncated output is rejected."""
        raw = self.complete(messages)
        try:
            result = json.loads(raw)
        except (ValueError, RecursionError):
            raise ModelError("The model did not return the requested JSON object") from None
        if not isinstance(result, dict):
            raise ModelError("The model result must be a JSON object")
        return result
