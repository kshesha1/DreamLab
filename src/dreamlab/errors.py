"""One structured error type. Messages carry safe identifiers only, never source text or secrets."""

from __future__ import annotations

from typing import Any

EXIT_CODES: dict[str, int] = {
    "SCHEMA_INVALID": 2, "DUPLICATE_ID": 2, "INVALID_LAW": 2,
    "CHECKPOINT_MISSING": 2, "SESSION_MISSING": 2, "SPAN_INVALID": 2, "CONFLICT": 2,
    "UNSUPPORTED_RECORD": 2, "DESTINATION_CONFLICT": 2,
    "UNKNOWN_SUPPORT": 2, "INCOMPATIBLE_ARM": 2,
    "INFEASIBLE_BUDGET": 2, "PLAN_TOO_LARGE": 2, "CONTEXT_OVERFLOW": 2,
    "MISSING_OPERAND": 2, "INCOMPLETE_GRID": 2, "PARITY_MISMATCH": 2,
    "NEEDS_REVIEW": 3, "INSUFFICIENT_FUTURES": 3,
    "FTS5_UNAVAILABLE": 4, "PROVIDER_UNAVAILABLE": 4, "EXECUTION_FAILED": 4, "REPLAY_REQUIRED": 4,
    "LIMIT_REACHED": 5, "UNCERTAIN_CALL": 5, "CONSTRUCTION_LIMIT": 5,
    "BOUNDARY_VIOLATION": 6, "HASH_MISMATCH": 6,
}


class DreamLabError(Exception):
    def __init__(self, code: str, message: str, *, stage: str = "", object_id: str | None = None,
                 remedy: str = "", details: Any = None) -> None:
        if code not in EXIT_CODES:
            raise ValueError(f"unregistered error code {code}")
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.stage = code, message, stage
        self.object_id, self.remedy, self.details = object_id, remedy, details

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.code]

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "stage": self.stage, "object_id": self.object_id,
                               "message": self.message, "remedy": self.remedy}
        if self.details is not None:
            out["details"] = self.details
        return out
