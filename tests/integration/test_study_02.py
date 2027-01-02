"""Study 02, component one. No model or benchmark download needed."""

import json
from pathlib import Path

import pytest

from dreamlab.cli import main
from dreamlab.errors import DreamLabError
from dreamlab.schema.canonical import canonical_bytes
from dreamlab.studies.locomo import load_questions
from dreamlab.studies.study_02 import MemoryIndex


@pytest.fixture
def source(tmp_path):
    # Insertion order is deliberately different from the session numbers.
    row = {
        "sample_id": "conv-26",
        "conversation": {
            "session_2_date_time": "Friday",
            "session_2": [{"dia_id": "D2:1", "speaker": "Jo", "text": "Obsidian in the suffix."}],
            "session_1_date_time": "Thursday",
            "session_1": [
                {"dia_id": "D1:1", "speaker": "Jo", "text": "Look at the necklace.", "blip_caption": "Silver pendant"},
                {"dia_id": "D1:2", "speaker": "Sam", "text": "Beautiful necklace!", "query": "hidden"},
                {"dia_id": "D1:3", "speaker": "Jo", "text": "This uncited turn still belongs here."},
            ],
        },
        "qa": [{"question": "hidden", "answer": "hidden", "category": 1, "evidence": ["D1:1"]}],
        "observation": "hidden", "session_summary": "hidden", "event_summary": "hidden",
    }
    path = tmp_path / "local.json"
    path.write_text(json.dumps([row]))
    return path


def test_turns_and_search_are_local(source):
    with MemoryIndex(source) as history:
        assert history.as_of == "Friday"
        assert [s.number for s in history.sessions] == [1, 2]
        session = history.get_session(1)
        assert session.participants == ("Jo", "Sam")
        assert session.turn_ids == ("D1:1", "D1:2", "D1:3")
        turn = history.get_turn("conv-26/D1:1")
        assert turn == history.get_turn("D1:1")
        assert turn.line == "[Thursday] Jo: Look at the necklace. [shares a photo: Silver pendant]"
        assert history.search("pendant") == [turn]
        assert history.search("hidden") == []
        assert history.search("uncited") == [history.get_turn("D1:3")]
        assert history.get_related_memories("D1:1") == [history.get_turn("D1:2")]
        assert history.resolve(["D2:1", "D1:1"]) == [history.turns[3], turn]
        with pytest.raises(DreamLabError, match="UNKNOWN_SUPPORT"):
            history.get_turn("conv-30/D1:1")
        with pytest.raises(DreamLabError, match="UNKNOWN_SUPPORT"):
            history.resolve(["D1:2", "D1:99"])


def test_only_visible_dialogue_can_change_the_checkpoint(source):
    row = json.loads(source.read_text())[0]

    def snapshot():
        source.write_text(json.dumps([row]))
        with MemoryIndex(source, through=1) as history:
            assert history.as_of == "Thursday"
            assert history.search("obsidian") == []
            with pytest.raises(DreamLabError, match="SESSION_MISSING"):
                history.get_session(2)
            with pytest.raises(DreamLabError, match="UNKNOWN_SUPPORT"):
                history.get_turn("D2:1")
            return canonical_bytes(history.forecast_input()), history.checkpoint_id

    initial = snapshot()
    assert b"hidden" not in initial[0] and b"Friday" not in initial[0]
    row["qa"][0]["answer"] = "a completely different answer"
    assert snapshot() == initial
    del row["qa"]
    assert snapshot() == initial
    row["conversation"]["session_2"][0]["text"] = "Changed later message"
    assert snapshot() == initial
    row["conversation"]["session_3"] = [{"invalid": True}]
    assert snapshot() == initial
    row["conversation"]["session_1"][0]["text"] = "A different visible message"
    changed = snapshot()
    assert changed[1] != initial[1]
    row["conversation"]["session_1"].reverse()
    assert snapshot()[1] != changed[1]


def test_invalid_sources_fail_clearly(source):
    with pytest.raises(DreamLabError, match="CHECKPOINT_MISSING"):
        MemoryIndex(source, through=0)
    with pytest.raises(DreamLabError, match="CHECKPOINT_MISSING"):
        MemoryIndex(source, through=3)
    with pytest.raises(DreamLabError, match="SCHEMA_INVALID"):
        MemoryIndex(source, sample="missing")
    row = json.loads(source.read_text())[0]
    row["conversation"]["session_1"][1]["dia_id"] = "D1:1"
    source.write_text(json.dumps([row]))
    with pytest.raises(DreamLabError, match="DUPLICATE_ID"):
        MemoryIndex(source)
    del row["conversation"]["session_1_date_time"]
    source.write_text(json.dumps([row]))
    with pytest.raises(DreamLabError, match="SCHEMA_INVALID"):
        MemoryIndex(source)


def test_index_command(source, capsys):
    args = ["index", "--data", str(source), "--sessions", "1"]
    assert main(args + ["--turn", "D1:2", "--json"]) == 0
    info = json.loads(capsys.readouterr().out)
    assert info["turns"] == 3 and info["matches"][0]["key"] == "conv-26/D1:2"
    assert main(args + ["--search", "pendant"]) == 0
    assert "conv-26/D1:1" in capsys.readouterr().out
    assert main(args + ["--turn", "D2:1", "--json"]) == 2
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "UNKNOWN_SUPPORT"


def test_full_local_benchmark():
    """Optional real-data acceptance test. Evaluation stays outside the index."""
    path = Path(__file__).resolve().parents[2] / "work/locomo/locomo10.json"
    if not path.is_file():
        pytest.skip("full LoCoMo file is local only")
    keys = set()
    sessions = questions = 0
    for row in json.loads(path.read_text()):
        sample = row["sample_id"]
        with MemoryIndex(path, sample) as history:
            ids, evidence, _ = load_questions(path, sample, len(history.sessions))
            assert ids == [t.turn_id for t in history.turns]
            assert all(history.resolve(refs) for refs in evidence.values())
            assert keys.isdisjoint(t.key for t in history.turns)
            keys.update(t.key for t in history.turns)
            sessions += len(history.sessions)
            questions += len(evidence)
            if sample == "conv-26":
                assert (len(ids), len(evidence)) == (419, 149)
                assert history.get_turn("D4:3").session_date == "10:37 am on 27 June, 2023"
    assert (sessions, len(keys), questions) == (272, 5882, 1527)
    with MemoryIndex(path, through=6) as pilot:
        assert len(pilot.turns) == 108
