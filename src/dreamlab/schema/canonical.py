"""Strict JSON parsing, canonical serialization, digests, exact rationals and derived seeds."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from collections.abc import Iterable
from fractions import Fraction
from pathlib import Path
from typing import Any

from ..errors import DreamLabError

_RATIONAL = re.compile(r"(\d+)(?:/(\d+)|\.(\d+))?")


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("repeated JSON object key")
        out[key] = value
    return out


def _constant(_: str) -> Any:
    raise ValueError("non-finite number")


def _float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite number")
    return value


def strict_parse(text: str, *, parse_float: Any = _float) -> Any:
    """Parse strict JSON. Raises ValueError on duplicates, NaN, infinities or trailing content."""
    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant, parse_float=parse_float)
    except RecursionError as exc:
        raise ValueError("JSON nesting too deep") from exc


def strict_loads(text: str, *, stage: str = "parse", name: str | None = None) -> Any:
    try:
        value = strict_parse(text)
        canonical_bytes(value)  # rejects lone surrogates
        return value
    except json.JSONDecodeError as exc:
        raise DreamLabError("SCHEMA_INVALID", f"invalid JSON at line {exc.lineno} column {exc.colno}",
                            stage=stage, object_id=name, remedy="Supply one strict JSON document.") from None
    except (ValueError, UnicodeError) as exc:
        reason = "text is not valid Unicode" if isinstance(exc, UnicodeError) else str(exc)
        raise DreamLabError("SCHEMA_INVALID", reason, stage=stage, object_id=name,
                            remedy="Supply strict JSON without repeated keys or non-finite numbers.") from None


def read_text(path: Path, *, stage: str = "read") -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        raise DreamLabError("SCHEMA_INVALID", "input file not found", stage=stage, object_id=path.name,
                            remedy="Check the path.") from None
    except IsADirectoryError:
        raise DreamLabError("SCHEMA_INVALID", "expected a file, found a directory", stage=stage,
                            object_id=path.name) from None
    except UnicodeDecodeError:
        raise DreamLabError("UNSUPPORTED_RECORD", "file is not UTF-8 text", stage=stage,
                            object_id=path.name, remedy="Convert the source to UTF-8 text.") from None


def read_json(path: Path, *, stage: str = "read") -> Any:
    return strict_loads(read_text(path, stage=stage), stage=stage, name=path.name)


def canonical_text(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def canonical_bytes(obj: Any) -> bytes:
    return canonical_text(obj).encode("utf-8")


def digest(obj: Any) -> str:
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def text_digest(text: str) -> str:
    return digest_bytes(text.encode("utf-8"))


def write_bytes(path: Path, data: bytes) -> None:
    """Atomic replace so an interrupted write never leaves a truncated artifact."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def write_json(path: Path, obj: Any, *, pretty: bool = False) -> None:
    if pretty:
        text = json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        write_bytes(path, text.encode("utf-8"))
    else:
        write_bytes(path, canonical_bytes(obj))


def parse_fraction(value: Any) -> Fraction:
    """Accept only nonnegative exact strings such as "3/10", "0.3" or "1"."""
    if not isinstance(value, str) or not _RATIONAL.fullmatch(value) or not value.isascii():
        raise ValueError('expected an exact nonnegative string such as "3/10" or "0.3"')
    try:
        return Fraction(value)
    except ZeroDivisionError:
        raise ValueError("fraction has a zero denominator") from None


def frac(value: Fraction | int) -> str:
    return str(Fraction(value))


def derive_seed(master: int, stream: str, *parts: Any) -> int:
    """First eight bytes of SHA-256 over the master seed, a stream label and the listed identities."""
    return int.from_bytes(hashlib.sha256(canonical_bytes([master, stream, list(parts)])).digest()[:8], "big")


def diff_paths(left: Any, right: Any, path: str = "$") -> list[str]:
    """JSON paths that differ. Reports locations only, never the values."""
    if isinstance(left, dict) and isinstance(right, dict):
        out: list[str] = []
        for key in sorted(set(left) | set(right)):
            if key not in left or key not in right:
                out.append(f"{path}.{key}")
            else:
                out += diff_paths(left[key], right[key], f"{path}.{key}")
        return out
    if isinstance(left, list) and isinstance(right, list) and len(left) == len(right):
        out = []
        for i, (a, b) in enumerate(zip(left, right, strict=True)):
            out += diff_paths(a, b, f"{path}[{i}]")
        return out
    return [] if type(left) is type(right) and left == right else [path]


def unique(items: Iterable[Any]) -> list[Any]:
    return list(dict.fromkeys(items))
