"""Safe error projections and their HTTP status."""

from __future__ import annotations

import re
from typing import Any

from ..errors import DreamLabError
from .models import ErrorBody

STATUS = {
    "FTS5_UNAVAILABLE": 503, "PROVIDER_UNAVAILABLE": 503, "EXECUTION_FAILED": 503,
    "LIMIT_REACHED": 409, "UNCERTAIN_CALL": 409, "DESTINATION_CONFLICT": 409, "HASH_MISMATCH": 409,
    "REPLAY_REQUIRED": 409, "BOUNDARY_VIOLATION": 403,
}
_PATHLIKE = re.compile(r"(?:[A-Za-z]:\\|~?/)[^\s'\",;)]*[/\\][^\s'\",;)]*")


class StudioError(Exception):
    """Errors that belong to the local API rather than to a measurement."""

    def __init__(self, status: int, code: str, message: str, remedy: str = "", details: Any = None) -> None:
        super().__init__(code)
        self.status = status
        self.body = ErrorBody(namespace="studio", code=code, message=message, remedy=remedy, details=details)


def not_found(what: str = "item") -> StudioError:
    return StudioError(404, "NOT_FOUND", f"This {what} is not available in this session.", "Return to the study list.")


def clean(value: Any, depth: int = 0) -> Any:
    """Keep short identifiers and counts. Anything shaped like a file path is withheld."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return _PATHLIKE.sub("(path withheld)", value[:400])
    if depth > 3:
        return None
    if isinstance(value, dict):
        return {str(k)[:120]: clean(v, depth + 1) for k, v in list(value.items())[:60]}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [clean(v, depth + 1) for v in list(value)[:60]]
    return None


def project(exc: Exception) -> tuple[int, ErrorBody]:
    if isinstance(exc, StudioError):
        return exc.status, exc.body
    if isinstance(exc, DreamLabError):
        return STATUS.get(exc.code, 422), ErrorBody(
            namespace="engine", code=exc.code, stage=exc.stage, object_id=clean(exc.object_id),
            message=clean(exc.message), remedy=clean(exc.remedy), details=clean(exc.details))
    # The exception text is not shown. It could quote a file or a provider reply.
    return 500, ErrorBody(namespace="studio", code="INTERNAL", message="The studio hit an unexpected error.",
                          remedy="Reload the study. The run on disk was not changed by viewing it.",
                          details={"type": type(exc).__name__})
