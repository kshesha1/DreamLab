"""Provider-independent request contract, limits and retry policy."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from ..errors import DreamLabError
from ..schema.canonical import digest, read_json
from ..schema.records import Pricing, ProviderConfig, parse_record


@dataclass(frozen=True)
class BridgeRequest:
    """The complete, documented HTTP bridge body. Nothing outside these fields is ever sent."""

    operation: str
    model: str
    system: str
    payload: dict[str, Any]
    response_schema: dict[str, Any]
    seed: int | None
    max_output_tokens: int

    def body(self) -> dict[str, Any]:
        return {"operation": self.operation, "model": self.model, "system": self.system,
                "payload": self.payload, "response_schema": self.response_schema, "seed": self.seed,
                "max_output_tokens": self.max_output_tokens}


@dataclass(frozen=True)
class BridgeResponse:
    text: str
    model_revision: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    request_id: str | None = None

    def usage(self) -> dict[str, int | None]:
        return {"input_tokens": self.input_tokens, "output_tokens": self.output_tokens}


class TransientRejection(Exception):
    """The provider explicitly did not process the request. Safe to retry."""


class UncertainCall(Exception):
    """The request may have been processed and billed. Never repeated silently."""


class TransportFailure(Exception):
    """A definite technical failure. Not retried."""


class Transport(Protocol):
    @property
    def external(self) -> bool: ...
    @property
    def origin(self) -> str: ...
    """`live`, `recorded` or `synthetic`. Every report label for model answers depends on it."""
    def wire(self, request: BridgeRequest) -> bytes: ...
    def send(self, request: BridgeRequest) -> BridgeResponse: ...


@dataclass(frozen=True)
class Provider:
    config: ProviderConfig
    transport: Transport

    @property
    def external(self) -> bool:
        return self.transport.external

    @property
    def origin(self) -> str:
        return self.transport.origin

    @property
    def digest(self) -> str:
        """Settings fingerprint. The environment variable name and secret are both excluded."""
        body = self.config.dump()
        body.pop("credential_env", None)
        if self.origin != "live":
            # Replayed answers come from the transcript, so its content is part of the reader's identity.
            body["origin"], body["content"] = self.origin, getattr(self.transport, "content_digest", None)
        return digest(body)

    def request(self, operation: str, system: str, payload: dict[str, Any], schema: dict[str, Any],
                seed: int | None = None) -> BridgeRequest:
        if operation not in self.config.scope:
            raise DreamLabError("PROVIDER_UNAVAILABLE", f"operation {operation} is outside the provider scope",
                                stage="provider", remedy="Add the operation to `scope` explicitly.")
        out = BridgeRequest(operation, self.config.model, system, payload, schema,
                            seed if self.config.seed_supported else None, self.config.max_output_tokens)
        size = len(self.transport.wire(out))
        if size > self.config.max_input_bytes:
            raise DreamLabError("CONSTRUCTION_LIMIT" if operation != "read" else "CONTEXT_OVERFLOW",
                                "request exceeds max_input_bytes; nothing was sent", stage="provider",
                                details={"bytes": size, "limit": self.config.max_input_bytes},
                                remedy="Use a smaller checkpoint window or raise the declared limit.")
        return out

    def max_call_cost(self) -> Decimal | None:
        """Safe upper bound per call. A token spans at least one byte, so bytes bound input tokens."""
        price = self.config.pricing
        if price == "declared_local_zero" or not self.external:
            return Decimal(0)
        if not isinstance(price, Pricing):
            return None
        return (Decimal(price.input_usd_per_million) * self.config.max_input_bytes
                + Decimal(price.output_usd_per_million) * self.config.max_output_tokens) / 1_000_000

    def actual_cost(self, response: BridgeResponse) -> Decimal | None:
        price = self.config.pricing
        if price == "declared_local_zero" or not self.external:
            return Decimal(0)
        if not isinstance(price, Pricing) or response.input_tokens is None or response.output_tokens is None:
            return None
        return (Decimal(price.input_usd_per_million) * response.input_tokens
                + Decimal(price.output_usd_per_million) * response.output_tokens) / 1_000_000


def backoff(attempt: int) -> float:
    return float(min(0.25 * 2 ** (attempt - 1), 2.0))


@dataclass
class CallMeter:
    """Construction-time accounting with the same hard-cap semantics as the run store."""

    provider: Provider
    max_retries: int = 2
    sleep: Callable[[float], None] = time.sleep
    calls: int = 0
    reserved: Decimal = Decimal(0)
    responses: tuple[BridgeResponse, ...] = ()

    def call(self, request: BridgeRequest) -> BridgeResponse:
        config = self.provider.config
        price = self.provider.max_call_cost()
        if price is None:
            raise DreamLabError("LIMIT_REACHED", "provider price is unknown, so a cost cap cannot be honored",
                                stage="provider", remedy="Declare token prices, or declared_local_zero for a "
                                "zero-cost loopback endpoint.")
        for attempt in range(1, self.max_retries + 2):
            if self.calls + 1 > config.max_calls or self.reserved + price > Decimal(config.max_cost_usd):
                raise DreamLabError("LIMIT_REACHED", "provider call or cost limit reached", stage="provider",
                                    details={"calls": self.calls, "max_calls": config.max_calls})
            self.calls += 1
            self.reserved += price
            try:
                response = self.provider.transport.send(request)
            except TransientRejection:
                if attempt > self.max_retries:
                    raise DreamLabError("PROVIDER_UNAVAILABLE", "provider rejected every attempt",
                                        stage="provider", remedy="Check the configured endpoint.") from None
                self.sleep(backoff(attempt))
                continue
            except UncertainCall:
                raise DreamLabError("UNCERTAIN_CALL", "a call may have completed without a response",
                                    stage="provider", remedy="Reconcile with the provider before retrying.") from None
            except TransportFailure as exc:
                raise DreamLabError("PROVIDER_UNAVAILABLE", str(exc), stage="provider",
                                    remedy="Check that the endpoint implements the configured contract.") from None
            self.responses += (response,)
            return response
        raise AssertionError("unreachable")

    def usage(self) -> dict[str, Any]:
        def total(name: str) -> int | None:
            values = [getattr(r, name) for r in self.responses]
            return None if any(v is None for v in values) else sum(values)
        costs = [self.provider.actual_cost(r) for r in self.responses]
        cost = None if any(c is None for c in costs) else str(sum((c for c in costs if c is not None), Decimal(0)))
        return {"calls": self.calls, "input_tokens": total("input_tokens"),
                "output_tokens": total("output_tokens"), "cost_usd": cost, "external": self.provider.external}


def with_limits(provider: Provider, **limits: Any) -> Provider:
    return replace(provider, config=provider.config.model_copy(update=limits))


def open_provider(source: Path | ProviderConfig, *, allow_remote: bool = False,
                  handler: Callable[[BridgeRequest], BridgeResponse] | None = None) -> Provider:
    """Resolve a configuration into a transport. No endpoint is contacted here."""
    from .http import HttpTransport, validate_endpoint
    from .recorded import FakeTransport, RecordedTransport

    if isinstance(source, Path):
        config = parse_record(ProviderConfig, read_json(source, stage="provider"), stage="provider")
        base = source.parent
    else:
        config, base = source, Path(".")
    if handler is not None:
        return Provider(config, FakeTransport(handler, chat=config.transport == "chat_json"))
    if config.transport == "recorded":
        if not config.transcript:
            raise DreamLabError("SCHEMA_INVALID", "recorded transport needs a transcript", stage="provider")
        return Provider(config, RecordedTransport.load(base / config.transcript))
    if not config.endpoint:
        raise DreamLabError("SCHEMA_INVALID", "HTTP transport needs an endpoint", stage="provider")
    endpoint = validate_endpoint(config, allow_remote)
    return Provider(config, HttpTransport(endpoint, chat=config.transport == "chat_json",
                                          credential_env=config.credential_env, timeout=config.timeout_seconds))


def request_digest(request: BridgeRequest) -> str:
    return digest(request.body())


__all__ = ["BridgeRequest", "BridgeResponse", "CallMeter", "Provider", "Transport", "TransientRejection",
           "TransportFailure", "UncertainCall", "backoff", "open_provider", "request_digest",
           "with_limits"]
