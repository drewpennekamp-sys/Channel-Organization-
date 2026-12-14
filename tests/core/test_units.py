import math

import pytest

from rcdrift.core import units as u


def test_length_conversions() -> None:
    assert u.m_to_cm(1.25) == pytest.approx(125.0)
    assert u.cm_to_m(3.0) == pytest.approx(0.03)
    assert u.m_to_mm(0.0045) == pytest.approx(4.5)
    assert u.mm_to_m(250.0) == pytest.approx(0.25)


def test_angle_conversions() -> None:
    assert u.rad_to_deg(math.pi / 2) == pytest.approx(90.0)
    assert u.deg_to_rad(180.0) == pytest.approx(math.pi)


def test_speed_conversions() -> None:
    # 1 m/s = 3600 m/h = 3.6 km/h
    assert u.mps_to_kmh(1.0) == pytest.approx(3.6)
    assert u.kmh_to_mps(36.0) == pytest.approx(10.0)


def test_time_conversions_roundtrip() -> None:
    assert u.ns_to_s(16_666_667) == pytest.approx(1 / 60, abs=1e-9)
    assert u.s_to_ns(0.033) == 33_000_000
    assert u.s_to_ns(u.ns_to_s(123_456_789)) == 123_456_789
