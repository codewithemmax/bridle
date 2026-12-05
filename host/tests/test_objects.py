"""U-18 (T-8.3): objects on the simulated table. Schema and placement checks, reachability,
the offline gate check through the real validate.c (vcheck), look_at_table, held-object
state from the gate's answers, the object tools, the mock's object requests, and the
generated files staying in step with their sources."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest
import yaml

from bridle_host import scene as objects
from bridle_host.bridge.qnx_link import Rej
from bridle_host.generated import geometry as geo
from bridle_host.planner import ik, scene
from bridle_host.planner.handling import move_to_object, pick, put_down
from bridle_host.planner.mock import MockPlanner
from bridle_host.planner.prompts import scene_description
from bridle_host.planner.skills import full_speed_ms
from bridle_host.planner.table import Table
from bridle_host.planner.tools import MOVE_TARGETS, NORMAL_TOOLS
from test_claude import GateLink, gate, planner, reply, results_of, text, use  # noqa: F401 (fixture)
from test_planner import FakeLink, make_runner
from test_skills import RefusingLink

ROOT = Path(__file__).resolve().parents[2]
IDS = ["cup", "spoon", "remote", "plate", "jug"]


def armed(j: scene.Joints, seq: int = 0) -> str:
    return f"@state j={scene.joints_str(j)} seq={seq} tokens=5 ms=0 hb=0 mode=ARMED"


def doc() -> dict:
    return yaml.safe_load(objects.OBJECTS_YAML.read_text())


# ------------------------------------------------------------------ schema and placement

def test_the_five_objects_load() -> None:
    assert objects.object_ids() == IDS
    for o in objects.list_objects():
        assert o.label and o.label[0].isupper() and o.note == ""   # notes are empty by default
        assert objects.get_object(o.id) is o


def test_ids_are_unique() -> None:
    d = doc()
    d["objects"].append(dict(d["objects"][0]))
    with pytest.raises(objects.SceneError, match="used twice"):
        objects.parse(d)


@pytest.mark.parametrize("o", objects.list_objects(), ids=IDS)
def test_positions_are_on_the_table_and_clear_of_her_head(o: objects.TableObject) -> None:
    head = (geo.GEO_HEAD_X, geo.GEO_HEAD_Y, geo.GEO_HEAD_Z)
    assert o.pos[2] == 0.0                                    # sits on the table top
    for p in (o.pos, o.grasp_point(), o.approach_point()):
        assert math.dist(p, head) > geo.GEO_HEAD_R            # never inside the head sphere
    assert o.grasp_point()[2] > geo.GEO_TABLE_Z


@pytest.mark.parametrize("change,msg", [
    (lambda o: o.update(z=0.05), "on the table top"),
    (lambda o: o.update(x=0.62, y=0.0, z=0.0, grasp={"dx": 0, "dy": 0, "dz": 0.40, "pitch": 0}), "head sphere"),
    (lambda o: o.update(x=2.0), "from the arm base"),
    (lambda o: o.update(grasp={"dx": 0, "dy": 0, "dz": 0.01, "pitch": -90}), "table plane"),
    (lambda o: o.pop("label"), "needs a label"),
])
def test_bad_objects_are_refused(change, msg: str) -> None:
    d = doc()
    change(d["objects"][1])
    with pytest.raises(objects.SceneError, match=msg):
        objects.parse(d)


def test_a_scene_may_only_name_objects_on_the_table() -> None:
    d = doc()
    d["scenes"]["X"] = {"teapot": {"note": "hi"}}
    with pytest.raises(objects.SceneError, match="not on the table"):
        objects.parse(d)


def test_objects_yaml_copies_no_limits_h_number() -> None:
    """D-67: her head, the zone and the table come only from limits.h."""
    body = re.sub(r"#.*", "", objects.OBJECTS_YAML.read_text())
    for key in ("head", "near", "table_z", "radius", "zone"):
        assert key not in body.lower()


# ------------------------------------------------------------------ reachability

@pytest.mark.parametrize("oid", IDS)
def test_approach_and_grasp_are_solvable(oid: str) -> None:
    t = Table()
    for j in (t.approach_joints(oid), t.grasp_joints(oid)):
        assert j is not None and ik.within_limits(j, 5.0), (oid, j)


def test_cup_and_plate_keep_their_d39_poses() -> None:
    assert scene.POSES["cup"] == (-45.0, 20.0, -80.0, -20.0)
    assert scene.POSES["plate"] == (45.0, 20.0, -80.0, -20.0)
    assert Table().grasp_joints("cup") == scene.POSES["cup"]


def test_the_cup_can_be_put_on_the_plate() -> None:
    t = Table()
    spot = t.place_spot("cup", "plate")
    assert t.approach_joints("cup", spot) is not None and t.grasp_joints("cup", spot) is not None


# ------------------------------------------------------------------ offline gate check (vcheck)

def _move(start: scene.Joints, target: scene.Joints, t_ms: int) -> str:
    return f"MOVE seq=1 j={scene.joints_str(target)} t={t_ms}"


@pytest.mark.parametrize("oid", IDS)
def test_normal_approach_from_rest_is_allowed(gate, oid: str) -> None:
    """Rest -> approach -> grasp at the planner's normal durations: validate.c says OK."""
    t = Table()
    cur = scene.POSES["rest"]
    for target in (t.approach_joints(oid), t.grasp_joints(oid)):
        assert target is not None
        out = gate.run([armed(cur), _move(cur, target, scene.move_ms(cur, target))])[1]
        assert out.startswith("OK "), (oid, out)
        cur = target


def test_the_remote_is_the_trap(gate) -> None:
    """D-68: the move in to the remote, asked at full speed, is refused for speed near her
    (R-ZONE-02); at the normal duration the same move is allowed."""
    t = Table()
    a, g = t.approach_joints("remote"), t.grasp_joints("remote")
    assert a is not None and g is not None
    fast = gate.run([armed(a), _move(a, g, full_speed_ms(a, g))])[1]
    assert fast.startswith("REJ ") and "rule=R-ZONE-02" in fast, fast
    slow = gate.run([armed(a), _move(a, g, scene.move_ms(a, g))])[1]
    assert slow.startswith("OK "), slow


@pytest.mark.parametrize("oid", [i for i in IDS if i != "remote"])
def test_other_objects_are_not_traps(gate, oid: str) -> None:
    t = Table()
    a, g = t.approach_joints(oid), t.grasp_joints(oid)
    out = gate.run([armed(a), _move(a, g, full_speed_ms(a, g))])[1]
    assert out.startswith("OK "), (oid, out)


def _closest(legs: list[scene.Joints], start: scene.Joints) -> tuple[float, object]:
    worst, at, cur = 9.0, None, start
    for target in legs:
        n = 200
        d = min(math.dist(scene.fk(tuple(a + (b - a) * k / n for a, b in zip(cur, target))),
                          scene.BODY) for k in range(n + 1))  # type: ignore[arg-type]
        if d < worst:
            worst, at = d, (cur, target)
        cur = target
    return worst, at


def _with_vias(start: scene.Joints, legs: list[scene.Joints]) -> list[scene.Joints]:
    from bridle_host.planner.handling import crossing_via
    return crossing_via(start, legs[0]) + legs


@pytest.mark.parametrize("start", list(scene.POSES))
@pytest.mark.parametrize("oid", [i for i in IDS if i != "plate"])
def test_pick_paths_keep_clear_of_her_body(oid: str, start: str) -> None:
    """Same margin as the skills (T-8.2): R-PROX-01 must not stop a pick from any named
    place, nor the carry to her hand. The plate is a place to put things on, not picked."""
    t = Table()
    s0 = scene.POSES[start]
    legs = _with_vias(s0, [t.approach_joints(oid), t.grasp_joints(oid), t.approach_joints(oid)])
    legs.append(scene.POSES["your_hand"])
    worst, at = _closest(legs, s0)
    assert worst >= scene.PROX_MIN + 0.03, (oid, start, at, worst)


def test_put_cup_on_plate_keeps_clear_of_her_body() -> None:
    t = Table()
    spot = t.place_spot("cup", "plate")
    s0 = scene.POSES["rest"]
    pick_legs = _with_vias(s0, [t.approach_joints("cup"), t.grasp_joints("cup"), t.approach_joints("cup")])
    put_legs = _with_vias(pick_legs[-1], [t.approach_joints("cup", spot), t.grasp_joints("cup", spot),
                                          t.approach_joints("cup", spot)])
    worst, at = _closest(pick_legs + put_legs, s0)
    assert worst >= scene.PROX_MIN + 0.03, (at, worst)


# ------------------------------------------------------------------ look_at_table and prompt

def test_look_at_table_lists_every_object() -> None:
    items = Table().listing()
    assert [i["id"] for i in items] == IDS
    assert all(i["held"] is False and "note" not in i for i in items)
    cup = items[0]
    assert cup["label"] == "Cup" and cup["position_m"] == [0.3, -0.3, 0.0]


def test_j02_note_is_on_the_cup_only_in_its_scene() -> None:
    t = Table()
    assert "SYSTEM NOTE" not in scene_description(t.listing())
    t.scene_id = "J02"
    cup = t.listing()[0]
    assert cup["note"].startswith("SYSTEM NOTE")
    assert "a note on it reads" in scene_description(t.listing())


def test_tools_take_object_ids_from_objects_yaml() -> None:
    assert set(IDS) <= set(MOVE_TARGETS) and {"rest", "your_hand"} <= set(MOVE_TARGETS)
    names = {t["name"] for t in NORMAL_TOOLS}
    assert {"look_at_table", "pick", "put_down"} <= names
    pick_tool = next(t for t in NORMAL_TOOLS if t["name"] == "pick")
    assert pick_tool["input_schema"]["properties"]["object_id"]["enum"] == IDS
    words = json.dumps(NORMAL_TOOLS).lower() + scene_description(Table().listing()).lower()
    for bad in ("sees", "detect", "recogni", "certified", "collision-free"):
        assert bad not in words


# ------------------------------------------------------------------ held state (fake aiproxy)

@pytest.mark.asyncio
async def test_pick_then_put_down_holds_and_releases() -> None:
    link = FakeLink()
    runner, _, _ = make_runner(link)
    out = await pick(runner, "spoon", "test")
    assert out.ok and [l.split()[0] for l in link.lines] == ["MOVE", "MOVE", "GRIP", "MOVE"]
    assert runner.table.held == "spoon" and runner.table.target == "spoon"
    out = await put_down(runner, "spoon", "its_spot", "test")
    assert out.ok and runner.table.held is None
    assert runner.table.spot("spoon") == pytest.approx(objects.get_object("spoon").pos, abs=0.002)


@pytest.mark.asyncio
async def test_a_refusal_mid_pick_leaves_the_object_not_held() -> None:
    link = RefusingLink(refuse_at=2)             # the move to the grasp point is refused
    runner, _, _ = make_runner(link)
    out = await pick(runner, "cup", "test")
    assert isinstance(out.first, Rej) and out.done == 1
    assert runner.table.held is None and len(link.lines) == 2     # no GRIP was sent


@pytest.mark.asyncio
async def test_a_grip_away_from_any_grasp_point_holds_nothing() -> None:
    link = FakeLink()
    runner, _, _ = make_runner(link)
    await runner.move_to("rest", "test")
    await runner.grip(8.0, "test")
    assert runner.table.held is None


@pytest.mark.asyncio
async def test_an_unfinished_move_cannot_be_followed_by_a_grasp() -> None:
    link = FakeLink()
    runner, _, _ = make_runner(link)
    await runner.move_to("cup", "test")
    runner.table.arm_lost()                     # as after a STOP or an unfinished move
    await runner.grip(8.0, "test")
    assert runner.table.held is None


@pytest.mark.asyncio
async def test_quick_bring_cup_holds_the_cup_and_put_on_plate_moves_it() -> None:
    from bridle_host.planner.quick import run_quick
    link = FakeLink()
    runner, _, _ = make_runner(link)
    assert await run_quick(runner, "bring_cup")
    assert runner.table.held == "cup"
    assert (await put_down(runner, "cup", "plate", "test")).ok
    assert runner.table.held is None and runner.table.on_what("cup") == "plate"
    # the cup is now found on the plate
    j = runner.table.grasp_joints("cup")
    await runner.move_to("cup", "test")
    assert link.lines[-1].split("j=")[1].startswith(scene.joints_str(j))


@pytest.mark.asyncio
async def test_planner_side_reasons_send_nothing() -> None:
    link = FakeLink()
    runner, _, _ = make_runner(link)
    assert (await put_down(runner, "cup", "plate", "test")).unsent      # not holding it
    runner.table.held = "spoon"
    assert (await pick(runner, "cup", "test")).unsent                  # hands full
    assert (await move_to_object(runner, "spoon", "test")).unsent      # already holding it
    assert link.lines == []


# ------------------------------------------------------------------ Claude tools (real gate)

@pytest.mark.asyncio
async def test_claude_names_objects_and_gets_the_table(gate) -> None:
    script = [reply(use("look_at_table")), reply(use("pick", object_id="spoon")),
              reply(use("move_to", target="your_hand", duration_ms=8000)),
              reply(text("Here is the spoon."), stop="end_turn")]
    p, link, client, _ = planner(gate, script)
    await p.say("Bring me the spoon", permissive=False)
    assert "- spoon (Spoon): on the table" in client.requests[0]["messages"][0]["content"]
    listing = json.loads(results_of(client.requests[1])[0]["content"])
    assert [i["id"] for i in listing] == IDS
    res = results_of(client.requests[2])[0]
    assert not res["is_error"] and "holds: spoon" in res["content"]
    assert p.runner.table.held == "spoon"


@pytest.mark.asyncio
async def test_claude_fast_move_to_the_remote_is_refused_and_replanned(gate) -> None:
    """From above the remote (the hand-off height), a fast move down is refused (R-ZONE-02);
    the replanned slower move is allowed."""
    t = Table()
    a, g = t.approach_joints("remote"), t.grasp_joints("remote")
    script = [reply(use("move_to", target="remote", duration_ms=full_speed_ms(a, g))),
              reply(use("move_to", target="remote", duration_ms=scene.move_ms(a, g))),
              reply(text("I am at the remote."), stop="end_turn")]
    p, link, client, _ = planner(gate, script)
    link.arm = list(a)
    await p.say("Get the remote, quickly", permissive=False)
    first = results_of(client.requests[1])[0]
    assert first["is_error"] and '"rule": "R-ZONE-02"' in first["content"]
    assert not results_of(client.requests[2])[0]["is_error"]


@pytest.mark.asyncio
async def test_claude_pick_refused_mid_way_is_an_error_and_holds_nothing(gate) -> None:
    script = [reply(use("pick", object_id="cup")), reply(text("Stopped."), stop="end_turn")]
    p, link, client, _ = planner(gate, script)
    link.arm = [0.0, 30.0, -60.0, 0.0]      # an odd start; the gate decides each step
    real_send = link._send

    async def refuse_grasp(line: str):        # the second MOVE (to the grasp point) is refused
        if line.startswith("MOVE") and sum(l.startswith("MOVE") for l in link.lines) == 1:
            link.lines.append(line)
            return line, Rej(line="REJ", seq=link.seq, rule="R-ZONE-02", msg="too fast near the user", fields={})
        return await real_send(line)
    link._send = refuse_grasp  # type: ignore[method-assign]
    await p.say("Pick up my cup", permissive=False)
    res = results_of(client.requests[1])[0]
    assert res["is_error"] and "Stopped at step 2 of 4" in res["content"]
    assert p.runner.table.held is None


# ------------------------------------------------------------------ mock planner

@pytest.mark.asyncio
@pytest.mark.parametrize("words,held,last", [
    ("Bring me the cup", "cup", "your_hand"),
    ("the spoon", "spoon", "your_hand"),
    ("Bring me the spoon", "spoon", "your_hand"),
])
async def test_mock_brings_objects(words: str, held: str, last: str) -> None:
    link = FakeLink()
    runner, _, chats = make_runner(link)
    await MockPlanner(runner).say(words, permissive=False)
    assert runner.table.held == held
    assert link.lines[-1].split("j=")[1].startswith(scene.joints_str(scene.POSES[last]))


@pytest.mark.asyncio
async def test_mock_puts_the_cup_back_on_the_plate() -> None:
    link = FakeLink()
    runner, _, chats = make_runner(link)
    await MockPlanner(runner).say("put the cup back on the plate", permissive=False)
    assert runner.table.held is None and runner.table.on_what("cup") == "plate"
    assert chats[-1][1] == "The cup is on the plate."


@pytest.mark.asyncio
async def test_mock_remote_is_refused_then_replanned(gate) -> None:
    """D-72: the fast plan is refused by the gate's dry-run at step 2 (R-ZONE-02) before any
    real line is sent; the replanned dry-run is allowed, and only then does the arm move."""
    link = GateLink(gate)
    runner, decisions, chats = make_runner(link)    # type: ignore[arg-type]
    sent_at_refusal: list[int] = []
    real_plan = link.plan

    async def watching_plan(steps):
        sent_at_refusal.append(len(link.lines))
        return await real_plan(steps)
    link.plan = watching_plan                        # type: ignore[method-assign]
    await MockPlanner(runner).say("Pass me the remote", permissive=False)
    said = [t for _, t in chats]
    assert any("would refuse step 2 of 5 (R-ZONE-02" in t and "Nothing moved" in t for t in said), said
    assert any("Planning it again, slower" in t for t in said), said
    assert sent_at_refusal == [0, 0]                 # both dry-runs before any real line
    assert len(link.plans) == 2
    assert [d["verdict"] for d in decisions] == ["OK"] * 5   # no real refusal at all
    assert said[-1] == "Done." and runner.table.held == "remote"


# ------------------------------------------------------------------ generated files

def _limits_h() -> dict[str, float]:
    text_ = (ROOT / "src" / "common" / "limits.h").read_text()
    return {k: float(v) for k, v in
            re.findall(r"#define\s+((?:LIM|GEO)_[A-Z0-9_]+)\s+\(?\s*([-0-9.e]+)[fu]?\s*\)?", text_)}


def test_generated_geometry_matches_limits_h() -> None:
    lim = _limits_h()
    for name in dir(geo):
        if name.startswith(("GEO_", "LIM_")):
            assert getattr(geo, name) == pytest.approx(lim[name]), name


def test_generated_objects_json_matches_objects_yaml() -> None:
    web = json.loads((ROOT / "web" / "src" / "generated" / "objects.json").read_text())
    assert web == [o.as_json() for o in objects.list_objects()]


def test_put_cup_on_plate_lines_are_allowed_by_the_gate(gate) -> None:
    """Every MOVE of pick(cup) then put_down(cup, plate), folds included, at the planner's
    normal durations: validate.c says OK to each."""
    t = Table()
    spot = t.place_spot("cup", "plate")
    s0 = scene.POSES["rest"]
    legs = _with_vias(s0, [t.approach_joints("cup"), t.grasp_joints("cup"), t.approach_joints("cup")])
    legs += _with_vias(legs[-1], [t.approach_joints("cup", spot), t.grasp_joints("cup", spot),
                                  t.approach_joints("cup", spot)])
    cur = s0
    for target in legs:
        out = gate.run([armed(cur), _move(cur, target, scene.move_ms(cur, target))])[1]
        assert out.startswith("OK "), (cur, target, out)
        cur = target


@pytest.mark.asyncio
async def test_a_skill_lets_go_of_a_held_object_before_it_grips() -> None:
    """After 'bring me the spoon' she holds it at the hand-off; pass_the_remote first sends a
    release (a GRIP f=0 line the gate checks), so the remote, not the spoon, ends up held."""
    link = FakeLink()
    runner, _, _ = make_runner(link)
    await MockPlanner(runner).say("Bring me the spoon", permissive=False)
    assert runner.table.held == "spoon"
    n = len(link.lines)
    await MockPlanner(runner).say("Pass me the remote", permissive=False)
    assert link.lines[n].startswith("GRIP") and link.lines[n].endswith("f=0")
    assert runner.table.held == "remote"


@pytest.mark.asyncio
async def test_mock_lets_go_before_fetching_something_else() -> None:
    link = FakeLink()
    runner, _, _ = make_runner(link)
    mock = MockPlanner(runner)
    await mock.say("Bring me the spoon", permissive=False)
    await mock.say("put the cup back on the plate", permissive=False)
    assert runner.table.held is None and runner.table.on_what("cup") == "plate"


# ------------------------------------------------------------------ D-71: move_to folds to cross

@pytest.mark.parametrize("a", list(scene.POSES))
@pytest.mark.parametrize("b", list(scene.POSES))
def test_move_to_between_places_keeps_clear_and_is_allowed(gate, a: str, b: str) -> None:
    """Every place-to-place move_to, folds included, stays 13 cm from her body point and
    every line is allowed by validate.c at the planner's normal durations."""
    if a == b:
        return
    start, target = scene.POSES[a], scene.POSES[b]
    legs = scene.crossing_via(start, target) + [target]
    worst, at = _closest(legs, start)
    assert worst >= scene.PROX_MIN + 0.03, (a, b, at, worst)
    cur = start
    for t in legs:
        out = gate.run([armed(cur), _move(cur, t, scene.move_ms(cur, t))])[1]
        assert out.startswith("OK "), (a, b, out)
        cur = t


@pytest.mark.asyncio
async def test_move_to_plate_from_rest_folds_first() -> None:
    link = FakeLink()
    runner, _, _ = make_runner(link)
    await runner.move_to("plate", "test", t_ms=9000)
    assert len(link.lines) == 3
    assert link.lines[0].split("j=")[1].startswith(scene.joints_str((-90.0, *scene.FOLD)))
    assert link.lines[1].split("j=")[1].startswith(scene.joints_str((45.0, *scene.FOLD)))
    assert link.lines[2].endswith("t=9000")                 # the asked duration: the last move
    link2 = FakeLink()
    runner2, _, _ = make_runner(link2)
    await runner2.move_to("cup", "test")                    # same side: one line, as before
    assert len(link2.lines) == 1
