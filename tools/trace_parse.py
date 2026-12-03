#!/usr/bin/env python3
"""Turn the Timing traces into traces/timing.json (T-5.3, D-58).

Reads traces/raw/<id>.kev (from scripts/trace.sh) through the SDP's traceprinter and the
user events armgate writes (src/armgate/trace.c): 100 tick start (d0 = tick), 101 tick end
(d0 = tick, d1 = work in us). Every run is kept; none is dropped or re-picked.

Lateness of a tick uses the gate's own definition (src/armgate/tick.c, R-DL-01): a tick is
due 10 ms after the previous tick started, so lateness = gap to the previous tick - 10 ms
(never below 0). A stall then counts once, on the tick after it, and the timer expiries lost
during it count as ticks that never ran: expected ticks = trace seconds x 100. A tick is
missed if it started more than the deadline (2 ms) late, or never ran at all.

Measured in QEMU on a laptop: these numbers compare runs with each other. They are not a
hardware guarantee. Also refreshes F02 in traces/faults.json from the hogs runs.
"""
from __future__ import annotations

import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "traces" / "raw"
OUT = ROOT / "traces" / "timing.json"
FAULTS = ROOT / "traces" / "faults.json"

PERIOD_MS = 10.0
DEADLINE_MS = 2.0
LABEL = "Measured in QEMU on a laptop, so this compares runs with each other. It is not a hardware guarantee."
TITLES = {
    "idle": "Nothing else running",
    "hogs": "Two busy processes",
    "aikill": "AI process killed",
    "p10": "Gate at priority 10",
}
ORDER = ["idle", "hogs", "aikill", "p10"]

_EV = re.compile(r"^t:0x([0-9a-f]+) CPU:(\d+) USREVENT\s+:EVENT:(\d+)\s.*d0:0x([0-9a-f]+) d1:0x([0-9a-f]+)\s*$")
_CPS = re.compile(r"TRACE_CYCLES_PER_SEC::\s*(\d+)")


def parse_text(text: str) -> tuple[int, list[tuple[int, int, int, int]]]:
    """Return (cycles per second, [(cycles, event, d0, d1), ...]) from traceprinter output."""
    m = _CPS.search(text)
    if not m:
        raise ValueError("no TRACE_CYCLES_PER_SEC in traceprinter output")
    events = []
    for line in text.splitlines():
        e = _EV.match(line)
        if e:
            events.append((int(e.group(1), 16), int(e.group(3)), int(e.group(4), 16), int(e.group(5), 16)))
    events.sort(key=lambda x: x[0])
    return int(m.group(1)), events


def analyse(cps: int, events: list[tuple[int, int, int, int]], secs: float) -> dict:
    """Lateness per tick against the fitted 10 ms schedule, and the summary numbers."""
    starts: dict[int, float] = {}
    work: list[int] = []
    for cyc, ev, d0, d1 in events:
        if ev == 100 and d0 not in starts:
            starts[d0] = cyc / cps * 1000.0          # ms
        elif ev == 101:
            work.append(d1)
    expected = int(round(secs * 1000.0 / PERIOD_MS))
    ticks = sorted(starts)
    if len(ticks) < 2:
        return {"expected": expected, "observed": len(ticks), "period_est_ms": None, "late_ms": [], "tick_off": [],
                "worst_ms": None, "p99_ms": None, "late": 0, "missing": expected - len(ticks),
                "missed": expected, "work_max_us": max(work) if work else None}
    late = [0.0] + [max(0.0, (starts[b] - starts[a]) - PERIOD_MS) for a, b in zip(ticks, ticks[1:])]
    gaps = [(starts[b] - starts[a]) / (b - a) for a, b in zip(ticks, ticks[1:]) if b > a]
    period = statistics.median(gaps)          # reported only, as a check that the clock reads 10 ms
    observed = len(ticks)
    missing = max(0, expected - observed)
    n_late = sum(1 for x in late if x > DEADLINE_MS)
    # 99% within: over every expected tick; a tick that never ran counts as infinitely late
    allv = sorted(late) + [float("inf")] * missing
    idx = max(0, int(len(allv) * 0.99 + 0.5) - 1)
    p99 = allv[idx] if allv else None
    return {
        "expected": expected,
        "observed": observed,
        "period_est_ms": round(period, 4),
        "late_ms": [round(x, 3) for x in late],
        "tick_off": [k - ticks[0] for k in ticks],       # where each tick sits, so gaps show
        "worst_ms": round(max(late), 3),
        "p99_ms": None if p99 is None or p99 == float("inf") else round(p99, 3),
        "late": n_late,
        "missing": missing,
        "missed": n_late + missing,
        "work_max_us": max(work) if work else None,
    }


def traceprinter(kev: Path) -> str:
    cmd = f'. "$HOME/qnx800/qnxsdp-env.sh" >/dev/null && traceprinter -f "{kev}"'
    return subprocess.run(["bash", "-c", cmd], check=True, capture_output=True, text=True).stdout


def f02(runs: list[dict]) -> dict | None:
    hogs = [r for r in runs if r["scenario"] == "hogs"]
    if not hogs:
        return None
    missed = [r["missed"] for r in hogs]
    ok = all(m == 0 for m in missed)
    return {
        "outcome": "as_expected" if ok else "not_as_expected",
        "missed_ticks": missed,
        "worst_ms": max(r["worst_ms"] or 0 for r in hogs),
        "summary": (f"No tick missed in {len(hogs)} runs" if ok else
                    f"Ticks missed: {', '.join(str(m) for m in missed)} in {len(hogs)} runs"),
        "at": max(r["at"] for r in hogs),
        "label": "measured in QEMU, relative behaviour only",
    }


def main() -> int:
    metas = sorted(RAW.glob("*.json"))
    if not metas:
        print(f"trace_parse: no runs in {RAW.relative_to(ROOT)}", file=sys.stderr)
        return 1
    runs = []
    for mp in metas:
        meta = json.loads(mp.read_text())
        kev = mp.with_suffix(".kev")
        cps, events = parse_text(traceprinter(kev))
        res = analyse(cps, events, float(meta["secs"]))
        runs.append({**meta, "title": TITLES.get(meta["scenario"], meta["scenario"]), **res})
        print(f"  {meta['id']:<9} observed {res['observed']}/{res['expected']}  worst {res['worst_ms']} ms  "
              f"p99 {res['p99_ms']} ms  missed {res['missed']}  period {res['period_est_ms']} ms")
    runs.sort(key=lambda r: (ORDER.index(r["scenario"]) if r["scenario"] in ORDER else 9, r["n"]))
    OUT.write_text(json.dumps({"label": LABEL, "example": False, "period_ms": PERIOD_MS,
                               "deadline_ms": DEADLINE_MS, "runs": runs}, separators=(",", ":")) + "\n")
    rec = f02(runs)
    if rec:
        faults = json.loads(FAULTS.read_text()) if FAULTS.exists() else {}
        faults["F02"] = rec
        FAULTS.write_text(json.dumps(faults, indent=2) + "\n")
    print(f"trace_parse: {len(runs)} runs -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
