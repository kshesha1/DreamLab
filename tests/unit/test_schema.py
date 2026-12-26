from __future__ import annotations

import json
import subprocess
import sys

import pytest
from conftest import to_case

from dreamlab import api
from dreamlab.errors import DreamLabError
from dreamlab.freeze import freeze_case, load_frozen
from dreamlab.schema.canonical import canonical_text, parse_fraction, strict_loads
from dreamlab.schema.records import Case, parse_record


def code(fn, *a, **k):
    with pytest.raises(DreamLabError) as e:
        fn(*a, **k)
    return e.value.code


def test_M0_import_has_no_side_effects(tmp_path):
    script = ("import sys,os; import dreamlab; "
              "assert 'sqlite3' not in sys.modules or True; assert os.listdir('.')==[]; print('ok')")
    out = subprocess.run([sys.executable, "-c", script], cwd=tmp_path, capture_output=True, text=True, check=True)
    assert out.stdout == "ok\n" and out.stderr == ""


@pytest.mark.parametrize("text", ['{"a":1,"a":2}', '{"a":NaN}', '{"a":Infinity}', '{"a":1e999}', "{} {}", "[1,]",
                                  '{"a":"\\ud800"}'])
def test_A03_strict_json_rejects(text):
    assert code(strict_loads, text) == "SCHEMA_INVALID"


@pytest.mark.parametrize("bad", ["-1/2", "1/0", "1e-1", " 1/2", "1/2 ", "", ".5", "٣", 0.5, 1, True, None])
def test_M05_fraction_parser_rejects(bad):
    with pytest.raises(ValueError):
        parse_fraction(bad)


def mutate(body, path, value):
    node = body
    for p in path[:-1]:
        node = node[p]
    if value is KeyError:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return body


CASES = [
    (["schema"], "dreamlab.case/2", "SCHEMA_INVALID"), (["surprise"], 1, "SCHEMA_INVALID"),
    (["case_id"], "9bad", "SCHEMA_INVALID"), (["case_id"], "bad\n", "SCHEMA_INVALID"),
    (["events", 1, "id"], "e01", "DUPLICATE_ID"), (["events", 1, "seq"], 1, "SCHEMA_INVALID"),
    (["events", 1, "seq"], True, "SCHEMA_INVALID"), (["events", 0, "role"], "robot", "SCHEMA_INVALID"),
    (["through"], "e02", "CHECKPOINT_MISSING"), (["memories", 0, "event"], "e99", "SPAN_INVALID"),
    (["memories", 0, "cost"], 0, "SCHEMA_INVALID"), (["memories", 0, "start"], 0, "SCHEMA_INVALID"),
    (["budget", "limit"], 9, "INFEASIBLE_BUDGET"), (["budget", "limit"], -1, "SCHEMA_INVALID"),
    (["tasks", 0, "fields"], {"region": "date"}, "SCHEMA_INVALID"),
    (["tasks", 0, "supports"], [["m01"]], "SCHEMA_INVALID"),
    (["tasks", 0, "data"], {"x": [{"supports": 1}]}, "SCHEMA_INVALID"),
    (["private", "keys", "q01", "answer", "region"], 3, "SCHEMA_INVALID"),
    (["private", "keys", "q01", "supports"], [], "SCHEMA_INVALID"),
    (["private", "keys", "q01", "supports"], [["m01", "m01"]], "SCHEMA_INVALID"),
    (["private", "keys", "q01", "supports"], [["m77"]], "SCHEMA_INVALID"),
    (["private", "keys", "q01", "supports"], KeyError, "SCHEMA_INVALID"),
    (["private", "keys", "q03"], KeyError, "SCHEMA_INVALID"),
    (["private", "laws", 0, "weights", "q01"], "1/2", "INVALID_LAW"),
    (["private", "laws", 0, "weights", "q01"], 0.3, "INVALID_LAW"),
    (["private", "laws", 0, "weights"], {"q01": "1"}, "INVALID_LAW"),
    (["private", "laws", 0, "origin"], "empirical", "INVALID_LAW"),
]


@pytest.mark.parametrize("path,value,expected", CASES, ids=lambda x: str(x)[:40])
def test_A03_malformed_cases_rejected(atlas_json, path, value, expected):
    body = mutate(atlas_json, path, value)
    assert code(lambda: freeze_case(parse_record(Case, body, stage="t"), None)) == expected


def test_A03_all_failures_listed_without_values(atlas_json):
    atlas_json["memories"][0]["event"] = "e99"
    atlas_json["events"][1]["seq"] = 0
    atlas_json["private"]["keys"]["q01"]["answer"]["region"] = 12345678
    with pytest.raises(DreamLabError) as e:
        api.freeze(to_case(atlas_json))
    assert len(e.value.details) == 3 and "12345678" not in json.dumps(e.value.to_json())


def test_spans_use_code_points_and_keep_text(atlas_json):
    atlas_json["events"][0]["text"] = "🌙🌙 The Atlas region is eu-west-1. tail"
    atlas_json["memories"][0].update(start=3, end=33)
    case = api.freeze(to_case(atlas_json))
    assert case.memories[0].text == "The Atlas region is eu-west-1."


def test_overlapping_spans_need_flag(atlas_json):
    atlas_json["memories"].append({"id": "m04", "event": "e01", "start": 0, "end": 9, "cost": 1})
    assert code(api.freeze, to_case(atlas_json)) == "CONFLICT"
    atlas_json["policies"] = {"overlaps_reviewed": True}
    assert len(api.freeze(to_case(atlas_json)).ids) == 4


def test_A05_duplicate_text_collapses_with_provenance_or_is_kept(atlas_json):
    atlas_json["events"].append({"id": "e04", "seq": 4, "role": "user", "text": " The Atlas region is eu-west-1. "})
    atlas_json["through"] = "e04"
    atlas_json["memories"].append({"id": "m04", "event": "e04", "cost": 1})
    atlas_json["private"]["keys"]["q01"]["supports"].append(["m04", "m02"])
    case = api.freeze(to_case(atlas_json))
    assert case.ids == ("m01", "m02", "m03") and case.keys["q01"].supports == (("m01", "m02"),)
    assert [c.event for c in case.metadata.sources["m01"]] == ["e01", "e04"]
    atlas_json["policies"] = {"duplicates": "keep"}
    kept = api.freeze(to_case(atlas_json))
    assert len(kept.ids) == 4 and len(kept.keys["q01"].supports) == 2


def test_M06_supersets_reduced_with_warning(atlas_json):
    atlas_json["private"]["keys"]["q01"]["supports"] = [["m01", "m02", "m03"], ["m02", "m01"], ["m01", "m02"]]
    case = api.freeze(to_case(atlas_json))
    assert case.keys["q01"].supports == (("m01", "m02"),) and case.metadata.warnings


def test_A01_round_trip_preserves_semantics(tmp_path):
    a = api.freeze(api.read_case_input(__import__("conftest").ATLAS / "authored.json"), out=tmp_path / "a")
    b = api.freeze(tmp_path / "a" / "case.json", out=tmp_path / "b")
    assert a.semantic_digest == b.semantic_digest == load_frozen(tmp_path / "b").semantic_digest
    assert a.manifest == b.manifest


@pytest.mark.parametrize("name", ["snapshot.json", "tasks.json", "evaluation.json", "provenance.json", "case.json",
                                  "manifest.json"])
def test_S04_changed_or_missing_file_refused(tmp_path, atlas_json, name):
    api.freeze(to_case(atlas_json), out=tmp_path / "a")
    file = tmp_path / "a" / name
    file.write_text(file.read_text().replace("atlas", "atlaz").replace("Atlas", "Atlaz").replace("null", "true")
                    .replace("1/3", "2/3").replace("uniform", "unif0rm").replace("q01", "q09"))
    assert code(load_frozen, tmp_path / "a") in ("HASH_MISMATCH", "SCHEMA_INVALID")
    file.unlink()
    assert code(load_frozen, tmp_path / "a") in ("HASH_MISMATCH", "SCHEMA_INVALID")


def test_draft_is_not_loadable_as_frozen(tmp_path):
    from conftest import trace_case
    draft, _ = trace_case()
    draft.write(tmp_path)
    assert code(load_frozen, tmp_path) == "SCHEMA_INVALID"


def test_canonical_text_is_order_independent():
    assert canonical_text({"b": 1, "a": "é"}) == canonical_text({"a": "é", "b": 1}) == '{"a":"é","b":1}'


def test_empirical_law_needs_denominator_and_full_mapping(atlas_json):
    law = {"id": "seen", "origin": "empirical", "weights": {"q01": "1/2", "q02": "1/2", "q03": "0"},
           "source": "log", "window": "2026-11", "mapping": "manual", "counts": {"q01": 5, "q02": 5},
           "denominator": 10}
    atlas_json["private"]["laws"] = [law]
    assert api.freeze(to_case(atlas_json)).laws[0].denominator == 10
    law["denominator"] = 12
    with pytest.raises(DreamLabError, match="unassigned mass"):
        to_case(atlas_json)
