import math

import pytest

from rcdrift.core.geometry import Vec2
from rcdrift.core.kinematics import (
    angular_velocity,
    central_difference_velocity,
    direction_of_travel,
    drift_angle,
    finite_difference_velocity,
    velocities_from_samples,
)

MS = 1_000_000  # ns per millisecond


def test_finite_difference_velocity() -> None:
    v = finite_difference_velocity(Vec2(0, 0), 0, Vec2(0.3, -0.6), 100 * MS)
    assert v.x == pytest.approx(3.0)
    assert v.y == pytest.approx(-6.0)


def test_velocity_rejects_non_increasing_time() -> None:
    with pytest.raises(ValueError):
        finite_difference_velocity(Vec2(0, 0), 5, Vec2(1, 0), 5)
    with pytest.raises(ValueError):
        finite_difference_velocity(Vec2(0, 0), 10, Vec2(1, 0), 5)


def test_central_difference_exact_for_quadratic_nonuniform() -> None:
    # x(t) = 1 + 2t + 3t^2 -> x'(t) = 2 + 6t; y(t) = -t^2 -> y' = -2t
    def pos(t: float) -> Vec2:
        return Vec2(1 + 2 * t + 3 * t * t, -t * t)

    t0, t1, t2 = 0.100, 0.117, 0.161  # deliberately uneven (dropped-frame-like) spacing
    v = central_difference_velocity(
        pos(t0), round(t0 * 1e9), pos(t1), round(t1 * 1e9), pos(t2), round(t2 * 1e9)
    )
    assert v.x == pytest.approx(2 + 6 * t1, rel=1e-6)
    assert v.y == pytest.approx(-2 * t1, rel=1e-6)


def test_velocities_from_samples_with_dropped_frame() -> None:
    # constant velocity (1.5, 0.5) m/s, 30 fps with frame 3 missing
    ts = [0, 33 * MS, 67 * MS, 133 * MS, 167 * MS]
    ps = [Vec2(1.5 * t / 1e9, 0.5 * t / 1e9) for t in ts]
    vs = velocities_from_samples(ps, ts)
    assert len(vs) == 5
    for v in vs:
        assert v.x == pytest.approx(1.5)
        assert v.y == pytest.approx(0.5)


def test_velocities_from_samples_validates() -> None:
    with pytest.raises(ValueError):
        velocities_from_samples([Vec2(0, 0)], [0])
    with pytest.raises(ValueError):
        velocities_from_samples([Vec2(0, 0), Vec2(1, 0)], [0])


def test_angular_velocity_wraps() -> None:
    # 175 deg -> -175 deg in 0.1 s is +10 deg CCW, not -350 deg
    w = angular_velocity(math.radians(175), 0, math.radians(-175), 100 * MS)
    assert w == pytest.approx(math.radians(100))


def test_direction_of_travel_low_speed_is_undefined() -> None:
    assert direction_of_travel(Vec2(0.0, 0.0)) is None
    assert direction_of_travel(Vec2(0.05, 0.05), min_speed_mps=0.15) is None
    assert direction_of_travel(Vec2(0.0, 2.0)) == pytest.approx(math.pi / 2)


def test_drift_angle_sign_convention() -> None:
    # moving +X, nose rotated 35 deg CCW -> +35 deg
    assert drift_angle(math.radians(35), Vec2(3.0, 0.0)) == pytest.approx(math.radians(35))
    # moving +Y (90 deg), nose at 50 deg -> -40 deg (nose clockwise of travel)
    assert drift_angle(math.radians(50), Vec2(0.0, 2.0)) == pytest.approx(math.radians(-40))
    # across the wrap: travel at 170 deg, nose at -160 deg -> +30 deg
    v = Vec2.from_polar(2.0, math.radians(170))
    assert drift_angle(math.radians(-160), v) == pytest.approx(math.radians(30))


def test_drift_angle_none_when_stationary() -> None:
    assert drift_angle(1.0, Vec2(0.0, 0.0)) is None
