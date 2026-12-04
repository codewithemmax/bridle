"""Four everyday skills as planner tools (T-8.1, U-17). Each is a short list of waypoints;
every waypoint is its own MOVE or GRIP line through the same runner as every other command,
so the gate checks each one. The first refused or unfinished waypoint ends the skill and its
answer goes back to the planner. Nothing here checks safety: that is the gate's job.

Positions are in the arm's base frame (metres: x toward her, y to her left, z up from the
table top), solved with ik.py at import. PLACEHOLDER positions (no scene objects yet,
upgrade 2): the remote, the page and the wipe patch are fixed spots chosen reachable, in
front of the table, away from her head sphere and the near-you zone."""
from __future__ import annotations

from dataclasses import dataclass

from . import ik, scene
from .actions import Runner
from ..bridge.qnx_link import Ok, Result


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


SKILLS: dict[str, tuple[str, list[Waypoint]]] = {
    # Pour: pick up her cup, hold it over the plate side, tilt the wrist to pour, tilt back,
    # and put the cup down where it was. No jug or glass yet (upgrade 2). The pour spot keeps
    # the elbow folded (J2 -110) so the swing from the cup passes about 19 cm from her body
    # point; with the elbow open (J2 -90) it passed 9.6 cm away and R-PROX-01 stopped it live.
    "pour": ("Pouring from your cup over the plate side.", [
        joints(scene.POSES["cup"], "at her cup"),
        grip(scene.GRIP_CUP_N, "hold the cup"),
        joints((30.0, 40.0, -110.0, -10.0), "PLACEHOLDER pour spot: cup held over the plate side, elbow folded"),
        joints((30.0, 40.0, -110.0, -80.0), "tilt the wrist to pour (J3 -80, limit -90)"),
        joints((30.0, 40.0, -110.0, -10.0), "tilt back"),
        joints(scene.POSES["cup"], "put the cup back on its spot"),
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
    # Pass the remote: pick it up from its spot and bring it to her hand, still held. The
    # base swings past her side, so the arm first goes up and over (the via pose); a straight
    # swing from rest passed 6.3 cm from her body point and R-PROX-01 stopped it live.
    "pass_the_remote": ("Bringing you the remote.", [
        joints((30.0, 95.0, -55.0, 20.0), "up and over: arm raised to swing past her side"),
        at(0.20, 0.38, 0.12, -90, "PLACEHOLDER above the remote, to her left"),
        at(0.20, 0.38, 0.05, -90, "down to the remote"),
        grip(6.0, "hold the remote"),
        at(0.20, 0.38, 0.12, -90, "lift it"),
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


async def run_skill(runner: Runner, name: str, source: str) -> tuple[Result | None, int]:
    """Run a skill's waypoints in order. Returns (the first non-OK result, or None if every
    step was accepted and finished, number of steps accepted)."""
    _, steps = SKILLS[name]
    done = 0
    for wp in steps:
        if wp.kind == "move":
            assert wp.joints is not None
            res = await runner.move_joints(wp.joints, source)
        else:
            res = await runner.grip(wp.force_n, source)
        if not isinstance(res, Ok):
            return res, done
        done += 1
    return None, done


async def move_gripper(runner: Runner, x: float, y: float, z: float, t_ms: int | None,
                       source: str) -> tuple[Result | None, str]:
    """Free target (T-8.1). IK picks the joints; if there are none, nothing is sent and the
    plain reason comes back (no rule ID: it is not a gate refusal). Otherwise one MOVE goes
    through the runner like every other command, and the gate decides."""
    j, why = ik.reach(x, y, z)
    if j is None:
        return None, why
    return await runner.move_joints(tuple(round(v, 1) for v in j), source, t_ms=t_ms), ""  # type: ignore[arg-type]
