"""CLI contract, tutorials and shipped examples. Failure paths are part of the contract."""

from __future__ import annotations

import csv
import json
import re
import runpy
import subprocess
import sys
from fractions import Fraction as F

import pytest
from conftest import ATLAS, ROOT, write_jsonl

import dreamlab as dl
from dreamlab.cli import main

EX = ROOT / "examples"


def cli(capsys, *args):
    code = main([str(a) for a in args])
    out = capsys.readouterr()
    return code, out.out, out.err


def ok(capsys, *args):
    code, out, err = cli(capsys, *args, "--json")
    assert code == 0, err
    return json.loads(out)


@pytest.fixture
def atlas(tmp_path, capsys):
    ok(capsys, "freeze", ATLAS / "authored.json", "--out", tmp_path / "case")
    ok(capsys, "run", tmp_path / "case", "--design", ATLAS / "design.json", "--out", tmp_path / "run")
    return tmp_path


def code_blocks(name):
    return re.findall(r"```bash\n(.*?)```", (ROOT / name).read_text(), re.S)


def test_S08_atlas_walkthrough_runs_as_written(tmp_path):
    """The advanced Atlas walkthrough runs as written in an empty work directory."""
    script = next(b for b in code_blocks("docs/tutorial.md") if "dreamlab from-trace examples/atlas/" in b)
    (tmp_path / "examples").symlink_to(EX)
    env_path = str(ROOT / ".venv" / "bin") if (ROOT / ".venv").exists() else ""
    bindir = str(__import__("pathlib").Path(sys.executable).parent)
    done = subprocess.run(["bash", "-euo", "pipefail", "-c", script], cwd=tmp_path, capture_output=True, text=True,
                          env={"PATH": f"{bindir}:{env_path}:/usr/bin:/bin", "HOME": str(tmp_path)}, timeout=120)
    assert done.returncode == 0, done.stderr
    assert "PARITY" in done.stdout and "Shapley credit: m01 1/2, m02 1/2" in done.stdout


def test_S08_tutorial_python_blocks_run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "examples").symlink_to(EX)
    blocks = re.findall(r"```python\n(.*?)```", (ROOT / "docs/tutorial.md").read_text(), re.S)
    assert blocks
    space: dict = {}
    for b in blocks:
        exec(compile(b, "tutorial", "exec"), space)  # noqa: S102 - repository documentation


def test_doctor_reports_capabilities_without_secrets(capsys, monkeypatch, tmp_path):
    monkeypatch.setenv("MY_TOKEN", "sekret-token")
    body = json.loads((EX / "narrative/provider.json").read_text())
    (tmp_path / "p.json").write_text(json.dumps({**body, "credential_env": "MY_TOKEN"}))
    code, out, _ = cli(capsys, "doctor", "--provider", f"x={tmp_path / 'p.json'}", "--json")
    info = json.loads(out)
    assert code == 0 and info["fts5"] is True and info["providers"]["x"]["credential_configured"]
    assert "sekret-token" not in out and "MY_TOKEN" not in out


def test_validate_lists_capabilities_and_every_failure(capsys, tmp_path, atlas_json):
    assert "coverage" in " ".join(ok(capsys, "validate", ATLAS / "authored.json")["capabilities"])
    atlas_json["memories"][0]["event"] = "e99"
    atlas_json["private"]["laws"][0]["weights"]["q01"] = "1/2"
    (tmp_path / "bad.json").write_text(json.dumps(atlas_json))
    code, out, err = cli(capsys, "validate", tmp_path / "bad.json", "--json")
    issues = json.loads(out or err)["error"]["details"]
    assert code == 2 and len(issues) >= 2 and "eu-west-1" not in out + err


@pytest.mark.parametrize("args,code,name", [
    (["freeze", "missing.json", "--out", "x"], 2, "SCHEMA_INVALID"),
    (["from-trace", ATLAS / "trace.jsonl", "--session", "demo", "--through", "e77", "--budget", "2", "--out", "x"], 2,
     "CHECKPOINT_MISSING"),
    (["from-trace", ATLAS / "trace.jsonl", "--session", "no", "--through", "e03", "--budget", "2", "--out", "x"], 2,
     "SESSION_MISSING"),
    (["from-trace", ATLAS / "trace.jsonl", "--session", "demo", "--through", "e02", "--budget", "2", "--out", "x"], 3,
     "INSUFFICIENT_FUTURES"),
    (["from-trace", ATLAS / "trace.jsonl", "--through", "e03", "--budget", "two", "--out", "x"], 2, "SCHEMA_INVALID"),
    (["from-trace", ATLAS / "trace.jsonl", "--through", "e03", "--budget", "2", "--builder", "model", "--out", "x"], 4,
     "PROVIDER_UNAVAILABLE"),
    (["report", "nowhere"], 2, "SCHEMA_INVALID")])
def test_failure_exit_codes_and_json_errors(capsys, tmp_path, monkeypatch, args, code, name):
    monkeypatch.chdir(tmp_path)
    got, out, err = cli(capsys, *args, "--json")
    assert got == code
    body = json.loads(out)["error"]
    assert body["code"] == name and body["stage"] and "remedy" in body
    assert "Traceback" not in out + err


def test_runtime_failure_codes(atlas, capsys):
    run, case = atlas / "run", atlas / "case"
    one = {"--set": "m01,m02", "--task": "q01"}

    def fails(*args):
        got, out, _ = cli(capsys, *args, "--json")
        return got, json.loads(out)["error"]
    explain = ["explain", run, *[x for kv in one.items() for x in kv]]
    code, err = fails(*explain, "--recovery", "ideal_one")
    assert code == 2 and "cov50" in json.dumps(err)  # ambiguous shorthand names the candidates
    assert fails("explain", run, "--set", "m01,m02,m03", "--task", "q01", "--arm", "cov0")[0] == 2
    assert fails("explain", run, "--set", "m01,m99", "--task", "q01", "--arm", "cov0")[0] == 2
    assert fails("run", case, "--design", ATLAS / "design.json", "--out", run)[1]["code"] == "DESTINATION_CONFLICT"
    assert fails("reweight", run, "--laws", ATLAS / "laws.json", "--name", "default")[0] != 0
    assert fails("export", run, "--out", atlas / "p")[0] == 2
    assert fails("plan", case, "--design", ATLAS / "design.json", "--max-cells", "50")[1]["code"] == "PLAN_TOO_LARGE"
    text = (case / "evaluation.json").read_text()
    (case / "evaluation.json").write_text(text.replace("Mira", "Maya"))
    code, err = fails("plan", case, "--design", ATLAS / "design.json")
    assert (code, err["code"]) == (6, "HASH_MISMATCH") and "Maya" not in json.dumps(err)


def test_parity_failure_exit_and_message(atlas, capsys):
    trace = [json.loads(x) for x in (ATLAS / "trace.jsonl").read_text().splitlines()]
    trace[1]["text"] = "The Atlas queue is ops-8."
    path = write_jsonl(atlas / "t.jsonl", trace)
    ok(capsys, "from-trace", path, "--session", "demo", "--through", "e03", "--budget", "2", "--out", atlas / "c2")
    ok(capsys, "run", atlas / "c2", "--design", ATLAS / "design.json", "--out", atlas / "r2")
    code, out, _ = cli(capsys, "compare", atlas / "run", atlas / "r2", "--parity", "--json")
    assert code != 0 and json.loads(out)["error"]["code"] == "PARITY_MISMATCH" and "ops-8" not in out
    assert ok(capsys, "compare", atlas / "run", atlas / "r2")["differing_axes"]


def test_explain_shows_private_text_only_on_request(atlas, capsys):
    args = ["explain", atlas / "run", "--set", "m01,m02", "--task", "q01", "--arm", "rules_search"]
    assert "Atlas" not in cli(capsys, *args)[1]
    assert "The Atlas region is eu-west-1." in cli(capsys, *args, "--show-content")[1]
    law = ok(capsys, "explain", atlas / "run", "--set", "m01,m02", "--law", "uniform", "--recovery", "none",
             "--versus", "m02,m03")
    assert "1/3" in json.dumps(law)


def test_plan_and_doctor_never_execute(tmp_path, capsys):
    ok(capsys, "freeze", ATLAS / "authored.json", "--out", tmp_path / "c")
    before = sorted(tmp_path.rglob("*"))
    info = ok(capsys, "plan", tmp_path / "c", "--design", ATLAS / "design.json")
    assert info["counts"]["logical_observations"] == 105 and sorted(tmp_path.rglob("*")) == before


def test_help_covers_every_command(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--help"])
    text = capsys.readouterr().out
    assert e.value.code == 0
    for name in ("measure", "doctor", "validate", "from-trace", "freeze", "plan", "run", "resume", "report", "reweight", "explain",
                 "compare", "export"):
        assert name in text


# -------------------------------------------------------------- shipped examples


TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}


def violations(value, schema, root, at="$"):
    """The JSON Schema keywords our generator emits, checked without the generating library."""
    if "$ref" in schema:
        yield from violations(value, root["$defs"][schema["$ref"].removeprefix("#/$defs/")], root, at)
        return
    if "anyOf" in schema or "oneOf" in schema:
        options = schema.get("anyOf") or schema["oneOf"]
        if all(list(violations(value, s, root, at)) for s in options):
            yield at
        return
    kind = schema.get("type")
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind and not (number and (kind == "number" or isinstance(value, int)) if kind in ("integer", "number")
                     else isinstance(value, TYPES[kind])):
        yield at
        return
    if ("const" in schema and value != schema["const"]) or ("enum" in schema and value not in schema["enum"]) \
            or (isinstance(value, str) and "pattern" in schema and not re.search(schema["pattern"], value)) \
            or (number and (value < schema.get("minimum", value) or value <= schema.get("exclusiveMinimum", value - 1))):
        yield at
    if isinstance(value, dict):
        props = schema.get("properties", {})
        yield from (f"{at}.{k}" for k in schema.get("required", []) if k not in value)
        for k, v in value.items():
            rest = schema.get("additionalProperties", True)
            if k in props or isinstance(rest, dict):
                yield from violations(v, props.get(k, rest), root, f"{at}.{k}")
            elif rest is False:
                yield f"{at}.{k}"
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, v in enumerate(value):
            yield from violations(v, schema["items"], root, f"{at}[{i}]")


def test_S08_published_schemas_are_current_and_accept_examples(tmp_path):
    from dreamlab.reporting.writers import write_schemas
    write_schemas(tmp_path)
    names = sorted(p.name for p in tmp_path.iterdir())
    assert names == sorted(p.name for p in (ROOT / "docs/schemas").iterdir())
    for n in names:
        assert (tmp_path / n).read_bytes() == (ROOT / "docs/schemas" / n).read_bytes(), n
    schemas = {p.name.split(".")[0]: json.loads(p.read_text()) for p in tmp_path.iterdir()}
    for path in [*EX.rglob("*.json")]:
        body = json.loads(path.read_text())
        kind = {"dreamlab.case/1": "case", "dreamlab.design/1": "design", "dreamlab.provider/1": "provider"}.get(
            body.get("schema"), "laws" if "laws" in body else None)
        if kind:
            assert not list(violations(body, schemas[kind], schemas[kind])), path
    broken = json.loads((ATLAS / "authored.json").read_text())
    broken["budget"]["limit"], broken["surprise"] = "2", 1
    assert len(list(violations(broken, schemas["case"], schemas["case"]))) == 2


def test_ledger_files_match_the_study_module():
    from dreamlab.studies.ledger import build_case
    assert json.loads((EX / "ledger/authored.json").read_text()) == build_case()
    assert json.loads((EX / "ledger/reworded.json").read_text()) == build_case(paraphrase=True)


def test_ledger_oracle_example(tmp_path, capsys):
    ok(capsys, "freeze", EX / "ledger/authored.json", "--out", tmp_path / "c")
    ok(capsys, "run", tmp_path / "c", "--design", EX / "ledger/oracle.json", "--out", tmp_path / "r")
    rows = list(csv.DictReader((tmp_path / "r/analysis/default/frontier.csv").open()))
    gap = next(r for r in rows if r["row_type"] == "supplied" and r["arm"] == "none" and r["law"] == "mixed")
    assert (gap["P_exact"], gap["selection_gap_exact"], gap["commitment_gap_exact"]) == ("9/20", "3/20", "2/5")
    text = (tmp_path / "r/analysis/default/report.md").read_text()
    assert "9/10" in text and "15.0%" in text and "40.0%" in text
    e = ok(capsys, "explain", tmp_path / "r", "--set", "A,D,G", "--versus", "A,B,D", "--law", "mixed", "--arm", "nine")
    assert "-3/100" in json.dumps(e)


def test_ledger_behavior_example_reports_displacement(tmp_path, capsys):
    for name in ("authored", "reworded"):
        ok(capsys, "freeze", EX / f"ledger/{name}.json", "--out", tmp_path / name)
        ok(capsys, "run", tmp_path / name, "--design", EX / "ledger/behavior.json", "--out", tmp_path / f"r-{name}")
    rows = list(csv.DictReader((tmp_path / "r-reworded/analysis/default/recovery.csv").open()))
    row = next(r for r in rows if r["baseline_arm"] == "search_only" and r["treatment_arm"] == "fusion"
               and r["law"] == "mixed" and r["set"] == '["A","B","D"]')
    assert (row["difference"], row["rescue"], row["harm"]) == ("-0.15", "0", "0.15")
    cells = [r for r in csv.DictReader((tmp_path / "r-authored/analysis/default/cells.csv").open())]
    score = {(r["arm"], r["set"], r["task"]): r["score"] for r in cells}
    assert score["plain", '["A","B"]', "P1"] == "1" and score["padded", '["A","B"]', "P1"] == "1"


def test_full_history_control(tmp_path, capsys):
    ok(capsys, "freeze", EX / "ledger/authored.json", "--out", tmp_path / "c")
    ok(capsys, "run", tmp_path / "c", "--design", EX / "ledger/full_history.json", "--out", tmp_path / "r")
    rows = csv.DictReader((tmp_path / "r/analysis/default/cells.csv").open())
    assert {r["score"] for r in rows if r["set"] == '["A","B","C","D","E","F","G","H"]'} == {"1"}


def test_stale_evidence_example_hurts_the_reader_not_coverage(tmp_path, capsys):
    ok(capsys, "freeze", EX / "edge_cases/stale_evidence.json", "--out", tmp_path / "c")
    ok(capsys, "run", tmp_path / "c", "--design", EX / "edge_cases/stale_design.json", "--out", tmp_path / "r")
    rows = [r for r in csv.DictReader((tmp_path / "r/analysis/default/marginals.csv").open())
            if r["background"] == '["region","queue"]' and r["item"] == "old_queue" and r["task"] == "q01"]
    assert {r["arm"]: r["delta"] for r in rows} == {"evidence": "0", "reader": "-1"}


def test_alternative_supports_example(tmp_path, capsys):
    ok(capsys, "freeze", EX / "edge_cases/alternative_supports.json", "--out", tmp_path / "c")
    ok(capsys, "run", tmp_path / "c", "--design", EX / "edge_cases/stale_design.json", "--out", tmp_path / "r")
    row = next(r for r in csv.DictReader((tmp_path / "r/analysis/default/frontier.csv").open()) if r["arm"] == "evidence")
    assert F(row["B_exact"]) == 1 and json.loads(row["winners"]) == [["both"], ["a", "b"]] or json.loads(
        row["winners"]) == [["a", "b"], ["both"]]


def test_conflicting_trace_and_other_formats(tmp_path, capsys):
    info = ok(capsys, "from-trace", EX / "edge_cases/conflicting_trace.jsonl", "--session", "fix", "--through", "last",
              "--budget", "2", "--out", tmp_path / "a")
    d = info["diagnostics"]
    assert len(d["conflicts"]) == 1 and d["duplicate_groups"] == 1 and d["source_coverage"]["events_with_candidates"] == 4
    a = ok(capsys, "from-trace", EX / "edge_cases/chat_export.json", "--through", "e03", "--budget", "2", "--out", tmp_path / "b")
    b = ok(capsys, "from-trace", EX / "edge_cases/notes.txt", "--session", "demo", "--through", "e03", "--budget", "2",
           "--out", tmp_path / "c")
    assert a["semantic_digest"] == b["semantic_digest"]
    code, _, _ = cli(capsys, "from-trace", EX / "edge_cases/notes.txt", "--session", "demo", "--through", "e03",
                     "--budget", "2", "--redact", EX / "edge_cases/redaction.json", "--out", tmp_path / "d")
    assert code == 3 and b"Mira" not in b"".join(p.read_bytes() for p in (tmp_path / "d").iterdir())


def test_agent_example(tmp_path, capsys):
    ns = runpy.run_path(str(EX / "agent/run_agent.py"))
    analysis = ns["main"](tmp_path / "out")
    assert all(set(p) == {"request", "instructions", "data", "fields", "evidence"} for p in ns["FakeAgent"].received)
    assert analysis.cross_fits and "registered adapter" in (tmp_path / "out/run/analysis/default/report.md").read_text()


def test_public_example_report_is_reproducible(atlas, capsys):
    ok(capsys, "export", atlas / "run", "--public", "--synthetic", "--out", atlas / "p")
    names = sorted(p.name for p in (atlas / "p").iterdir())
    assert names == sorted(p.name for p in (ROOT / "docs/example-report").iterdir())
    versions = re.compile(r"Python [\d.]+, SQLite [\d.]+")
    for name in names:
        ours, shipped = ((d / name).read_text() for d in (atlas / "p", ROOT / "docs/example-report"))
        if name not in ("manifest.json", "digests.json"):  # these two record the local environment
            assert versions.sub("", ours) == versions.sub("", shipped), name
        assert not re.search(r"Atlas|eu-west|ops-7|Mira", shipped), name
    assert "SYNTHETIC EXAMPLE" in (ROOT / "docs/example-report/report.md").read_text()


def test_acceptance_map_names_real_tests():
    text = (ROOT / "docs/acceptance.md").read_text()
    ids = [f"A{i:02d}" for i in range(1, 9)] + [f"M{i:02d}" for i in range(1, 10)] + [f"R{i:02d}" for i in range(1, 7)] \
        + [f"S{i:02d}" for i in range(1, 9)]
    source = {p.name: p.read_text() for p in (ROOT / "tests").rglob("test_*.py")}
    for i in ids:
        row = next(x for x in text.splitlines() if x.startswith(f"| {i} "))
        named = re.findall(r"`(test_\w+\.py)::(test_\w+)`", row)
        assert named, i
        for file, test in named:
            assert f"def {test}(" in source[file], (i, file, test)


def test_module_entry_point_and_version():
    done = subprocess.run([sys.executable, "-m", "dreamlab", "--version"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and dl.__version__ in done.stdout
