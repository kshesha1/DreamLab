"""Real engine runs for the browser tests, made once into a temporary folder. Usage: studies.py OUT"""

import json
import sys
from pathlib import Path

import dreamlab as dl
from dreamlab.readers.base import AdapterSpec, ReaderResult, default_registry

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
STUDIES = {"atlas": ("atlas", "authored.json", "design.json"), "ledger": ("ledger", "authored.json", "oracle.json"),
           "reworded": ("ledger", "reworded.json", "behavior.json")}


class Half:
    """Fails whenever the owner fact is present, so the run has honest gaps."""

    def answer(self, view, *, seed):
        if any("owner" in str(e) for e in view.evidence):
            raise RuntimeError("PRIVATE-CANARY inside an adapter error")
        return ReaderResult(json.dumps({f: None for f in view.fields}))


def measure(out, name, case, design, registry=None):
    frozen = dl.freeze(case, out=out / "cases" / name)
    plan = dl.plan(frozen, design, adapters=registry)
    return dl.run(plan, out=out / "runs" / name, adapters=registry)


def main(out: Path) -> None:
    for name, (folder, case, design) in STUDIES.items():
        dl.report(dl.analyze(measure(out, name, EXAMPLES / folder / case, dl.load_design(EXAMPLES / folder / design))))
    # The same history again, to check that a copy is not counted as new evidence, and one that truly differs.
    body = json.loads((EXAMPLES / "atlas/authored.json").read_text())
    twin = out / "atlas_two.json"
    twin.write_text(json.dumps({**body, "case_id": "atlas_two", "group_id": "second"}))
    other = out / "cedar.json"
    cedar = json.loads(json.dumps(body).replace("Atlas", "Cedar"))
    other.write_text(json.dumps({**cedar, "case_id": "cedar", "group_id": "third"}))
    design = json.loads((EXAMPLES / "atlas/design.json").read_text())
    dl.report(dl.analyze(measure(out, "atlas_two", twin, dl.load_design(EXAMPLES / "atlas/design.json"))))
    dl.report(dl.analyze(measure(out, "cedar", other, dl.load_design(EXAMPLES / "atlas/design.json"))))
    gaps = out / "gaps.json"
    gaps.write_text(json.dumps({**body, "case_id": "atlas_gaps"}))
    half = out / "half.json"
    half.write_text(json.dumps({**design, "arms": [{"id": "h", "reader": "half", "recovery": {"kind": "none"}}]}))
    registry = default_registry().add_reader(AdapterSpec("half", "1", True), Half)
    dl.report(dl.analyze(measure(out, "gaps", gaps, dl.load_design(half), registry), partial=True, name="partial"))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
