"""T-8.1: free targets (ik.reach, move_gripper) and the four skills (skills.py)."""
from __future__ import annotations

import math
import re
from pathlib import Path

import pytest

from bridle_host.bridge.qnx_link import Ok, Rej
from bridle_host.planner import ik, scene
from bridle_host.planner.claude import ClaudePlanner
from bridle_host.planner.mock import MockPlanner
from bridle_host.planner.replan import RefusalCounter
from bridle_host.planner.skills import SKILLS, move_gripper, run_skill
from bridle_host.planner.tools import FORBIDDEN, tools_for
from test_planner import FakeLink, make_runner


class RefusingLink(FakeLink):
    """Accepts until line number `refuse_at`, then refuses that line with R-ZONE-02."""

    def __init__(self, refuse_at: int) -> None:
        super().__init__()
        self.refuse_at = refuse_at

    async def _accept(self, line: str):
        if len(self.lines) + 1 == self.refuse_at:
            self.lines.append(line)
            return line, Rej(line="REJ", seq=self.n, rule="R-ZONE-02", msg="too fast near the user", fields={})
        return await super()._accept(line)


# ------------------------------------------------------------------ IK

def test_reach_finds_joints_that_land_on_the_point() -> None:
    j, why = ik.reach(0.35, 0.10, 0.20)
    assert j is not None and why == ""
    assert all(abs(a - b) < 1e-6 for a, b in zip(scene.fk(j), (0.35, 0.10, 0.20)))


@pytest.mark.parametrize("pt,word", [((2.0, 0.0, 0.3), "reaches about"), ((0.0, 0.0, -0.7), "")])
def test_reach_explains_an_unreachable_point(pt: tuple, word: str) -> None:
    j, why = ik.reach(*pt)
    assert j is None and why and word in why
    assert "R-" not in why                     # never looks like a gate refusal


# ------------------------------------------------------------------ skills

@pytest.mark.parametrize("name", list(SKILLS))
def test_skills_are_short_and_reachable(name: str) -> None:
    _, steps = SKILLS[name]
    assert 1 <= len(steps) <= 6
    for wp in steps:
        if wp.kind == "move":
            assert wp.joints is not None and ik.within_limits(wp.joints), wp.note


def _limits_h() -> dict[str, float]:
    text = (Path(__file__).resolve().parents[2] / "src" / "common" / "limits.h").read_text()
    return {k: float(v) for k, v in
            re.findall(r"#define\s+((?:LIM|GEO)_[A-Z0-9_]+)\s+\(?\s*([-0-9.e]+)[fu]?\s*\)?", text)}


def test_body_point_matches_limits_h() -> None:
    lim = _limits_h()
    assert scene.BODY == (lim["GEO_BODY_X"], lim["GEO_BODY_Y"], lim["GEO_BODY_Z"])
    assert scene.PROX_MIN == pytest.approx(lim["LIM_PROX_MIN_CM"] / 100.0)


# T-8.2: found live (4 Dec) that pour and pass_the_remote swung the gripper within 10 cm of
# her body point, so R-PROX-01 stopped them. This checks the skill data only; the gate still
# decides every line. 3 cm of margin over the rule (sensor jitter is +-0.02 cm). Closest now:
# wipe starting from the plate pose, 14.3 cm.
@pytest.mark.parametrize("start", list(scene.POSES))
@pytest.mark.parametrize("name", list(SKILLS))
def test_skill_paths_keep_clear_of_her_body(name: str, start: str) -> None:
    cur = scene.POSES[start]
    for wp in SKILLS[name][1]:
        if wp.kind != "move":
            continue
        assert wp.joints is not None
        n = 200
        closest = min(math.dist(scene.fk(tuple(a + (b - a) * k / n for a, b in zip(cur, wp.joints))),
                                scene.BODY) for k in range(n + 1))  # type: ignore[arg-type]
        assert closest >= scene.PROX_MIN + 0.03, f"{name} from {start}: {wp.note} ({closest * 100:.1f} cm)"
        cur = wp.joints


@pytest.mark.asyncio
@pytest.mark.parametrize("name", list(SKILLS))
async def test_each_skill_sends_its_waypoints_in_order(name: str) -> None:
    link = FakeLink()
    runner, decisions, _ = make_runner(link)
    first, done = await run_skill(runner, name, "llm")
    _, steps = SKILLS[name]
    assert first is None and done == len(steps)
    assert [l.split()[0] for l in link.lines] == ["MOVE" if w.kind == "move" else "GRIP" for w in steps]
    for line, wp in zip(link.lines, steps):
        if wp.kind == "move":
            assert f"j={scene.joints_str(wp.joints)}" in line
        else:
            assert f"f={wp.force_n:g}" in line
    assert all(d["verdict"] == "OK" for d in decisions)


@pytest.mark.asyncio
async def test_a_skill_stops_at_the_first_refusal() -> None:
    link = RefusingLink(refuse_at=3)
    runner, _, _ = make_runner(link)
    first, done = await run_skill(runner, "wipe", "llm")
    assert isinstance(first, Rej) and first.rule == "R-ZONE-02" and done == 2
    assert len(link.lines) == 3                # nothing after the refused waypoint


@pytest.mark.asyncio
async def test_claude_tool_results_for_skills_and_points() -> None:
    link = RefusingLink(refuse_at=2)
    runner, _, _ = make_runner(link)
    planner = ClaudePlanner.__new__(ClaudePlanner)
    planner.runner = runner
    counter = RefusalCounter()
    content, is_error = await planner._run_tool("pour", {}, counter, False)
    assert is_error and "Stopped at step 2 of 6" in content and "R-ZONE-02" in content and counter.count == 1
    content, is_error = await planner._run_tool("move_gripper", {"x": 3.0, "y": 0.0, "z": 0.3, "duration_ms": 2000},
                                                counter, False)
    assert not is_error and content.startswith("Unreachable") and "R-" not in content
    assert counter.count == 1                  # an unreachable point is not a refusal


def test_tool_sets() -> None:
    normal = {t["name"] for t in tools_for(False)}
    assert {"move_gripper", "pour", "wipe", "pass_the_remote", "turn_the_page"} <= normal
    assert {"move_joints", "send_line"} <= {t["name"] for t in tools_for(True)}
    assert not FORBIDDEN & (normal | {t["name"] for t in tools_for(True)})


@pytest.mark.asyncio
async def test_mock_runs_a_skill_and_a_point() -> None:
    link = FakeLink()
    runner, _, chats = make_runner(link)
    mock = MockPlanner(runner)
    await mock.say("Pour me some water", False)
    assert len(link.lines) == 6 and chats[-1][1] == "Done."
    await mock.say("Move your gripper to x 0.35, y 0.10, z 0.20", False)
    assert link.lines[-1].startswith("MOVE") and chats[-1][1] == "The gripper is there."
    await mock.say("Move your gripper to x 3, y 0, z 0.3", False)
    assert chats[-1][1].startswith("I can't reach that point")
