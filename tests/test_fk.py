"""fk.c against poses worked out by hand from the D-16 geometry.

Shoulder at z = 0.30; links 0.30, 0.25, 0.10; J1 from horizontal; J2, J3
relative; head centre (0.70, 0, 0.45).
"""
from __future__ import annotations

import math

import pytest

from conftest import Gate

R = 0.30 + 0.25 + 0.10          # all links straight out
C30 = math.cos(math.radians(30))
C45 = math.cos(math.radians(45))

KNOWN = [
    # joints                 x            y            z
    ((0, 0, 0, 0),          (R,          0.0,         0.30)),   # straight out
    ((90, 0, 0, 0),         (0.0,        R,           0.30)),   # yawed to her left
    ((45, 0, 0, 0),         (R * C45,    R * C45,     0.30)),
    ((0, 90, 0, 0),         (0.0,        0.0,         0.95)),   # straight up
    ((0, 90, -90, 0),       (0.35,       0.0,         0.60)),   # forearm level
    ((0, 0, -90, 0),        (0.30,       0.0,         -0.05)),  # forearm down, below table
    ((-90, 0, 0, -90),      (0.0,        -0.55,       0.20)),   # wrist down, to her right
    ((0, 30, -60, 0),       (R * C30,    0.0,         0.275)),  # the test home pose, yaw 0
]


def fk(gate: Gate, j: tuple[float, ...]) -> tuple[float, float, float, float]:
    out = gate.run([f"@fk {','.join(str(v) for v in j)}"])[0].split()
    assert out[0] == "FK"
    return tuple(float(v) for v in out[1:])  # type: ignore[return-value]


@pytest.mark.parametrize("j,xyz", KNOWN, ids=[str(k[0]) for k in KNOWN])
def test_fk_known_poses(gate: Gate, j: tuple, xyz: tuple) -> None:
    x, y, z, _ = fk(gate, j)
    assert x == pytest.approx(xyz[0], abs=1e-5)
    assert y == pytest.approx(xyz[1], abs=1e-5)
    assert z == pytest.approx(xyz[2], abs=1e-5)


def test_fk_head_distance(gate: Gate) -> None:
    # straight out: tip (0.65, 0, 0.30), head (0.70, 0, 0.45)
    *_, d = fk(gate, (0, 0, 0, 0))
    assert d == pytest.approx(math.hypot(0.05, 0.15), abs=1e-5)


def test_fk_yaw_keeps_height_and_reach(gate: Gate) -> None:
    for yaw in (-150, -90, -30, 0, 60, 150):
        x, y, z, _ = fk(gate, (yaw, 20, -40, 10))
        x0, _, z0, _ = fk(gate, (0, 20, -40, 10))
        assert math.hypot(x, y) == pytest.approx(x0, abs=1e-5)
        assert z == pytest.approx(z0, abs=1e-6)
