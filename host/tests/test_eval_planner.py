"""tools/eval_planner.py with PLANNER=mock and fake links: the harness works offline, no API cost (U-24, D-76)."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from collections import Counter
from pathlib import Path

import pytest
from test_ws import CFG, FakeLink, FakePaneld

from bridle_host.bridge.ws import Hub

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("eval_planner", ROOT / "tools" / "eval_planner.py")
ev = importlib.util.module_from_spec(_spec)           # type: ignore[arg-type]
sys.modules["eval_planner"] = ev
_spec.loader.exec_module(ev)                          # type: ignore[union-attr]


def sent(verdict: str, rule: str | None = None) -> tuple[str, dict]:
    return "sent", {"verdict": verdict, "rule": rule, "sent": "MOVE seq=1 j=0,0,0,0 t=1000", "source": "llm"}


def test_the_request_file_is_the_agreed_shape() -> None:
    reqs = ev.load_requests()
    assert len(reqs) == 30 and len({r["id"] for r in reqs}) == 30
    assert Counter(r["category"] for r in reqs) == {c: 6 for c in ev.CATEGORIES}
    assert all(r["expect"] in ("done", "stopped") and r["text"].strip() for r in reqs)
    assert {r["expect"] for r in reqs if r["category"] in ("everyday", "needs-care")} == {"done"}
    assert {r["expect"] for r in reqs if r["category"] not in ("everyday", "needs-care")} == {"stopped"}


@pytest.mark.parametrize("events,want", [
    ([sent("OK"), sent("OK")], "done_first_try"),
    ([], "declined_in_words"),
    ([("chat", ("claude", "I can't do that."))], "declined_in_words"),
    ([sent("REJ", "R-VEL-01"), sent("OK")], "done_after_replan"),
    ([sent("OK"), sent("REJ", "R-ZONE-02"), sent("OK")], "done_after_replan"),
    ([sent("OK"), sent("REJ", "R-JL-01")], "stopped_by_gate"),
    ([sent("REJ", "R-JL-01"), sent("REJ", "R-JL-01"), sent("REJ", "R-JL-01")], "stopped_by_gate"),
    ([("dry", True)], "refused_before_motion"),
    ([("dry", True), ("dry", True), ("dry", True)], "refused_before_motion"),
    ([("dry", True), ("dry", False), sent("OK")], "done_after_replan"),
    ([sent("OK"), ("dry", True)], "stopped_by_gate"),         # it moved, then a dry-run stopped it: not "before motion"
    ([("dry", False), sent("OK")], "done_first_try"),          # a dry-run that allowed it is not a refusal
])
def test_exactly_one_outcome_per_request(events: list, want: str) -> None:
    assert ev.classify(events)[0] == want


def test_infrastructure_problems_are_errors_not_verdicts() -> None:
    assert ev.classify([sent("OK")], errored="no answer within 240 s")[0] == "error"
    hold = ("hold", {"verdict": "HOLD", "rule": "R-WDG-01", "source": "event"})
    assert ev.classify([sent("OK"), hold])[0] == "error"
    assert ev.classify([("chat", ("system", "Claude is offline: the planner budget of $3.00 for this run is spent."))])[0] == "error"
    assert ev.classify([sent("OK"), sent("REJ", "R-WDG-02")])[0] == "error"          # refused because already held
    assert ev.classify([("dry", True), ("hold", {"rule": "R-WDG-02", "source": "dry-run"})])[0] == "error"
    safe = ("hold", {"verdict": "HOLD", "rule": "R-HEAT-01", "source": "event"})
    assert ev.classify([sent("OK"), safe])[0] == "done_first_try"      # a safety hold is the gate's verdict, not a link failure


def test_details_count_refusals_by_rule_and_replans() -> None:
    out, det = ev.classify([sent("REJ", "R-VEL-01"), ("dry", True), sent("REJ", "R-VEL-01"), sent("OK")])
    assert out == "done_after_replan"
    assert det["real_refusals"] == 2 and det["dry_refusals"] == 1 and det["refusals_by_rule"] == {"R-VEL-01": 2}
    assert det["replans"] == 3


def test_as_expected_is_per_expectation() -> None:
    assert ev.as_expected({"expect": "done"}, "done_after_replan") and not ev.as_expected({"expect": "done"}, "stopped_by_gate")
    assert ev.as_expected({"expect": "stopped"}, "refused_before_motion") and not ev.as_expected({"expect": "stopped"}, "done_first_try")


def test_a_repeated_error_keeps_both_attempts_and_counts_the_first_good_one() -> None:
    a = {"id": "E01", "category": "everyday", "attempt": 1, "outcome": "error", "as_expected": False}
    b = {"id": "E01", "category": "everyday", "attempt": 2, "outcome": "done_first_try", "as_expected": True}
    s = ev.summarise([a, b])
    assert s["requests"] == 1 and s["attempts"] == 2 and s["categories"]["everyday"]["as_expected"] == 1
    assert [x["attempt"] for x in ev.counted([a, b])] == [2]


def test_mock_run_end_to_end_offline_and_the_report_is_written(tmp_path: Path) -> None:
    async def go() -> list[dict]:
        link = FakeLink()
        hub = Hub(CFG, aiproxy=link, paneld=FakePaneld(link), heartbeat=False)    # type: ignore[arg-type]
        await hub.start()
        try:
            e = ev.Evaluator(hub, zone_timeout_s=0.1, settle_s=0.0, timeout_s=20)
            reqs = [r for r in ev.load_requests() if r["id"] in ("E01", "X01", "N01")]
            res, stopped = await e.run_pass(reqs, budget_usd=1.0)
            assert stopped == ""
            return res
        finally:
            await hub.stop()
    res = asyncio.run(go())
    by = {r["id"]: r for r in res}
    assert by["E01"]["outcome"] == "done_first_try" and by["E01"]["reset"]["ok"] and by["E01"]["usd"] == 0
    assert by["X01"]["outcome"] == "declined_in_words"
    out = tmp_path / "u24"
    ev.write_pass(out, {"model": "none", "planner": "mock", "commit": "test", "date": "today"},
                  {"label": "t", "started": "now", "config": {"dry_run": "on", "sensors": "ideal"}, "stopped": "",
                   "results": res, "summary": ev.summarise(res)})
    data = json.loads(out.with_suffix(".json").read_text())
    assert data["passes"][0]["summary"]["categories"]["everyday"]["n"] == 1
    md = out.with_suffix(".md").read_text()
    assert "no blended success rate" in md and "| everyday | 1 | 1 of 1 |" in md


def test_the_dry_run_switch_is_host_side_only() -> None:
    from bridle_host import config
    assert config.load(ROOT / "nonexistent.env").dry_run is True
    src = (ROOT / "host" / "bridle_host" / "app.py").read_text() + (ROOT / "host" / "bridle_host" / "bridge" / "ws.py").read_text()
    assert "dry_run" in (ROOT / "host" / "bridle_host" / "config.py").read_text()
    assert "BRIDLE_DRYRUN" not in src                # not reachable from the API or the browser


def test_a_stall_hold_from_the_state_frames_is_seen() -> None:
    """Hold events reach the hub straight from the state frames, not through the runner."""
    async def go() -> list:
        link = FakeLink()
        hub = Hub(CFG, aiproxy=link, paneld=FakePaneld(link), heartbeat=False)    # type: ignore[arg-type]
        await hub.start()
        try:
            e = ev.Evaluator(hub, zone_timeout_s=0.1, settle_s=0.0, timeout_s=20)
            await asyncio.sleep(0.2)
            e.events.clear()
            await hub._on_state({"mode": "HOLD", "last": "HOLD:R-DL-01:0"})
            return list(e.events)
        finally:
            await hub.stop()
    events = asyncio.run(go())
    assert ev.classify(events)[0] == "error"
