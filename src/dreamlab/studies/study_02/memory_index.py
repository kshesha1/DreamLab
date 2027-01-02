"""Study 02, component 1. Index only the dialogue visible at one LoCoMo checkpoint."""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from ...errors import DreamLabError
from ...recovery.lexical import POLICY_VERSION, ReadOnlyIndex
from ...schema.canonical import digest, read_json
from ...schema.records import Id, Record, parse_record

DEFAULT_DATA = Path("work/locomo/locomo10.json")
NonBlank = Annotated[str, Field(pattern=r"\S")]


class MemoryTurn(Record):
    conversation_id: Id
    turn_id: Annotated[str, Field(pattern=r"^D[1-9][0-9]*:[1-9][0-9]*$")]
    session: int
    position: int
    session_date: NonBlank
    speaker: NonBlank
    text: NonBlank
    caption: str | None = None

    @property
    def key(self) -> str:
        return f"{self.conversation_id}/{self.turn_id}"

    @property
    def line(self) -> str:
        """Keep Study 01's dated rendering and its separate photo attribution."""
        photo = f" [shares a photo: {self.caption}]" if self.caption else ""
        return f"[{self.session_date}] {self.speaker}: {self.text}{photo}"


class Session(Record):
    number: int
    date: str
    participants: tuple[str, ...]
    turn_ids: tuple[str, ...]


def _conversation(path: Path, sample: str) -> dict[str, Any]:
    """Drop QA, observations and prewritten summaries at the source boundary."""
    rows = read_json(path, stage="index")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise DreamLabError("SCHEMA_INVALID", "expected a LoCoMo JSON array", stage="index")
    matches = [row.get("conversation") for row in rows if row.get("sample_id") == sample]
    if len(matches) != 1 or not isinstance(matches[0], dict):
        raise DreamLabError("SCHEMA_INVALID", "select one existing conversation", stage="index")
    return matches[0]


class MemoryIndex(AbstractContextManager["MemoryIndex"]):
    """One conversation. Use with MemoryIndex(...) to release the local search index."""

    def __init__(self, path: Path | None = None, sample: str = "conv-26", *, through: int | None = None) -> None:
        talk = _conversation(path or DEFAULT_DATA, sample)
        if through is None:
            through = sum(k.startswith("session_") and k[8:].isdigit() for k in talk)
        if type(through) is not int or through < 1:
            raise DreamLabError("CHECKPOINT_MISSING", "choose a positive session number", stage="index")

        sessions = []
        self._turns: dict[str, MemoryTurn] = {}
        for number in range(1, through + 1):
            rows = talk.get(f"session_{number}")
            if not isinstance(rows, list) or not rows:
                raise DreamLabError("CHECKPOINT_MISSING", f"missing or empty session {number}", stage="index")
            date = talk.get(f"session_{number}_date_time")
            turns = []
            for position, row in enumerate(rows, 1):
                if not isinstance(row, dict):
                    raise DreamLabError("SCHEMA_INVALID", "expected a dialogue turn", stage="index")
                turn = parse_record(MemoryTurn, {
                    "conversation_id": sample, "turn_id": row.get("dia_id"), "session": number,
                    "position": position, "session_date": date, "speaker": row.get("speaker"),
                    "text": row.get("text"), "caption": row.get("blip_caption"),
                }, stage="index")
                if turn.turn_id in self._turns:
                    raise DreamLabError("DUPLICATE_ID", "duplicate dialogue ID", stage="index", object_id=turn.key)
                if not turn.turn_id.startswith(f"D{number}:"):
                    raise DreamLabError("SCHEMA_INVALID", "dialogue ID belongs to a different session", stage="index")
                self._turns[turn.turn_id] = turn
                turns.append(turn)
            sessions.append(Session(number=number, date=turns[0].session_date,
                                    participants=tuple(dict.fromkeys(t.speaker for t in turns)),
                                    turn_ids=tuple(t.turn_id for t in turns)))

        self.conversation_id = sample
        self.sessions = tuple(sessions)
        self.as_of = self.sessions[-1].date
        self.checkpoint_id = digest(self.forecast_input())
        self._search = ReadOnlyIndex({t.turn_id: f"{t.speaker}: {t.text} {t.caption or ''}" for t in self.turns})

    @property
    def turns(self) -> tuple[MemoryTurn, ...]:
        return tuple(self._turns.values())

    def forecast_input(self) -> dict[str, Any]:
        """The only serialized history handed to subsequent study components."""
        return {
            "schema": "study_02.history/1", "renderer": "locomo-dated/1", "search": POLICY_VERSION,
            "conversation_id": self.conversation_id, "through": len(self.sessions), "as_of": self.as_of,
            "turns": [turn.dump() for turn in self.turns],
        }

    def get_session(self, number: int) -> Session:
        if type(number) is not int or not 1 <= number <= len(self.sessions):
            raise DreamLabError("SESSION_MISSING", "session outside this checkpoint", stage="index")
        return self.sessions[number - 1]

    def get_turn(self, turn_id: str) -> MemoryTurn:
        """Accept either D4:3 or a key scoped to this conversation, such as conv-26/D4:3."""
        local = turn_id.removeprefix(f"{self.conversation_id}/")
        if local not in self._turns:
            raise DreamLabError("UNKNOWN_SUPPORT", "turn outside this checkpoint", stage="index")
        return self._turns[local]

    def resolve(self, turn_ids: Iterable[str]) -> list[MemoryTurn]:
        return [self.get_turn(t) for t in turn_ids]

    def search(self, query: str, limit: int = 5) -> list[MemoryTurn]:
        if limit < 0:
            raise DreamLabError("SCHEMA_INVALID", "search limit must be nonnegative", stage="index")
        return self.resolve(t for t, _ in self._search.search(query)[:limit])

    def get_related_memories(self, turn_id: str, limit: int = 5) -> list[MemoryTurn]:
        """Lexical neighbors from this checkpoint, excluding the starting turn."""
        turn = self.get_turn(turn_id)
        if limit < 0:
            raise DreamLabError("SCHEMA_INVALID", "search limit must be nonnegative", stage="index")
        matches = self.search(f"{turn.text} {turn.caption or ''}", limit + 1)
        return [hit for hit in matches if hit.key != turn.key][:limit]

    def close(self) -> None:
        self._search.close()

    def __exit__(self, *exc: object) -> None:
        self.close()
