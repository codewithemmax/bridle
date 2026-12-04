"""What is on the simulated table, and what the gripper holds (U-18, T-8.3).

Simulation only: there is no contact physics and no sensor for objects. The host keeps this
state from the gate's own answers:
- An object counts as held when the gate accepts a GRIP with force above zero while the
  arm's last accepted MOVE finished at that object's grasp point (within GRASP_TOL_M).
- It is released when the gate accepts a release (GRIP f=0). It then rests where the
  gripper let go of it: the gripper tip minus its grasp offset.
- A move that was accepted but did not finish, a STOP or an emergency stop leaves the arm
  somewhere unknown, so no grasp can follow until a move finishes again.
The browser draws this state and never decides it; the gate never sees it."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

from .. import scene as objects
from . import ik, scene

GRASP_TOL_M = 0.01     # the tip must be within 1 cm of the grasp point
ON_SURFACE_TOL_M = 0.01

ChangeCb = Callable[[], None]


@dataclass
class Table:
    spots: dict[str, objects.P3] = field(default_factory=lambda: {o.id: o.pos for o in objects.list_objects()})
    held: str | None = None
    target: str | None = None            # the object the current plan is heading for
    scene_id: str | None = None          # a test scene's notes (D-70), only while it runs
    last_end: scene.Joints | None = None  # where the last accepted MOVE finished, if it did
    on_change: ChangeCb | None = None

    # ---------------------------------------------------------------- queries

    def spot(self, object_id: str) -> objects.P3:
        return self.spots[object_id]

    def grasp_joints(self, object_id: str, at: objects.P3 | None = None) -> scene.Joints | None:
        o = objects.get_object(object_id)
        j = ik.solve(*o.grasp_point(at or self.spots[object_id]), o.pitch)
        return None if j is None else tuple(round(v, 1) for v in j)  # type: ignore[return-value]

    def approach_joints(self, object_id: str, at: objects.P3 | None = None) -> scene.Joints | None:
        o = objects.get_object(object_id)
        j = ik.solve(*o.approach_point(at or self.spots[object_id]), o.pitch)
        return None if j is None else tuple(round(v, 1) for v in j)  # type: ignore[return-value]

    def place_spot(self, object_id: str, place: str) -> objects.P3:
        """Where object_id would rest if put down at place: 'its_spot' (where it started) or
        on top of an object that has a surface (the plate)."""
        if place == "its_spot":
            return objects.get_object(object_id).pos
        base = objects.get_object(place)
        if base.surface_dz is None or place == object_id:
            raise KeyError(place)
        x, y, z = self.spots[place]
        return (x, y, z + base.surface_dz)

    def notes(self) -> dict[str, str]:
        extra = objects.scene_notes(self.scene_id)
        return {o.id: extra.get(o.id, o.note) for o in objects.list_objects()}

    def on_what(self, object_id: str) -> str | None:
        """The object this one rests on, if any (for the table list)."""
        x, y, z = self.spots[object_id]
        for o in objects.list_objects():
            if o.id == object_id or o.surface_dz is None:
                continue
            bx, by, bz = self.spots[o.id]
            if math.hypot(x - bx, y - by) < 0.05 and abs(z - (bz + o.surface_dz)) < ON_SURFACE_TOL_M:
                return o.id
        return None

    def listing(self) -> list[dict[str, Any]]:
        """look_at_table: what the planner is told is on the table."""
        notes = self.notes()
        out = []
        for o in objects.list_objects():
            x, y, z = self.spots[o.id]
            item: dict[str, Any] = {"id": o.id, "label": o.label, "held": self.held == o.id,
                                    "position_m": [round(x, 3), round(y, 3), round(z, 3)]}
            on = self.on_what(o.id)
            if on:
                item["on"] = on
            if notes[o.id]:
                item["note"] = notes[o.id]
            out.append(item)
        return out

    def frame(self) -> dict[str, Any]:
        """The browser's copy: where each object is, what is held, the current target."""
        return {"t": "objects", "held": self.held, "target": self.target,
                "spots": {k: [round(v, 4) for v in p] for k, p in self.spots.items()}}

    # ---------------------------------------------------------------- gate answers

    def _changed(self) -> None:
        if self.on_change is not None:
            self.on_change()

    def move_finished(self, target: scene.Joints) -> None:
        self.last_end = target
        if self.held is not None:
            self._carry(target)

    def arm_lost(self) -> None:
        """An accepted move that did not finish, a STOP or an emergency stop."""
        self.last_end = None

    def grip_accepted(self, force_n: float) -> None:
        if force_n <= 0.0:
            if self.held is not None:
                self.held = None
                self._changed()
            return
        if self.held is not None or self.last_end is None:
            return
        tip = scene.fk(self.last_end)
        for o in objects.list_objects():
            if math.dist(tip, o.grasp_point(self.spots[o.id])) <= GRASP_TOL_M:
                self.held = o.id
                self._changed()
                return

    def _carry(self, j: scene.Joints) -> None:
        """A held object moves with the gripper: tip minus its grasp offset."""
        assert self.held is not None
        o = objects.get_object(self.held)
        t = scene.fk(j)
        self.spots[self.held] = (t[0] - o.grasp[0], t[1] - o.grasp[1], t[2] - o.grasp[2])
        self._changed()

    def set_target(self, object_id: str | None) -> None:
        if object_id != self.target:
            self.target = object_id
            self._changed()
