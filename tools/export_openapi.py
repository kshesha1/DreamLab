"""Write docs/studio/openapi.json, the checked contract the browser types are generated from."""
from __future__ import annotations

import json
from pathlib import Path

from dreamlab.studio.app import openapi

TARGET = Path(__file__).resolve().parents[1] / "docs" / "studio" / "openapi.json"


def render() -> str:
    return json.dumps(openapi(), indent=1, sort_keys=True, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    TARGET.write_text(render(), encoding="utf-8")
    print(TARGET.name)
