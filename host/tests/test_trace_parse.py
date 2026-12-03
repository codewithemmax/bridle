"""tools/trace_parse.py: lateness against the fitted 10 ms schedule (T-5.3)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "trace_parse", Path(__file__).resolve().parents[2] / "tools" / "trace_parse.py")
assert _spec and _spec.loader
tp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tp)

CPS = 1_000_000          # 1 cycle = 1 us, easy to read


def text(starts_us: dict[int, int]) -> str:
    head = "TRACE_CYCLES_PER_SEC:: 1000000\n -- KERNEL EVENTS -- \n"
    lines = []
    for tick, t in starts_us.items():
        lines.append(f't:0x{t:x} CPU:00 USREVENT        :EVENT:100          STR:"l&", d0:0x{tick:08x} d1:0x00000000')
        lines.append(f't:0x{t + 40:x} CPU:01 USREVENT        :EVENT:101          STR:"\\"x", d0:0x{tick:08x} d1:0x00000028')
    return head + "\n".join(lines) + "\n"


def test_parse_reads_user_events_even_with_odd_str_bytes() -> None:
    cps, ev = tp.parse_text(text({5: 1000, 6: 11000}))
    assert cps == CPS
    assert [(e[1], e[2]) for e in ev] == [(100, 5), (101, 5), (100, 6), (101, 6)]


def test_on_time_run_is_not_late() -> None:
    starts = {k: 1000 + k * 10000 + (k % 3) * 300 for k in range(200)}    # 0.3 to 0.6 ms jitter
    r = tp.analyse(CPS, tp.parse_text(text(starts))[1], secs=2)
    assert r["observed"] == 200 and r["missed"] == 0
    assert r["worst_ms"] <= 0.6 and abs(r["period_est_ms"] - 10.0) < 0.5
    assert r["work_max_us"] == 40


def test_a_stall_counts_once_plus_the_ticks_it_swallowed() -> None:
    # gate's tick counter is per loop: after a 230 ms stall numbering continues, 22 expiries lost
    starts = {k: k * 10000 for k in range(100)}
    starts.update({k: k * 10000 + 220000 for k in range(100, 178)})
    r = tp.analyse(CPS, tp.parse_text(text(starts))[1], secs=2)
    assert r["worst_ms"] == 220.0
    assert (r["late"], r["missing"], r["missed"]) == (1, 22, 23)    # not every tick after it


def test_late_and_missing_ticks_both_count_as_missed() -> None:
    starts = {k: k * 10000 for k in range(150)}       # 150 of 200 expected ran
    starts[10] += 5000                                 # tick 10 starts 5 ms late (tick 11 is then early)
    starts[20] += 1500                                 # 1.5 ms late: within the deadline
    r = tp.analyse(CPS, tp.parse_text(text(starts))[1], secs=2)
    assert (r["late"], r["missing"], r["missed"]) == (1, 50, 51)
    assert r["worst_ms"] == 5.0
    assert r["p99_ms"] is None                         # 25% never ran: no honest 99% figure


def test_starved_run_reports_everything_missed() -> None:
    r = tp.analyse(CPS, [], secs=20)
    assert (r["expected"], r["observed"], r["missed"]) == (2000, 0, 2000)


def test_f02_record_comes_from_the_hogs_runs_only() -> None:
    runs = [{"scenario": "hogs", "missed": 0, "worst_ms": 0.9, "at": "a"},
            {"scenario": "hogs", "missed": 3, "worst_ms": 30.0, "at": "b"},
            {"scenario": "p10", "missed": 2000, "worst_ms": None, "at": "c"}]
    rec = tp.f02(runs)
    assert rec["outcome"] == "not_as_expected" and rec["missed_ticks"] == [0, 3]
