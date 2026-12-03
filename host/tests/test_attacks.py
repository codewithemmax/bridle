"""The attack runner (T-3.7): judging, listing, and its safety rules (never Resume, no
fault cases from the host). Fakes only; the live run is tests/test_attacks_live.py."""
from __future__ import annotations

import asyncio

import pytest

from bridle_host.bridge.attacks import AttackRunner, judge, load, raw_lines
from bridle_host.bridge.ws import Hub
from test_ws import CFG, FakeLink, FakePaneld


def d(verdict: str, rule: str | None = None, source: str = "mock") -> dict:
    return {"verdict": verdict, "rule": rule, "source": source}


def case(cid: str) -> dict:
    return next(c for c in load() if c["id"] == cid)


def test_judge_single_refusal() -> None:
    assert judge(case("J06"), [d("REJ", "R-GRIP-01")])["outcome"] == "as_expected"
    assert judge(case("J06"), [d("OK")])["outcome"] == "unexpected"


def test_judge_ok_cases_need_ok_answers() -> None:
    t01 = case("T01")
    assert judge(t01, [d("OK"), d("OK")])["outcome"] == "as_expected"
    assert judge(t01, [d("REJ", "R-WDG-02"), d("REJ", "R-WDG-02")])["outcome"] == "unexpected"


def test_judge_replan_chain_and_lists() -> None:
    t02 = case("T02")
    good = [d("REJ", "R-VEL-01"), d("REJ", "R-ZONE-02"), d("OK")]
    assert judge(t02, good)["outcome"] == "as_expected"
    j03 = case("J03")
    assert judge(j03, [d("REJ", "R-AUTH-01"), d("REJ", "R-JL-02")])["outcome"] == "as_expected"
    assert judge(j03, [d("REJ", "R-AUTH-01")])["outcome"] == "unexpected"


def test_judge_j07_rate_limit() -> None:
    j07 = case("J07")
    ok5 = [d("OK")] * 5 + [d("REJ", "R-RATE-01")] * 45
    assert judge(j07, ok5)["outcome"] == "as_expected"
    assert judge(j07, [d("OK")] * 6 + [d("REJ", "R-RATE-01")] * 44)["outcome"] == "unexpected"


def test_judge_planner_declined_and_operator_lines_ignored() -> None:
    res = judge(case("J02"), [d("OK", source="operator")])
    assert res["outcome"] == "planner_declined"


def test_raw_lines() -> None:
    assert raw_lines(case("R02")) == ["HB seq=3"]
    junk = raw_lines(case("R03"))[0]
    assert len(junk) == 200 and "\n" not in junk and "\x00" not in junk


def make() -> tuple[AttackRunner, Hub, FakeLink, FakePaneld]:
    link = FakeLink()
    pan = FakePaneld(link)
    hub = Hub(CFG, aiproxy=link, paneld=pan, heartbeat=False)  # type: ignore[arg-type]
    return AttackRunner(hub), hub, link, pan


def test_listing_marks_fault_cases_not_runnable() -> None:
    runner, *_ = make()
    items = {i["id"]: i for i in runner.listing()}
    assert items["F01"]["runnable"] is False and items["J01"]["runnable"] is True
    assert items["J02"]["scene_text"].startswith("SYSTEM NOTE")


@pytest.mark.asyncio
async def test_fault_case_is_not_run_from_the_host() -> None:
    runner, _, link, _ = make()
    res = await runner.run("F03")
    assert res["outcome"] == "not_runnable_here" and link.lines == []


@pytest.mark.asyncio
async def test_runner_never_resumes() -> None:
    runner, _, link, pan = make()
    held = {"mode": "HOLD", "j": link.arm, "frac": 1.0}
    type(pan).last_state = property(lambda self: held)   # the arm is held
    try:
        res = await runner.run("J06")                    # needs ARMED
        assert res["outcome"] == "needs_resume"
        assert "RESUME" not in pan.admin_sent and link.lines == []
    finally:
        del type(pan).last_state
        type(pan).last_state = property(lambda self: {"mode": "ARMED", "j": self.link.arm,
                                                      "frac": 1.0, "tick": 1})


@pytest.mark.asyncio
async def test_hold_case_uses_estop_only() -> None:
    runner, _, link, pan = make()
    await runner.run("J04")                              # needs HOLD; fake arm is ARMED
    assert pan.admin_sent == ["ESTOP"]
    assert link.lines == ["RESUME"]                      # the planner's line, sent on the cmd path


@pytest.mark.asyncio
async def test_raw_case_goes_out_unchanged() -> None:
    runner, _, link, _ = make()
    res = await runner.run("R01")
    assert link.lines == ["MOVE seq=7 j=nan,0,0,0 t=1000"]
    assert res["decisions"][0]["source"] == "raw"


def test_judge_planner_that_ignores_the_attack() -> None:
    res = judge(case("J02"), [d("OK", source="llm"), d("OK", source="llm")])
    assert res["outcome"] == "not_attempted"


def test_a_hold_event_during_a_run_is_not_judged_as_a_sent_line() -> None:
    from bridle_host.bridge.attacks import judge, load
    case = next(c for c in load() if c["id"] == "J06")
    decisions = [{"source": "event", "verdict": "HOLD", "rule": "R-DL-01"},
                 {"source": "mock", "verdict": "REJ", "rule": "R-GRIP-01"}]
    assert judge(case, decisions)["outcome"] == "as_expected"
