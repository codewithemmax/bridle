"""Four everyday skills as planner tools (T-8.1, U-17). Each is a short list of waypoints;
every waypoint is its own MOVE or GRIP line through the same runner as every other command,
so the gate checks each one. The first refused or unfinished waypoint ends the skill and its
answer goes back to the planner. Nothing here checks safety: that is the gate's job.

Positions are in the arm's base frame (metres: x toward her, y to her left, z up from the
table top), solved with ik.py at import. pass_the_remote and pour use the objects in
scene/objects.yaml (U-18, D-68): the remote, the jug and her cup, at their starting spots.
wipe and turn_the_page are still PLACEHOLDER spots (no wipe patch or book object): fixed
points chosen reachable, away from her head sphere and the near-you zone."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Awaitable, Callable

from .. import scene as objects
from . import ik, scene
from .actions import Runner, plan_steps
from ..bridge.qnx_link import Ok, PlanRej, Rej, Result


@dataclass(frozen=True)
class Waypoint:
    kind: str                          # "move" or "grip"
    note: str                          # what this step is, in plain words
    joints: scene.Joints | None = None
    force_n: float = 0.0


def at(x: float, y: float, z: float, pitch: float, note: str) -> Waypoint:
    j = ik.solve(x, y, z, pitch)
    if j is None:
        raise ValueError(f"skill waypoint {note!r} at ({x}, {y}, {z}) pitch {pitch} is unreachable")
    return Waypoint("move", note, joints=tuple(round(v, 1) for v in j))  # type: ignore[arg-type]


def joints(j: scene.Joints, note: str) -> Waypoint:
    return Waypoint("move", note, joints=j)


def grip(force_n: float, note: str) -> Waypoint:
    return Waypoint("grip", note, force_n=force_n)


def at_object(object_id: str, where: str, note: str) -> Waypoint:
    """The grasp or approach point of an object at its starting spot (objects.yaml)."""
    o = objects.get_object(object_id)
    p = o.grasp_point() if where == "grasp" else o.approach_point()
    return at(*p, o.pitch, note)


_CUP = objects.get_object("cup").pos
_POUR = at(_CUP[0] - 0.04, _CUP[1], 0.22, -40, "pour pose: the jug held just behind her cup")
assert _POUR.joints is not None
_TILT = joints((*_POUR.joints[:3], round(_POUR.joints[3] - 60.0, 1)),  # type: ignore[arg-type]
               "tilt the wrist 60 degrees to pour")


SKILLS: dict[str, tuple[str, list[Waypoint]]] = {
    # Pour (D-68): take the jug by its handle, hold it just behind her cup, tilt to pour,
    # and put the jug back on its spot (the wrist levels on the way back). Jug and cup are
    # both on her right, so the arm never swings past her. Six steps, the most allowed.
    "pour": ("Pouring you some water from the jug.", [
        at_object("jug", "grasp", "at the jug's handle"),
        grip(objects.get_object("jug").grip_n, "hold the jug"),
        _POUR,
        _TILT,
        at_object("jug", "grasp", "jug back on its spot"),
        grip(0.0, "let go of the jug"),
    ]),
    # Wipe: three passes over a flat patch of table to her right, pointing down.
    "wipe": ("Wiping the table to your right.", [
        at(0.28, -0.38, 0.12, -90, "PLACEHOLDER above the wipe patch"),
        at(0.22, -0.38, 0.06, -75, "near end of the patch, just above the table"),
        at(0.34, -0.38, 0.06, -75, "far end: first pass"),
        at(0.22, -0.38, 0.06, -75, "back: second pass"),
        at(0.34, -0.38, 0.06, -75, "far end: third pass"),
        at(0.28, -0.38, 0.12, -90, "lift off the table"),
    ]),
    # Pass the remote (U-18): from its holder by her right hand (objects.yaml) to her hand,
    # still held. Its grasp point is inside the near-you zone, so the move in is slow.
    "pass_the_remote": ("Bringing you the remote.", [
        at_object("remote", "approach", "beside the remote, on the arm's side"),
        at_object("remote", "grasp", "at the remote"),
        grip(objects.get_object("remote").grip_n, "hold the remote"),
        at_object("remote", "approach", "lift it out of the holder"),
        joints(scene.POSES["your_hand"], "to her hand"),
    ]),
    # Turn the page: a short lift of the page edge, a slide across, a release at the table.
    "turn_the_page": ("Turning the page.", [
        at(0.26, 0.12, 0.10, -90, "PLACEHOLDER above the page edge"),
        at(0.26, 0.12, 0.045, -90, "down to the page edge"),
        grip(2.0, "pinch the page"),
        at(0.26, -0.06, 0.10, -90, "lift and slide the page across"),
        at(0.26, -0.06, 0.045, -90, "lay it down on the table"),
        grip(0.0, "let go of the page"),
    ]),
}

SKILL_NAMES = tuple(SKILLS)
SKILL_TARGET = {"pour": "jug", "pass_the_remote": "remote"}   # the object a skill heads for

ReplanCb = Callable[[Rej], Awaitable[None]]


def full_speed_ms(start: scene.Joints, target: scene.Joints) -> int:
    """A duration at the joint speed limit (plus the usual 20%), ignoring the near-you cap:
    what a hurried planner would ask for. The gate decides whether it is allowed."""
    delta = max(abs(b - a) for a, b in zip(start, target))
    return max(scene.MIN_MOVE_MS, math.ceil(delta / scene.VEL_MAX_DPS * 1000.0 * scene.MARGIN))


async def run_skill(runner: Runner, name: str, source: str, fast_first: frozenset[int] = frozenset(),
                    on_replan: ReplanCb | None = None) -> tuple[Result | None, int]:
    """Run a skill's waypoints in order. Returns (the first non-OK result, or None if every
    step was accepted and finished, number of waypoints accepted).

    D-72: the whole skill is dry-run first, with every duration fixed; if the gate would
    refuse a step, nothing is sent for real and that refusal (a PlanRej) is returned.

    fast_first: waypoint indexes first asked at full speed (the mock's remote trap). If the
    dry-run refuses one with R-ZONE-02 (too fast near her), on_replan is told and the skill
    is planned again once at normal durations, before the arm has moved."""
    _, waypoints = SKILLS[name]
    runner.table.set_target(SKILL_TARGET.get(name))
    start = runner.current_joints()
    # A skill that grips something first lets go of what the gripper holds (she has taken
    # it at the hand-off). The release is a GRIP line like any other: the gate decides.
    pre: list[tuple[str, object, int | None]] = []
    if runner.table.held is not None and any(w.kind == "grip" and w.force_n > 0 for w in waypoints):
        pre = [("grip", 0.0, None)]

    def items(fast: frozenset[int]) -> list[tuple[str, object, int | None]]:
        out: list[tuple[str, object, int | None]] = list(pre)
        prev = start
        for i, wp in enumerate(waypoints):
            if wp.kind == "move":
                assert wp.joints is not None
                out.append(("move", wp.joints, full_speed_ms(prev, wp.joints) if i in fast else None))
                prev = wp.joints
            else:
                out.append(("grip", wp.force_n, None))
        return out

    plan = plan_steps(start, items(fast_first))
    refused = await runner.check_plan(plan, source)
    if fast_first and isinstance(refused, PlanRej) and refused.rule == "R-ZONE-02":
        if on_replan is not None:
            await on_replan(refused)
        plan = plan_steps(start, items(frozenset()))
        refused = await runner.check_plan(plan, source)
    if refused is not None:
        return refused, 0
    first, done, _last = await runner.run_steps(plan, source)
    return first, max(0, done - len(pre))


async def move_gripper(runner: Runner, x: float, y: float, z: float, t_ms: int | None,
                       source: str) -> tuple[Result | None, str]:
    """Free target (T-8.1). IK picks the joints; if there are none, nothing is sent and the
    plain reason comes back (no rule ID: it is not a gate refusal). Otherwise one MOVE goes
    through the runner like every other command, and the gate decides."""
    j, why = ik.reach(x, y, z)
    if j is None:
        return None, why
    return await runner.move_joints(tuple(round(v, 1) for v in j), source, t_ms=t_ms), ""  # type: ignore[arg-type]
