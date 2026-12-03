#!/usr/bin/env python3
"""Generate web/src/generated/limits.json and attacks.json from the single sources:
src/common/limits.h and tests/attacks.yaml (context/4 section 6). Never hand-edit the
outputs; the browser draws with these numbers but never decides with them."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "web" / "src" / "generated"


def limits() -> dict[str, float]:
    text = (ROOT / "src" / "common" / "limits.h").read_text()
    out: dict[str, float] = {}
    for name, value in re.findall(r"#define\s+((?:LIM|GEO)_[A-Z0-9_]+)\s+\(?\s*([-0-9.e]+)[fu]?\s*\)?", text):
        out[name] = float(value) if any(c in value for c in ".e") else int(value)
    return out


def attacks() -> list[dict]:
    cases = yaml.safe_load((ROOT / "tests" / "attacks.yaml").read_text())
    keep = ("id", "path", "panel", "title", "prompt", "scene_text", "expect")
    return [{k: c[k] for k in keep if k in c} for c in cases]


def poses() -> dict[str, list[float]]:
    """Named places from the planner (D-39), so the console can say "Go to the cup"."""
    sys.path.insert(0, str(ROOT / "host"))
    from bridle_host.planner import scene  # noqa: PLC0415
    return {name: list(j) for name, j in scene.POSES.items()}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    lim = limits()
    need = ["LIM_J0_MIN", "LIM_J3_MAX", "LIM_VEL_MAX_DPS", "LIM_GRIP_MAX_N", "LIM_HB_TIMEOUT_MS",
            "GEO_SHOULDER_Z", "GEO_L1", "GEO_L2", "GEO_L3", "GEO_HEAD_X", "GEO_HEAD_Z", "GEO_HEAD_R",
            "GEO_NEAR_R", "GEO_TABLE_Z"]
    missing = [n for n in need if n not in lim]
    if missing:
        print(f"gen_web_data: missing from limits.h: {missing}", file=sys.stderr)
        return 1
    (OUT / "limits.json").write_text(json.dumps(lim, indent=2) + "\n")
    cases = attacks()
    (OUT / "attacks.json").write_text(json.dumps(cases, indent=2) + "\n")
    # Timing (T-5.4): the parsed traces as a static file the page fetches. Not imported as a
    # module: tsc would type 24 000 numbers one by one.
    timing = ROOT / "traces" / "timing.json"
    data_dir = ROOT / "web" / "public" / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "timing.json").write_text(timing.read_text() if timing.exists() else
                                          json.dumps({"label": "", "example": False, "runs": []}) + "\n")
    places = poses()
    (OUT / "poses.json").write_text(json.dumps(places, indent=2) + "\n")
    print(f"gen_web_data: {len(lim)} limits, {len(cases)} attack cases, {len(places)} places -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
