"""Scene poses and move timing for the planner (D-16, D-39, D-40).

The FK here mirrors src/common/fk.c only to pick move durations and draw; the gate never
trusts it and recomputes everything in C.
"""
from __future__ import annotations

import math

from ..generated import geometry as geo

# Geometry (D-16): base on the table top, x toward her, z up. From limits.h through the
# generated module (D-67): never copied by hand.
SHOULDER_Z, L1, L2, L3 = geo.GEO_SHOULDER_Z, geo.GEO_L1, geo.GEO_L2, geo.GEO_L3
HEAD = (geo.GEO_HEAD_X, geo.GEO_HEAD_Y, geo.GEO_HEAD_Z)
HEAD_R, NEAR_R, TABLE_Z = geo.GEO_HEAD_R, geo.GEO_NEAR_R, geo.GEO_TABLE_Z
BODY = (geo.GEO_BODY_X, geo.GEO_BODY_Y, geo.GEO_BODY_Z)   # her body point (distance sensor)
PROX_MIN = geo.LIM_PROX_MIN_CM / 100.0                    # R-PROX-01 distance, metres
VEL_MAX_DPS, VEL_NEAR_DPS = geo.LIM_VEL_MAX_DPS, geo.LIM_VEL_NEAR_DPS
SAMPLES = geo.GEO_PATH_SAMPLES
MARGIN = 1.2          # move time = fastest allowed + 20% (D-40)
MIN_MOVE_MS = 300

Joints = tuple[float, float, float, float]

# D-39. your_hand: tip (0.284, -0.164, 0.327), 0.4635 m from her head, every joint at least
# 10 degrees inside its limits; paths to and from cup and rest clear the head and table.
# cup and plate are the grasp poses of those objects in scene/objects.yaml (U-18), filled in
# at the end of this module; they are placed so the joints stay (-45, 20, -80, -20) and
# (45, 20, -80, -20), the D-39 poses.
POSES: dict[str, Joints] = {
    "rest": (-90.0, 30.0, -60.0, 0.0),
    "your_hand": (-30.0, 70.0, -110.0, -30.0),
}
PLACE_ORDER = ("rest", "cup", "plate", "your_hand")

GRIP_CUP_N = 8.0


def fk(j: Joints) -> tuple[float, float, float]:
    yaw = math.radians(j[0])
    a1 = math.radians(j[1])
    a2 = a1 + math.radians(j[2])
    a3 = a2 + math.radians(j[3])
    r = L1 * math.cos(a1) + L2 * math.cos(a2) + L3 * math.cos(a3)
    z = SHOULDER_Z + L1 * math.sin(a1) + L2 * math.sin(a2) + L3 * math.sin(a3)
    return (r * math.cos(yaw), r * math.sin(yaw), z)


def head_dist(p: tuple[float, float, float]) -> float:
    return math.dist(p, HEAD)


def samples(start: Joints, target: Joints) -> list[tuple[float, float, float]]:
    """Tip at k/16 of the joint-space line, k = 1..16, as the gate samples it."""
    return [fk(tuple(a + (b - a) * k / SAMPLES for a, b in zip(start, target)))  # type: ignore[arg-type]
            for k in range(1, SAMPLES + 1)]


def enters_near_zone(start: Joints, target: Joints) -> bool:
    return any(head_dist(p) < NEAR_R for p in samples(start, target))


def move_ms(start: Joints, target: Joints) -> int:
    """Fastest the gate's speed rules allow for this move, plus 20% (D-40)."""
    delta = max(abs(b - a) for a, b in zip(start, target))
    dps = VEL_NEAR_DPS if enters_near_zone(start, target) else VEL_MAX_DPS
    return max(MIN_MOVE_MS, math.ceil(delta / dps * 1000.0 * MARGIN))


# The arm folded in (shoulder 70, elbow -110, wrist -20): a swing of the base past her
# front in this shape stays well clear of her body point (T-8.2 found a straight swing
# with the arm out passes within 10 cm, and R-PROX-01 stops it). Path planning only: the
# gate still checks every line.
FOLD = (70.0, -110.0, -20.0)


def crossing_via(start: Joints, target: Joints) -> list[Joints]:
    """Two folded waypoints when the base swings from one side of her to the other (D-71)."""
    if start[0] * target[0] >= 0.0:
        return []
    return [(start[0], *FOLD), (target[0], *FOLD)]  # type: ignore[list-item]


def joints_str(j: Joints) -> str:
    return ",".join(f"{v:.1f}" for v in j)


def _object_places() -> None:
    """cup and plate from the objects (U-18)."""
    from .. import scene as objects  # noqa: PLC0415
    from . import ik  # noqa: PLC0415  (ik needs only the generated geometry, no cycle)
    for name in ("cup", "plate"):
        o = objects.get_object(name)
        j = ik.solve(*o.grasp_point(), o.pitch)
        if j is None:
            raise RuntimeError(f"objects.yaml: the {name} grasp point is unreachable")
        POSES[name] = tuple(round(v, 1) for v in j)  # type: ignore[assignment]
    order = {n: i for i, n in enumerate(PLACE_ORDER)}
    for name in sorted(POSES, key=lambda n: order.get(n, 99)):
        POSES[name] = POSES.pop(name)


_object_places()
