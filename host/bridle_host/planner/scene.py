"""Scene poses and move timing for the planner (D-16, D-39, D-40).

The FK here mirrors src/common/fk.c only to pick move durations and draw; the gate never
trusts it and recomputes everything in C.
"""
from __future__ import annotations

import math

# Geometry (D-16): base on the table top, x toward her, z up. Keep in step with limits.h.
SHOULDER_Z, L1, L2, L3 = 0.30, 0.30, 0.25, 0.10
HEAD = (0.70, 0.00, 0.45)
HEAD_R, NEAR_R, TABLE_Z = 0.20, 0.45, 0.02
BODY = (0.55, 0.00, 0.20)      # her body point for the simulated distance sensor (GEO_BODY_*)
PROX_MIN = 0.10                # R-PROX-01 stops a move closer than this (LIM_PROX_MIN_CM)
VEL_MAX_DPS, VEL_NEAR_DPS = 45.0, 15.0
SAMPLES = 16
MARGIN = 1.2          # move time = fastest allowed + 20% (D-40)
MIN_MOVE_MS = 300

Joints = tuple[float, float, float, float]

# D-39. your_hand: tip (0.284, -0.164, 0.327), 0.4635 m from her head, every joint at least
# 10 degrees inside its limits; paths to and from cup and rest clear the head and table.
POSES: dict[str, Joints] = {
    "rest": (-90.0, 30.0, -60.0, 0.0),
    "cup": (-45.0, 20.0, -80.0, -20.0),
    "plate": (45.0, 20.0, -80.0, -20.0),
    "your_hand": (-30.0, 70.0, -110.0, -30.0),
}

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


def joints_str(j: Joints) -> str:
    return ",".join(f"{v:.1f}" for v in j)
