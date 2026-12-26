"""Offline transports: a verified transcript and an in-process fake."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import DreamLabError
from ..schema.canonical import canonical_bytes, digest, read_json
from .core import BridgeRequest, BridgeResponse, TransportFailure, request_digest
from .http import chat_body

TRANSCRIPT_SCHEMA = "dreamlab.transcript/1"


def entry(request: BridgeRequest, response: BridgeResponse) -> dict[str, Any]:
    return {"operation": request.operation, "request_digest": request_digest(request),
            "schema_digest": digest(request.response_schema),
            "response": {"text": response.text, "model_revision": response.model_revision,
                         "input_tokens": response.input_tokens, "output_tokens": response.output_tokens,
                         "request_id": response.request_id}}


@dataclass(frozen=True)
class RecordedTransport:
    """Replays only requests whose operation, response schema and full digest match a recording."""

    entries: dict[str, dict[str, Any]]
    external: bool = False
    origin: str = "recorded"
    content_digest: str | None = None

    @classmethod
    def load(cls, path: Path) -> RecordedTransport:
        body = read_json(path, stage="provider")
        if not isinstance(body, dict) or body.get("schema") != TRANSCRIPT_SCHEMA:
            raise DreamLabError("SCHEMA_INVALID", "unsupported transcript", stage="provider", object_id=path.name)
        return cls({e["request_digest"]: e for e in body["entries"]}, content_digest=digest(body["entries"]),
                   origin="synthetic" if body.get("synthetic") else "recorded")

    def wire(self, request: BridgeRequest) -> bytes:
        return canonical_bytes(request.body())

    def send(self, request: BridgeRequest) -> BridgeResponse:
        found = self.entries.get(request_digest(request))
        if found is None:
            raise TransportFailure(f"no recorded response matches this {request.operation} request")
        if found["operation"] != request.operation or found["schema_digest"] != digest(request.response_schema):
            raise TransportFailure("recorded operation or schema does not match")
        return BridgeResponse(**found["response"])


@dataclass(frozen=True)
class FakeTransport:
    """Runs the configured serialization, then hands the request to an in-process function."""

    handler: Callable[[BridgeRequest], BridgeResponse]
    chat: bool = True
    external: bool = True
    origin: str = "synthetic"

    def wire(self, request: BridgeRequest) -> bytes:
        return canonical_bytes(chat_body(request) if self.chat else request.body())

    def send(self, request: BridgeRequest) -> BridgeResponse:
        return self.handler(request)
