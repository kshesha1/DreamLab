"""The published interface contract stays equal to the code that serves it."""
from __future__ import annotations

import json
import re
import runpy
from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_the_checked_in_contract_is_current():
    render = runpy.run_path(str(ROOT / "tools" / "export_openapi.py"))["render"]
    assert (ROOT / "docs" / "studio" / "openapi.json").read_text() == render()


def test_generated_browser_schemas_match_the_contract():
    contract = json.loads((ROOT / "docs" / "studio" / "openapi.json").read_text())["components"]["schemas"]
    browser = json.loads((ROOT / "web" / "src" / "model" / "schemas.gen.json").read_text())
    clean = lambda names: {re.sub(r"[^A-Za-z0-9]+", "_", n) for n in names}  # noqa: E731
    assert clean(browser) <= clean(contract) and len(browser) > 60
    for name, node in browser.items():
        for field in node.get("properties", {}):
            assert field in contract.get(name, {}).get("properties", {}), (name, field)
