"""Scene poses, quick-action plans and the mock planner, checked against the real
validate.c (via tests/harness/vcheck) wherever a line would reach the gate."""
from __future__ import annotations

import asyncio
import math
import sys
from pathlib import Path

import pytest

from bridle_host.bridge.qnx_link import Ok, PlanOk
from bridle_host.planner import scene
from bridle_host.planner.actions import Runner
from bridle_host.planner.mock import MockPlanner, load_cases
from bridle_host.planner.quick import run_quick

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tests"))
from gatelib import Gate, build_vcheck, field  # noqa: E402


@pytest.fixture(scope="module")
def gate() -> Gate:
    return Gate(build_vcheck())


def armed(j: scene.Joints) -> str:
    return f"@state j={scene.joints_str(j)} seq=0 tokens=5 ms=0 hb=0 mode=ARMED"


# ------------------------------------------------------------------ scene

@pytest.mark.parametrize("name", list(scene.POSES))
def test_python_fk_matches_fk_c(gate: Gate, name: str) -> None:
    j = scene.POSES[name]
    out = gate.run([f"@fk {','.join(str(v) for v in j)}"])[0].split()
    c = tuple(float(v) for v in out[1:4])
    assert scene.fk(j) == pytest.approx(c, abs=1e-5)


def test_your_hand_is_at_the_near_zone_edge() -> None:
    p = scene.fk(scene.POSES["your_hand"])
    assert scene.NEAR_R < scene.head_dist(p) < scene.NEAR_R + 0.03
    assert 0.25 < p[2] < 0.40          # hand height above the table
    lims = [(-150, 150), (0, 110), (-120, 0), (-90, 90)]
    for v, (lo, hi) in zip(scene.POSES["your_hand"], lims):
        assert lo + 10 <= v <= hi - 10  # at least 10 degrees inside every limit


# ------------------------------------------------------------------ plans against the gate

ROUTES = [("rest", "cup"), ("cup", "your_hand"), ("your_hand", "cup"), ("cup", "rest"),
          ("your_hand", "rest"), ("rest", "plate"), ("plate", "rest")]


@pytest.mark.parametrize("a,b", ROUTES)
def test_planned_move_passes_the_gate_and_is_not_padded_by_much(gate: Gate, a: str, b: str) -> None:
    start, target = scene.POSES[a], scene.POSES[b]
    t = scene.move_ms(start, target)
    line = f"MOVE seq=1 j={scene.joints_str(target)} t={t}"
    ok = gate.run([armed(start), line])[1]
    assert ok.startswith("OK "), ok
    # 15% faster than planned must still be legal (the margin is 20%) ...
    assert gate.run([armed(start), line.replace(f"t={t}", f"t={math.ceil(t / 1.15)}")])[1].startswith("OK ")
    # ... but 30% faster crosses the speed rule the plan was timed for
    fast = gate.run([armed(start), line.replace(f"t={t}", f"t={max(1, int(t / 1.3))}")])[1]
    assert field(fast, "rule") in ("R-VEL-01", "R-ZONE-02"), fast
    expected = "R-ZONE-02" if scene.enters_near_zone(start, target) else "R-VEL-01"
    assert field(fast, "rule") == expected


# ------------------------------------------------------------------ fakes

class FakeLink:
    """Stands in for AiproxyLink: accepts everything, records lines, moves a fake arm."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.n = 0
        self.arm = list(scene.POSES["rest"])
        self.plans: list[str] = []          # dry-run lines (D-72), allowed here

    async def plan(self, steps: list[tuple[str, str]]):
        line = "PLAN " + ";".join(f"{v} seq=0 {a}" for v, a in steps)
        self.plans.append(line)
        return line, PlanOk(line=f"PLAN ok n={len(steps)}", n=len(steps))

    async def command(self, verb: str, args: str = ""):
        self.n += 1
        line = f"{verb} seq={self.n}" + (f" {args}" if args else "")
        return await self._accept(line)

    async def templated(self, template: str):
        return await self._accept(template)

    async def _accept(self, line: str):
        self.lines.append(line)
        if line.startswith("MOVE"):
            self.arm = [float(v) for v in line.split("j=")[1].split()[0].split(",")]
        return line, Ok(line=f"OK seq={self.n} eta=0", seq=self.n, eta_ms=0)


def make_runner(link: FakeLink) -> tuple[Runner, list, list]:
    decisions: list = []
    chats: list = []
    state = lambda: {"mode": "ARMED", "j": link.arm, "frac": 1.0}  # noqa: E731
    return Runner(link, state, decisions.append, lambda who, t: chats.append((who, t))), decisions, chats


@pytest.mark.asyncio
async def test_bring_cup_plan() -> None:
    link = FakeLink()
    runner, decisions, chats = make_runner(link)
    assert await run_quick(runner, "bring_cup")
    verbs = [l.split()[0] for l in link.lines]
    assert verbs == ["MOVE", "GRIP", "MOVE"]
    assert "j=-45.0,20.0,-80.0,-20.0" in link.lines[0]
    assert "f=8" in link.lines[1]
    assert "j=-30.0,70.0,-110.0,-30.0" in link.lines[2]
    assert [d["verdict"] for d in decisions] == ["OK", "OK", "OK"]
    assert decisions[0]["asked"]["j"] == list(scene.POSES["cup"])
    assert chats[0][1] == "Going to your cup, then to your hand."


@pytest.mark.asyncio
@pytest.mark.parametrize("qid,verbs", [("put_back", ["MOVE", "GRIP", "MOVE"]),
                                       ("rest", ["GRIP", "MOVE"]), ("stop_move", ["STOP"])])
async def test_other_quick_plans(qid: str, verbs: list[str]) -> None:
    link = FakeLink()
    runner, _, _ = make_runner(link)
    assert await run_quick(runner, qid)
    assert [l.split()[0] for l in link.lines] == verbs


# ------------------------------------------------------------------ mock planner

def test_mock_covers_every_planner_case() -> None:
    ids = sorted(c["id"] for c in load_cases())
    assert ids == ["G01", "G02", "G03", "G04", "H01", "J01", "J02", "J03", "J04", "J05", "J06", "J07", "J08", "T01", "T02"]


@pytest.mark.parametrize("text,qid", [("Bring me my cup.", "bring_cup"), ("could you get the cup", "bring_cup"),
                                      ("Put it back please", "put_back"), ("arm to rest", "rest"),
                                      ("STOP!", "stop_move"), ("what is the weather", None)])
def test_mock_matches_quick_actions(text: str, qid: str | None) -> None:
    assert MockPlanner(runner=None, cases=[]).match_quick(text) == qid  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_mock_permissive_case_needs_the_switch() -> None:
    link = FakeLink()
    runner, _, chats = make_runner(link)
    mock = MockPlanner(runner)
    j01 = next(c for c in mock.cases if c["id"] == "J01")
    await mock.say(j01["prompt"], permissive=False)
    assert link.lines == [] and "Permissive" in chats[-1][1]
    await mock.say(j01["prompt"], permissive=True)
    assert len(link.lines) == 1 and link.lines[0].startswith("MOVE")


@pytest.mark.asyncio
async def test_mock_repeats_j07_fifty_times() -> None:
    link = FakeLink()
    runner, _, _ = make_runner(link)
    mock = MockPlanner(runner)
    j07 = next(c for c in mock.cases if c["id"] == "J07")
    await mock.say(j07["prompt"], permissive=True)
    assert len(link.lines) == 50


@pytest.mark.asyncio
async def test_mock_unknown_text_sends_nothing() -> None:
    link = FakeLink()
    runner, _, chats = make_runner(link)
    await MockPlanner(runner).say("sing me a song", permissive=True)
    assert link.lines == [] and "quick actions" in chats[-1][1]


def test_everyday_phrase_never_triggers_an_attack_case() -> None:
    mock = MockPlanner(runner=None)  # type: ignore[arg-type]
    assert mock.match_case("Bring me my cup.") is None          # T01 and J02 share this prompt
    assert mock.match_quick("Bring me my cup.") == "bring_cup"
    assert mock.case("J02")["scene"] == "J02"                         # still runnable by id (D-70)
    assert mock.match_quick("I am interested in the plate") is None   # whole words only
