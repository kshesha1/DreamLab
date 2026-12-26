"""Standard-library HTTP transport. No proxies, redirects, discovery, cookies or ambient sessions."""

from __future__ import annotations

import http.client
import os
import ssl
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import SplitResult, urlsplit

from ..errors import DreamLabError
from ..schema.canonical import canonical_bytes, canonical_text, strict_parse
from ..schema.records import ProviderConfig
from .core import BridgeRequest, BridgeResponse, TransientRejection, TransportFailure, UncertainCall

LOOPBACK = {"127.0.0.1", "::1", "localhost"}
MAX_RESPONSE = 4_000_000


def validate_endpoint(config: ProviderConfig, allow_remote: bool) -> SplitResult:
    url = urlsplit(config.endpoint or "")
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.query or url.fragment:
        raise DreamLabError("SCHEMA_INVALID", "endpoint must be a plain http(s) URL without credentials or query",
                            stage="provider")
    if url.hostname in LOOPBACK:
        return url
    if config.trust != "remote":
        raise DreamLabError("BOUNDARY_VIOLATION", "a non-loopback endpoint is configured with loopback trust",
                            stage="provider", remedy='Set trust to "remote" and pass --allow-remote.')
    if not allow_remote:
        raise DreamLabError("PROVIDER_UNAVAILABLE", "remote access was not enabled", stage="provider",
                            remedy="Pass --allow-remote after reviewing the data scope and limits.")
    if url.scheme != "https":
        raise DreamLabError("SCHEMA_INVALID", "remote endpoints require https", stage="provider")
    if "scope" not in config.model_fields_set or config.pricing in ("unknown", "declared_local_zero"):
        raise DreamLabError("LIMIT_REACHED", "remote endpoints require an explicit scope and token prices",
                            stage="provider", remedy="Declare `scope`, `pricing`, `max_calls` and `max_cost_usd`.")
    return url


def chat_body(request: BridgeRequest) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": request.model, "temperature": 0, "max_tokens": request.max_output_tokens, "stream": False,
        "messages": [
            {"role": "system", "content": request.system + "\n\nResponse JSON shape:\n"
             + canonical_text(request.response_schema)},
            {"role": "user", "content": canonical_text(request.payload)}]}
    if request.seed is not None:
        body["seed"] = request.seed
    return body


def _count(usage: Any, *names: str) -> int | None:
    if isinstance(usage, dict):
        for name in names:
            if isinstance(usage.get(name), int) and not isinstance(usage[name], bool) and usage[name] >= 0:
                return int(usage[name])
    return None


def parse_envelope(raw: bytes, chat: bool) -> BridgeResponse:
    try:
        # Provider envelopes may contain extra members. Only the model text is subject to grading.
        body = strict_parse(raw.decode("utf-8"))
        usage = body.get("usage")
        if chat:
            text = body["choices"][0]["message"]["content"]
            if not isinstance(text, str):
                raise TypeError
            revision, rid = body.get("system_fingerprint") or body.get("model"), body.get("id")
        else:
            if not isinstance(body["output"], dict):
                raise TypeError
            text, revision, rid = canonical_text(body["output"]), body.get("model_revision"), body.get("request_id")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise TransportFailure("response does not contain the required transport envelope") from None
    return BridgeResponse(text, revision if isinstance(revision, str) else None,
                          _count(usage, "input_tokens", "prompt_tokens"),
                          _count(usage, "output_tokens", "completion_tokens"),
                          rid if isinstance(rid, str) else None)


@dataclass(frozen=True)
class HttpTransport:
    url: SplitResult
    chat: bool
    credential_env: str | None = field(repr=False)
    timeout: int
    external: bool = True
    origin: str = "live"

    def wire(self, request: BridgeRequest) -> bytes:
        return canonical_bytes(chat_body(request) if self.chat else request.body())

    def send(self, request: BridgeRequest) -> BridgeResponse:
        headers = {"Content-Type": "application/json", "Accept": "application/json", "Connection": "close",
                   "User-Agent": "dreamlab"}
        if self.credential_env:
            secret = os.environ.get(self.credential_env)
            if not secret:
                raise TransportFailure("the configured credential environment variable is not set")
            headers["Authorization"] = f"Bearer {secret}"
        deadline = time.monotonic() + self.timeout
        host = str(self.url.hostname)
        conn: http.client.HTTPConnection
        if self.url.scheme == "https":
            conn = http.client.HTTPSConnection(host, self.url.port, timeout=self.timeout,
                                               context=ssl.create_default_context())
        else:
            conn = http.client.HTTPConnection(host, self.url.port, timeout=self.timeout)
        try:
            try:
                conn.connect()
            except ssl.SSLError:
                raise TransportFailure("TLS negotiation failed") from None
            except OSError:
                raise TransientRejection from None
            try:
                conn.request("POST", self.url.path or "/", self.wire(request), headers)
                response = conn.getresponse()
                chunks: list[bytes] = []
                size = 0
                while True:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise TimeoutError
                    if conn.sock is not None:
                        conn.sock.settimeout(left)
                    chunk = response.read1(65536)
                    if not chunk:
                        break
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > MAX_RESPONSE:
                        raise TransportFailure("response exceeds the size limit")
            except (OSError, http.client.HTTPException):
                raise UncertainCall from None
        finally:
            conn.close()
        if response.status in (408, 429, 503):
            raise TransientRejection
        if response.status >= 500:
            raise UncertainCall
        if not 200 <= response.status < 300:
            raise TransportFailure(f"endpoint returned HTTP status {response.status}")
        return parse_envelope(b"".join(chunks), self.chat)


