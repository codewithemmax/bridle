"""IK round trips: solve(fk(j)) == j for the scene poses and a sweep of reachable poses,
and every IK answer accepted by validate.c's limits."""
from __future__ import annotations

import itertools

import pytest

from bridle_host.planner import ik, scene


@pytest.mark.parametrize("name", list(scene.POSES))
def test_ik_reproduces_every_scene_pose(name: str) -> None:
    j = scene.POSES[name]
    x, y, z = scene.fk(j)
    got = ik.solve(x, y, z, ik.pitch_of(j))
    assert got is not None
    assert got == pytest.approx(j, abs=1e-6)


def test_ik_round_trip_over_a_sweep() -> None:
    checked = 0
    for j0, j1, j2, j3 in itertools.product((-120, -45, 0, 60, 140), (5, 40, 90),
                                            (-110, -60, -15), (-60, 0, 45)):
        j = (float(j0), float(j1), float(j2), float(j3))
        x, y, z = scene.fk(j)
        got = ik.solve(x, y, z, ik.pitch_of(j))
        assert got is not None, j
        assert scene.fk(got) == pytest.approx((x, y, z), abs=1e-9)
        assert got == pytest.approx(j, abs=1e-6)   # unique on the elbow-down branch
        checked += 1
    assert checked == 135


@pytest.mark.parametrize("point", [(2.0, 0.0, 0.3),       # far beyond reach
                                   (0.0, 0.0, 2.0),
                                   (0.30, 0.0, 0.95)])    # reachable only straight up, pitch wrong
def test_ik_refuses_what_it_cannot_reach(point: tuple[float, float, float]) -> None:
    assert ik.solve(*point, pitch_deg=-30.0) is None


def test_ik_refuses_answers_outside_joint_limits() -> None:
    # straight up needs J1 = 90 and pitch 90, but a pitch of 180 would need J3 = 90 + ...
    assert ik.solve(0.0, 0.0, 0.95, pitch_deg=180.0) is None
    for v in (ik.solve(*scene.fk(scene.POSES["cup"]), pitch_deg=-80.0),):
        assert v is None or ik.within_limits(v)
