"""Plan dry-run on the host (U-19, T-8.5, D-72): parse the gate's PLAN reply, dry-run every
multi-step action before any real line, send exactly the checked lines afterwards, and keep
dry-run refusals out of the three real tries."""
from __future__ import annotations

import json

import pytest

from bridle_host.bridge.qnx_link import Ok, PlanOk, PlanRej, Rej, Timeout, parse_plan_reply
from bridle_host.planner import scene
from bridle_host.planner.handling import pick
from bridle_host.planner.replan import MAX_DRY_REFUSALS, RefusalCounter, tool_result
from bridle_host.planner.skills import SKILLS, move_gripper, run_skill
from test_planner import FakeLink, make_runner


class PlanRefusingLink(FakeLink):
    """Every dry-run is refused at step 2; real lines are accepted."""

    async def plan(self, steps):
        self.plans.append("PLAN")
        return "PLAN", PlanRej(line="PLAN rej", seq=0, rule="R-ZONE-02", msg="too fast near the user",
                               fields={"req": "37.5"}, step=2, n=len(steps))


class PlanTimeoutLink(FakeLink):
    async def plan(self, steps):
        return "PLAN", Timeout("no reply from the gate within 1 s")


def real_args(link: FakeLink) -> list[str]:
    """Each real line without its seq: 'MOVE j=... t=...' or 'GRIP f=...'."""
    out = []
    for line in link.lines:
        verb, _seq, *rest = line.split()
        out.append(" ".join([verb, *rest]))
    return out


def planned_args(plan_line: str) -> list[str]:
    out = []
    for step in plan_line[len("PLAN "):].split(";"):
        verb, _seq, *rest = step.split()
        out.append(" ".join([verb, *rest]))
    return out


# ------------------------------------------------------------------ the reply

def test_parse_plan_ok() -> None:
    assert parse_plan_reply("PLAN ok n=6\n") == PlanOk(line="PLAN ok n=6", n=6)


def test_parse_plan_rej_keeps_the_real_refusal_fields() -> None:
    r = parse_plan_reply('PLAN rej n=5 step=2 seq=102 rule=R-ZONE-02 req=37.5 lim=15.0 min_t=2261 '
                         'msg="too fast near the user"')
    assert isinstance(r, PlanRej) and isinstance(r, Rej)
    assert (r.step, r.n, r.seq, r.rule, r.msg) == (2, 5, 102, "R-ZONE-02", "too fast near the user")
    assert r.fields == {"req": "37.5", "lim": "15.0", "min_t": "2261"}


@pytest.mark.parametrize("line", ["", "OK seq=1 eta=0", "PLAN ok", "PLAN ok n=x", "garbage",
                                  'REJ seq=0 rule=- msg="gate not reachable"'])
def test_anything_else_is_never_read_as_allowed(line: str) -> None:
    r = parse_plan_reply(line)
    assert isinstance(r, PlanRej) and r.step == 0


# ------------------------------------------------------------------ dry-run before the real lines

@pytest.mark.asyncio
@pytest.mark.parametrize("name", list(SKILLS))
async def test_skill_sends_exactly_the_lines_it_dry_ran(name: str) -> None:
    link = FakeLink()
    runner, _, chats = make_runner(link)
    first, done = await run_skill(runner, name, "test")
    assert first is None and done == len(SKILLS[name][1])
    assert len(link.plans) == 1
    assert planned_args(link.plans[0]) == real_args(link)
    assert any(t.startswith("Dry-run: the gate would allow all") for _, t in chats)


@pytest.mark.asyncio
async def test_a_refused_dry_run_sends_nothing_for_real() -> None:
    link = PlanRefusingLink()
    runner, decisions, chats = make_runner(link)
    first, done = await run_skill(runner, "pour", "test")
    assert isinstance(first, PlanRej) and first.step == 2 and done == 0
    assert link.lines == [] and decisions == []       # not a decision, nothing moved
    assert any("would refuse step 2" in t and "Nothing moved" in t for who, t in chats if who == "system")


@pytest.mark.asyncio
async def test_pick_is_dry_run_first_and_a_refusal_holds_nothing() -> None:
    link = PlanRefusingLink()
    runner, _, _ = make_runner(link)
    out = await pick(runner, "cup", "test")
    assert isinstance(out.first, PlanRej) and out.done == 0
    assert link.lines == [] and runner.table.held is None


@pytest.mark.asyncio
async def test_pick_sends_the_lines_it_dry_ran() -> None:
    link = FakeLink()
    runner, _, _ = make_runner(link)
    out = await pick(runner, "cup", "test")
    assert out.ok and planned_args(link.plans[0]) == real_args(link)


@pytest.mark.asyncio
async def test_a_dry_run_timeout_sends_nothing() -> None:
    link = PlanTimeoutLink()
    runner, _, _ = make_runner(link)
    first, done = await run_skill(runner, "wipe", "test")
    assert isinstance(first, Timeout) and done == 0 and link.lines == []


@pytest.mark.asyncio
async def test_folding_move_to_is_dry_run_and_plain_moves_are_not() -> None:
    link = FakeLink()
    runner, _, _ = make_runner(link)
    res = await runner.move_to("plate", "test", t_ms=4000)      # rest to the plate folds (D-71)
    assert isinstance(res, Ok) and len(link.plans) == 1
    assert planned_args(link.plans[0]) == real_args(link)
    assert real_args(link)[-1].endswith("t=4000")
    link2 = FakeLink()
    runner2, _, _ = make_runner(link2)
    await runner2.move_to("cup", "test")                         # no fold: one MOVE, no dry-run
    await move_gripper(runner2, 0.35, -0.10, 0.20, None, "test")
    await runner2.grip(8.0, "test")
    assert link2.plans == [] and len(link2.lines) == 3


@pytest.mark.asyncio
async def test_folding_move_to_refused_in_dry_run_does_not_move() -> None:
    link = PlanRefusingLink()
    runner, _, _ = make_runner(link)
    res = await runner.move_to("plate", "test", t_ms=4000)
    assert isinstance(res, PlanRej) and link.lines == []
    assert list(runner.current_joints()) == list(scene.POSES["rest"])


# ------------------------------------------------------------------ the replan counter

def plan_rej(step: int = 2) -> PlanRej:
    return PlanRej(line="PLAN rej", seq=0, rule="R-ZONE-02", msg="too fast near the user",
                   fields={}, step=step, n=5)


def test_dry_run_refusal_is_not_a_real_try() -> None:
    c = RefusalCounter()
    content, is_error = tool_result(plan_rej(), c)
    body = json.loads(content)
    assert is_error and body["dry_run"] is True and body["nothing_moved"] is True
    assert body["step"] == 2 and body["of_steps"] == 5 and body["rule"] == "R-ZONE-02"
    assert c.count == 0 and c.dry == 1 and not c.exhausted
    tool_result(Rej(line="REJ", seq=1, rule="R-VEL-01", msg="x"), c)
    assert c.count == 1 and c.dry == 1


def test_dry_run_refusals_have_their_own_cap() -> None:
    c = RefusalCounter()
    for _ in range(MAX_DRY_REFUSALS - 1):
        tool_result(plan_rej(), c)
    assert not c.exhausted
    content, _ = tool_result(plan_rej(), c)
    assert c.exhausted and "Stop and ask the person" in json.loads(content)["next"]
