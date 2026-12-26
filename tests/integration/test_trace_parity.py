"""A02, A03, A04, A05, A08: the automatic path from a raw trace."""

from __future__ import annotations

import json

import pytest
from conftest import ATLAS, design, scores, trace_case, write_jsonl
from hypothesis import given
from hypothesis import strategies as st

from dreamlab import api
from dreamlab.construct.grammar import parse_assignment
from dreamlab.construct.verify import split_statement
from dreamlab.errors import DreamLabError
from dreamlab.schema.records import Budget

NONE = design([{"id": "cov0"}])


def rows():
    return [json.loads(x) for x in (ATLAS / "trace.jsonl").read_text().splitlines()]


def fail(fn, *a, **k):
    with pytest.raises(DreamLabError) as e:
        fn(*a, **k)
    return e.value


def test_A02_both_paths_give_the_same_21_cells(tmp_path):
    authored = api.freeze(ATLAS / "authored.json", out=tmp_path / "a")
    draft, built = trace_case(out=tmp_path / "b")
    assert authored.semantic_digest == built.semantic_digest
    assert authored.manifest["provenance_digest"] != built.manifest["provenance_digest"]
    a = scores(api.run(api.plan(authored, NONE), out=tmp_path / "ra"))
    b = scores(api.run(api.plan(built, NONE), out=tmp_path / "rb"))
    assert len(a) == 21 and a == b
    assert sum(n for n, _, _ in a.values()) == 3
    assert {s.origin for s in built.metadata.tasks.values()} == {"generated_rule"}
    assert {s.verification for s in built.metadata.tasks.values()} == {"rule_verified"}
    assert draft.diagnostics["tasks"]["accepted"] == 3


def test_A02_frozen_case_runs_after_trace_is_deleted(tmp_path):
    source = tmp_path / "t.jsonl"
    source.write_text((ATLAS / "trace.jsonl").read_text())
    trace_case(source, out=tmp_path / "b")
    source.unlink()
    exported = api.freeze(tmp_path / "b" / "case.json", out=tmp_path / "c")
    assert api.run(api.plan(exported, NONE), out=tmp_path / "r").complete
    assert {s.verification for s in exported.metadata.tasks.values()} == {"rule_verified"}


@pytest.mark.parametrize("suffix", [
    [], [{"session": "demo", "id": "e04", "seq": 4, "role": "user", "text": "SUFFIX_CANARY The Atlas owner is Zed."}],
    [{"session": "demo", "id": "e01", "seq": 0, "role": "alien", "text": 7}], ["not json"]])
def test_A04_suffix_never_changes_anything(tmp_path, suffix):
    base_draft, base = trace_case()
    path = tmp_path / "t.jsonl"
    path.write_text("".join((x if isinstance(x, str) else json.dumps(x)) + "\n" for x in [*rows()[:3], *suffix]))
    draft, case = trace_case(path, out=tmp_path / "case")
    assert case.manifest == base.manifest and draft.data == base_draft.data
    for file in (tmp_path / "case").iterdir():
        assert "SUFFIX_CANARY" not in file.read_text()


def test_A04_invalid_utf8_after_checkpoint_is_never_decoded(tmp_path):
    path = tmp_path / "t.jsonl"
    path.write_bytes("".join(json.dumps(r) + "\n" for r in rows()[:3]).encode() + b"\xff\xfe\n")
    assert trace_case(path)[1].semantic_digest == trace_case()[1].semantic_digest


def test_18_1_value_change_generalizes(tmp_path):
    changed = rows()
    changed[1]["text"] = "The Atlas queue is ops-8."
    _, old = trace_case()
    _, new = trace_case(write_jsonl(tmp_path / "t.jsonl", changed))
    assert new.keys["q01"].answer["queue"] == new.keys["q03"].answer["queue"] == "ops-8"
    assert new.keys["q02"] == old.keys["q02"]
    assert new.semantic_digest != old.semantic_digest
    a = scores(api.run(api.plan(old, NONE), out=tmp_path / "ra"))
    assert a == scores(api.run(api.plan(new, NONE), out=tmp_path / "rb"))


def test_unrelated_entities_and_two_subjects(tmp_path):
    text = ["The Orion_9 port is 0080.", "noise\n  The Vega host is a.b/c@d.  \nThe Orion_9 zone is z.", "The Vega ttl is 5."]
    path = write_jsonl(tmp_path / "t.jsonl", [{"session": "s", "role": "user", "text": t} for t in text])
    draft, case = trace_case(path, session="s")
    assert [t.request for t in case.tasks] == ["For Orion_9, return port and zone.", "For Vega, return host and ttl."]
    assert case.keys["q01"].answer == {"port": "0080", "zone": "z"}  # digits stay strings
    assert case.memories[1].text == "The Vega host is a.b/c@d."
    assert draft.diagnostics["spans"]["skipped_by_reason"] == {"unmatched_grammar": 1}


def test_A05_conflicts_quarantine_and_repeats_collapse(tmp_path):
    extra = [{"session": "demo", "id": "e04", "seq": 4, "role": "user", "text": "The Atlas owner is Noor."},
             {"session": "demo", "id": "e05", "seq": 5, "role": "tool", "text": "The Atlas region is eu-west-1."},
             {"session": "demo", "id": "e06", "seq": 6, "role": "tool", "text": "The Atlas tier is gold."}]
    path = write_jsonl(tmp_path / "t.jsonl", [*rows()[:3], *extra])
    draft, case = trace_case(path, through="last")
    assert {f for t in case.tasks for f in t.fields} == {"region", "queue", "tier"}
    assert len(draft.diagnostics["conflicts"][0]["spans"]) == 2
    assert [c.event for c in case.metadata.sources["m01"]] == ["e01", "e05"]
    _, kept = trace_case(path, through="last", duplicates="keep")
    assert len(kept.ids) == 4 and len(kept.keys["q01"].supports) == 2


def test_A03_bad_inputs(tmp_path):
    good = rows()[:3]
    t = tmp_path / "t.jsonl"
    assert fail(trace_case, session="other").code == "SESSION_MISSING"
    assert fail(trace_case, through="e99").code == "CHECKPOINT_MISSING"
    assert fail(trace_case, write_jsonl(t, [*good, {**good[0], "session": "two"}]), session=None).code == "SESSION_MISSING"
    assert fail(trace_case, write_jsonl(t, [good[0], {**good[1], "id": "e01"}, good[2]])).code == "DUPLICATE_ID"
    assert fail(trace_case, write_jsonl(t, [good[0], {**good[1], "seq": 1}, good[2]])).code == "SCHEMA_INVALID"
    assert fail(trace_case, write_jsonl(t, [{**good[0], "role": "human"}])).code == "UNSUPPORTED_RECORD"
    assert fail(trace_case, write_jsonl(t, [{**good[0], "text": [{"image": 1}]}])).code == "UNSUPPORTED_RECORD"
    assert fail(trace_case, tmp_path / "x.png").code == "UNSUPPORTED_RECORD"
    t.write_text("")
    assert fail(trace_case, t).code == "SESSION_MISSING"
    free = write_jsonl(t, [{"session": "demo", "id": "e03", "seq": 1, "role": "user", "text": "We chose Dublin."}])
    assert fail(trace_case, free).code == "INSUFFICIENT_FUTURES"


def test_single_task_needs_explicit_flag(tmp_path):
    path = write_jsonl(tmp_path / "t.jsonl", rows()[:2])
    assert fail(trace_case, path, through="e02").code == "INSUFFICIENT_FUTURES"
    _, case = trace_case(path, through="e02", single_task=True)
    assert case.metadata.single_task and case.laws[0].weights == {"q01": "1"}


def test_caps_never_silently_truncate(tmp_path):
    many = [{"session": "demo", "role": "user", "text": f"The S f{i} is v{i}."} for i in range(33)]
    path = write_jsonl(tmp_path / "t.jsonl", many)
    e = fail(trace_case, path, through="last")
    assert e.code == "CONSTRUCTION_LIMIT" and e.details["count"] == 33
    assert fail(trace_case, path, through="last", max_candidates=40).details["count"] == 528


def test_assistant_and_system_statements_are_not_trusted(tmp_path):
    body = [{**r, "role": role} for r, role in zip(rows()[:3], ("assistant", "system", "user"), strict=True)]
    path = write_jsonl(tmp_path / "t.jsonl", body)
    draft = api.from_trace(path, session="demo", through="e03", budget=Budget(limit=1))
    assert len(draft.data["case"]["memories"]) == 1
    adopted = api.from_trace(path, session="demo", through="e03", budget=Budget(limit=1), trust_assistant=True)
    assert len(adopted.data["case"]["memories"]) == 2


def test_output_leak_is_rejected(tmp_path):
    body = [{"session": "demo", "role": "user", "text": t} for t in
            ("The Atlas region is queue.", "The Atlas queue is ops-7.", "The Atlas owner is Mira.", "The Atlas tier is x.")]
    draft, case = trace_case(write_jsonl(tmp_path / "t.jsonl", body), through="last")
    assert draft.diagnostics["tasks"]["rejected_by_code"] == {"OUTPUT_LEAK": 1}
    assert [t.id for t in case.tasks] == ["q02", "q03", "q04", "q05", "q06"]
    assert set(case.laws[0].weights.values()) == {"1/5"}


def test_A08_equivalent_formats(tmp_path):
    texts = [(r["role"], r["text"]) for r in rows()[:3]]
    (tmp_path / "c.json").write_text(json.dumps({"session": "demo", "messages": [
        {"role": a, "content": {"text": t, "raw": "x"} if a == "tool" else t} for a, t in texts]
        + [{"role": "?", "content": None}]}))
    (tmp_path / "c.txt").write_text("\n\n".join(f"{a}: {t}" for a, t in texts))
    digests = {trace_case(tmp_path / n)[1].semantic_digest for n in ("c.json", "c.txt")}
    assert digests == {trace_case()[1].semantic_digest}
    assert fail(trace_case, tmp_path / "c.txt", session=None).code == "SESSION_MISSING"


def test_redaction_hides_value_and_invalidates_key(tmp_path):
    rules = tmp_path / "r.json"
    rules.write_text(json.dumps({"schema": "dreamlab.redaction/1", "rules": [
        {"id": "queue", "pattern": "ops-[0-9]+", "replacement": "XXXX"}]}))
    from dreamlab.ingest.trace import load_redaction
    draft = api.from_trace(ATLAS / "trace.jsonl", session="demo", through="e03", budget=Budget(limit=2),
                           redaction=load_redaction(rules))
    text = json.dumps(draft.data) + json.dumps(draft.diagnostics)
    assert "ops-7" not in text
    assert draft.diagnostics["tasks"]["rejected_by_code"] == {"REDACTED": 2}
    assert draft.data["case"]["metadata"]["redactions"] == [{"event": "e02", "rule": "queue", "start": 19, "end": 23}]


@given(st.from_regex(r"The [A-Za-z0-9_-]{0,4} [a-zA-Z0-9_]{0,4} (is|was) [A-Za-z0-9_.@/ -]{0,6}\.?", fullmatch=True))
def test_verifier_parser_agrees_with_grammar(line):
    a = parse_assignment(line)
    assert (tuple(a) if a else None) == split_statement(line)


def edit(draft, change, review=None):
    from dreamlab.construct.draft import Draft
    data = json.loads(json.dumps(draft.data))
    change(data["case"])
    data["review"]["tasks"] = review or {}
    return Draft(data)


def test_editing_a_draft_requires_review_and_keeps_provenance():
    draft, _ = trace_case()

    def change(case):
        case["tasks"][0]["request"] = "Where does Atlas run, and on which queue?"
    assert fail(api.freeze, edit(draft, change)).code == "NEEDS_REVIEW"
    case = api.freeze(edit(draft, change, {"q01": {"decision": "accept"}}))
    status = case.metadata.tasks["q01"]
    assert (status.origin, status.verification, status.edited) == ("generated_rule", "reviewed", True)
    assert case.metadata.reviews[0]["edited_paths"] == ["$.tasks[0].request"]
    unknown = api.freeze(edit(draft, change, {"q01": {"decision": "accept", "support": "unknown"}}))
    assert unknown.keys["q01"].supports is None and unknown.manifest["capabilities"] == ["behavioral_replay"]


def test_rejecting_a_task_recomputes_uniform_law():
    draft, _ = trace_case()
    case = api.freeze(edit(draft, lambda c: None, {"q02": {"decision": "reject"}}))
    assert case.laws[0].weights == {"q01": "1/2", "q03": "1/2"}


def test_metadata_cannot_be_upgraded_by_editing_the_draft():
    draft, _ = trace_case()
    assert fail(api.freeze, edit(draft, lambda c: c["metadata"].update(single_task=True))).code == "HASH_MISMATCH"


def test_edited_export_loses_mechanical_verification(tmp_path):
    _, _ = trace_case(out=tmp_path / "b")
    body = json.loads((tmp_path / "b" / "case.json").read_text())
    body["tasks"][0]["request"] = "Edited?"
    (tmp_path / "x.json").write_text(json.dumps(body))
    case = api.freeze(tmp_path / "x.json")
    assert case.metadata.tasks["q01"].verification == "author_supplied" and case.metadata.tasks["q01"].edited
    assert case.metadata.tasks["q02"].verification == "rule_verified"
