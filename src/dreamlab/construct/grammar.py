"""The restricted assignment language shared by the rules builder and the assignment reader."""

from __future__ import annotations

import re
from typing import NamedTuple

STATEMENT = re.compile(
    r"^The (?P<subject>[A-Za-z][A-Za-z0-9_-]*) (?P<field>[a-z][a-z0-9_]*) is "
    r"(?P<value>[A-Za-z0-9][A-Za-z0-9_.@/-]*?)\.$"
)
REQUEST = re.compile(r"^For (?P<subject>[A-Za-z][A-Za-z0-9_-]*), return ")


class Assignment(NamedTuple):
    subject: str
    field: str
    value: str


def parse_assignment(line: str) -> Assignment | None:
    match = STATEMENT.fullmatch(line)
    return Assignment(match["subject"], match["field"], match["value"]) if match else None
