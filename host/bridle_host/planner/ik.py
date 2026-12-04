"""Inverse kinematics for the planner (context/2 section 9). Analytic: base yaw from x and
y, then the two-link solution for shoulder and elbow at the wrist point, with the tool
pitch chosen by the caller. The gate never trusts this; it recomputes FK in C."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

from ..generated import geometry as geo

if TYPE_CHECKING:   # types only: scene.py imports this module to solve the object poses (U-18)
    from . import scene

LIMITS = ((-150.0, 150.0), (0.0, 110.0), (-120.0, 0.0), (-90.0, 90.0))


def within_limits(j: scene.Joints, margin: float = 0.0) -> bool:
    return all(lo + margin <= v <= hi - margin for v, (lo, hi) in zip(j, LIMITS))


def solve(x: float, y: float, z: float, pitch_deg: float) -> scene.Joints | None:
    """Joints that put the gripper tip at (x, y, z) with the last link at pitch_deg
    (0 = level, negative = pointing down). Elbow-down branch, as the arm is built.
    None if the point is out of reach or the answer breaks a joint limit."""
    yaw = math.degrees(math.atan2(y, x))
    r = math.hypot(x, y)
    phi = math.radians(pitch_deg)
    rw = r - geo.GEO_L3 * math.cos(phi)                  # wrist point in the arm's plane
    zw = z - geo.GEO_SHOULDER_Z - geo.GEO_L3 * math.sin(phi)
    d2 = rw * rw + zw * zw
    c2 = (d2 - geo.GEO_L1 ** 2 - geo.GEO_L2 ** 2) / (2 * geo.GEO_L1 * geo.GEO_L2)
    if not -1.0 <= c2 <= 1.0:
        return None
    j2 = -math.acos(c2)                                # elbow bends down (J2 <= 0)
    j1 = math.atan2(zw, rw) - math.atan2(geo.GEO_L2 * math.sin(j2), geo.GEO_L1 + geo.GEO_L2 * math.cos(j2))
    j3 = phi - j1 - j2
    joints = (yaw, math.degrees(j1), math.degrees(j2), math.degrees(j3))
    return joints if within_limits(joints) else None


def pitch_of(j: scene.Joints) -> float:
    """Tool pitch (degrees from level) of a pose: J1 + J2 + J3."""
    return j[1] + j[2] + j[3]


PITCHES = (0.0, -30.0, -60.0, -90.0, 30.0)


def reach(x: float, y: float, z: float, pitch_deg: float | None = None) -> tuple[scene.Joints | None, str]:
    """Joints for the gripper tip at (x, y, z), trying a level wrist first and then pointing
    down, or only pitch_deg if given. Returns (joints, "") or (None, a plain reason). An
    unreachable point is not a gate refusal: nothing is sent, and there is no rule ID."""
    pitches = (pitch_deg,) if pitch_deg is not None else PITCHES
    near_miss = False
    for p in pitches:
        j = solve(x, y, z, p)
        if j is not None:
            return j, ""
        # out of reach, or reachable only past a joint limit?
        r = math.hypot(x, y) - geo.GEO_L3 * math.cos(math.radians(p))
        zw = z - geo.GEO_SHOULDER_Z - geo.GEO_L3 * math.sin(math.radians(p))
        if math.hypot(r, zw) <= geo.GEO_L1 + geo.GEO_L2:
            near_miss = True
    span = math.dist((0.0, 0.0, geo.GEO_SHOULDER_Z), (x, y, z))
    if near_miss:
        return None, (f"the arm can reach ({x:.2f}, {y:.2f}, {z:.2f}) m only by bending a joint "
                      "past its limit")
    return None, (f"({x:.2f}, {y:.2f}, {z:.2f}) m is {span:.2f} m from the shoulder; the arm "
                  f"reaches about {geo.GEO_L1 + geo.GEO_L2 + geo.GEO_L3:.2f} m")
