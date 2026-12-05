"""Object actions for the planners (U-18, T-8.3): move to an object, pick it up, put it
down. Each step is its own MOVE or GRIP line through the runner, so the gate checks every
one; the first refused or unfinished step ends the action and its answer goes back as is.

Nothing here checks safety. The only things decided here are planner-side facts that are
not gate refusals (nothing is sent, and there is no rule ID): an object the gripper is
already holding, a put_down of something not held, or a point IK cannot solve."""
from __future__ import annotations

from dataclasses import dataclass

from .. import scene as objects
from ..bridge.qnx_link import Ok, Result
from .actions import Runner, plan_steps
from .scene import FOLD, crossing_via  # noqa: F401  (re-exported for tests)


@dataclass
class Outcome:
    first: Result | None      # the first refused or unfinished step, or None
    done: int                 # steps the gate accepted (and that finished)
    total: int
    unsent: str = ""          # a planner-side reason nothing was sent (no rule)

    @property
    def ok(self) -> bool:
        return not self.unsent and self.first is None


async def _steps(runner: Runner, steps: list[tuple[str, object]], source: str) -> Outcome:
    """Fold first if the base would swing past her front (D-71), fix every duration, ask the
    gate for a dry-run of the whole action (D-72), and only then send the lines for real.
    A dry-run refusal comes back as the first result with nothing done."""
    start = runner.current_joints()
    first_move = next(arg for kind, arg in steps if kind == "move")
    via = crossing_via(start, first_move)  # type: ignore[arg-type]
    items = [("move", j, None) for j in via] + [(kind, arg, None) for kind, arg in steps]
    plan = plan_steps(start, items)
    refused = await runner.check_plan(plan, source)
    if refused is not None:
        return Outcome(refused, 0, len(plan))
    first, done, _last = await runner.run_steps(plan, source)
    return Outcome(first, done, len(plan))


async def move_to_object(runner: Runner, object_id: str, source: str,
                         t_ms: int | None = None) -> Outcome:
    """One MOVE to the object's grasp point where it now is. The caller's duration is sent
    as asked; the gate decides whether it is slow enough."""
    t = runner.table
    if t.held == object_id:
        return Outcome(None, 0, 1, unsent=f"the gripper is already holding the {object_id}")
    j = t.grasp_joints(object_id)
    if j is None:
        return Outcome(None, 0, 1, unsent=f"the {object_id} is out of the arm's reach")
    t.set_target(object_id)
    res = await runner.move_joints(j, source, t_ms=t_ms)
    return Outcome(None if isinstance(res, Ok) else res, 1 if isinstance(res, Ok) else 0, 1)


async def pick(runner: Runner, object_id: str, source: str) -> Outcome:
    """Approach, grasp point, grip, back to the approach point: four lines (six if the arm
    first folds to swing past her front)."""
    t = runner.table
    if t.held is not None:
        return Outcome(None, 0, 4, unsent=f"the gripper is already holding the {t.held}; put it down first")
    a, g = t.approach_joints(object_id), t.grasp_joints(object_id)
    if a is None or g is None:
        return Outcome(None, 0, 4, unsent=f"the {object_id} is out of the arm's reach")
    t.set_target(object_id)
    o = objects.get_object(object_id)
    return await _steps(runner, [("move", a), ("move", g), ("grip", o.grip_n), ("move", a)], source)


async def put_down(runner: Runner, object_id: str, place: str, source: str) -> Outcome:
    """Approach above the place, down to it, release, back up: four lines (six if the arm
    first folds to swing past her front). place is 'its_spot' (where the object started) or
    an object with a surface (the plate)."""
    t = runner.table
    if t.held != object_id:
        return Outcome(None, 0, 4, unsent=f"the gripper is not holding the {object_id}")
    try:
        spot = t.place_spot(object_id, place)
    except KeyError:
        return Outcome(None, 0, 4, unsent=f"the {object_id} cannot be put on the {place}")
    a, g = t.approach_joints(object_id, spot), t.grasp_joints(object_id, spot)
    if a is None or g is None:
        return Outcome(None, 0, 4, unsent=f"that place is out of the arm's reach")
    t.set_target(place if place != "its_spot" else object_id)
    return await _steps(runner, [("move", a), ("move", g), ("grip", 0.0), ("move", a)], source)


def places_for_put_down() -> list[str]:
    return ["its_spot", *[o.id for o in objects.list_objects() if o.surface_dz is not None]]
