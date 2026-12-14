import math

import pytest

from rcdrift.core.footprint import ReferencePoint, VehicleGeometry, footprint_from_reference
from rcdrift.core.geometry import Vec2


def approx_vec(v: Vec2, x: float, y: float) -> None:
    assert v.x == pytest.approx(x, abs=1e-12)
    assert v.y == pytest.approx(y, abs=1e-12)


def test_dimension_consistency_enforced() -> None:
    VehicleGeometry(0.44, 0.19, 0.257, 0.095, 0.088, 0.17)
    with pytest.raises(ValueError, match="overhang"):
        VehicleGeometry(0.44, 0.19, 0.257, 0.095, 0.090, 0.17)
    with pytest.raises(ValueError):
        VehicleGeometry(0.44, 0.19, 0.257, 0.095, 0.088, 0.25)  # axle track > width
    with pytest.raises(ValueError):
        VehicleGeometry(0.44, -0.19, 0.257, 0.095, 0.088, 0.17)


def test_body_points() -> None:
    g = VehicleGeometry.rc_drift_1_10()
    assert g.front_axle_x == pytest.approx(0.22 - 0.095)
    assert g.rear_axle_x == pytest.approx(-0.22 + 0.088)
    assert g.front_axle_x - g.rear_axle_x == pytest.approx(g.wheelbase_m)


def test_world_points_rotated_90() -> None:
    g = VehicleGeometry.rc_drift_1_10()
    fp = footprint_from_reference(g, Vec2(1.0, 2.0), math.pi / 2)
    approx_vec(fp.points["front_bumper"], 1.0, 2.22)
    approx_vec(fp.points["rear_bumper"], 1.0, 1.78)
    # body (0.125, +0.085) rotated +90 deg -> (-0.085, 0.125)
    approx_vec(fp.points["tire_front_left"], 1.0 - 0.085, 2.0 + 0.125)
    approx_vec(fp.points["tire_rear_right"], 1.0 + 0.085, 2.0 - 0.132)
    fl, fr, rr, rl = fp.corners
    approx_vec(fl, 1.0 - 0.095, 2.22)
    approx_vec(fr, 1.0 + 0.095, 2.22)
    approx_vec(rr, 1.0 + 0.095, 1.78)
    approx_vec(rl, 1.0 - 0.095, 1.78)


def test_reference_point_rear_axle() -> None:
    g = VehicleGeometry.rc_drift_1_10(ReferencePoint.REAR_AXLE_CENTER)
    fp = footprint_from_reference(g, Vec2(0.0, 0.0), 0.0)
    approx_vec(fp.center, 0.132, 0.0)  # centre is ahead of the rear axle
    approx_vec(fp.points["rear_axle"], 0.0, 0.0)
    g2 = VehicleGeometry.rc_drift_1_10(ReferencePoint.FRONT_AXLE_CENTER)
    fp2 = footprint_from_reference(g2, Vec2(0.0, 0.0), math.pi)
    approx_vec(fp2.points["front_axle"], 0.0, 0.0)


def test_scaled_geometry_stays_consistent() -> None:
    g = VehicleGeometry.rc_drift_1_10().scaled(1.1, 0.9)
    assert g.length_m == pytest.approx(0.484)
    assert g.width_m == pytest.approx(0.171)
