import math

import pytest

from rcdrift.core.angles import (
    absolute_angle_difference,
    circular_mean,
    heading_from_vector,
    normalize_angle,
    signed_angle_difference,
)

PI = math.pi


@pytest.mark.parametrize(
    ("angle", "expected"),
    [
        (0.0, 0.0),
        (PI / 2, PI / 2),
        (PI, -PI),  # half-open interval [-pi, pi)
        (-PI, -PI),
        (3 * PI / 2, -PI / 2),
        (-3 * PI / 2, PI / 2),
        (2 * PI, 0.0),
        (7 * PI, -PI),
        (-7.5 * PI, PI / 2),
        (100.0, 100.0 - 16 * PI),  # 16*pi = 50.265..., 100 - 50.265 = 49.73 -> still wrap
    ],
)
def test_normalize_angle(angle: float, expected: float) -> None:
    got = normalize_angle(angle)
    assert -PI <= got < PI
    # compare on the circle to avoid representation edge cases
    assert math.isclose(math.cos(got), math.cos(expected), abs_tol=1e-12)
    assert math.isclose(math.sin(got), math.sin(expected), abs_tol=1e-12)


def test_normalize_angle_range_property() -> None:
    for k in range(-2000, 2001):
        a = k * 0.0137
        got = normalize_angle(a)
        assert -PI <= got < PI
        assert math.isclose(math.sin(got), math.sin(a), abs_tol=1e-9)
        assert math.isclose(math.cos(got), math.cos(a), abs_tol=1e-9)


def test_normalize_rejects_non_finite() -> None:
    for bad in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError):
            normalize_angle(bad)


def test_signed_angle_difference_crosses_wrap() -> None:
    # from -170 deg to +170 deg is a 20 deg CLOCKWISE turn, i.e. -20 deg
    d = signed_angle_difference(math.radians(170), math.radians(-170))
    assert d == pytest.approx(math.radians(-20))
    d2 = signed_angle_difference(math.radians(-170), math.radians(170))
    assert d2 == pytest.approx(math.radians(20))


def test_absolute_angle_difference() -> None:
    assert absolute_angle_difference(math.radians(10), math.radians(350)) == pytest.approx(
        math.radians(20)
    )
    assert absolute_angle_difference(0.0, PI) == pytest.approx(PI)


def test_circular_mean_across_wrap() -> None:
    # arithmetic mean of 179 and -179 deg would be 0; correct circular mean is 180 deg
    m = circular_mean([math.radians(179), math.radians(-179)])
    assert abs(abs(m) - PI) < 1e-9


def test_circular_mean_weighted() -> None:
    # weights 3:1 between 0 and 90 deg -> atan2(1, 3)
    m = circular_mean([0.0, PI / 2], [3.0, 1.0])
    assert m == pytest.approx(math.atan2(1.0, 3.0))


def test_circular_mean_undefined() -> None:
    with pytest.raises(ValueError):
        circular_mean([0.0, PI])
    with pytest.raises(ValueError):
        circular_mean([])


def test_heading_from_vector() -> None:
    assert heading_from_vector(0.0, 1.0) == pytest.approx(PI / 2)
    assert heading_from_vector(-1.0, 0.0) == pytest.approx(-PI)
    with pytest.raises(ValueError):
        heading_from_vector(0.0, 0.0)
