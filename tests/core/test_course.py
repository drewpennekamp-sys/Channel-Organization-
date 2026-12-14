import math

import numpy as np
import pytest

from rcdrift.core.course import (
    Course,
    CourseValidationError,
    footprint_clearance,
    require_valid,
    validate_course,
)
from rcdrift.core.geometry import Vec2, oriented_rectangle_corners
from tests.fixtures_geometry import (
    HAIRPIN_R,
    HAIRPIN_STRAIGHT,
    circle_course,
    hairpin_course,
    polyline_from_primitives,
    straight_course,
)


def test_straight_projection_and_open_ends() -> None:
    c = straight_course()
    p = c.project(Vec2(3.0, 2.0))
    assert p.s == pytest.approx(3.0)
    assert p.lateral_offset == pytest.approx(2.0)
    b = c.project(Vec2(-2.0, 1.0))
    assert b.before_start and b.s == 0.0
    assert b.lateral_offset == pytest.approx(1.0)  # perpendicular, not distance to endpoint
    assert b.distance == pytest.approx(math.sqrt(5))
    a = c.project(Vec2(12.0, -1.0))
    assert a.after_end and a.s == pytest.approx(10.0)
    assert a.lateral_offset == pytest.approx(-1.0)
    # open-course extrapolation of position_at
    q = c.position_at(-1.0)
    assert (q.x, q.y) == pytest.approx((-1.0, 0.0))


def test_circle_length_tangent_normal_curvature() -> None:
    r, n = 2.0, 400
    c = circle_course(r, n)
    assert c.length == pytest.approx(n * 2 * r * math.sin(math.pi / n), rel=1e-12)
    t = c.tangent_at(0.0)
    assert (t.x, t.y) == pytest.approx((0.0, 1.0), abs=1e-9)
    nv = c.normal_at(0.0)
    assert (nv.x, nv.y) == pytest.approx((-1.0, 0.0), abs=1e-9)  # left = towards centre
    for s in (0.3, 5.0, 11.0):
        assert c.curvature_at(s) == pytest.approx(1 / r, rel=1e-3)
    p1, p2 = c.position_at(1.0), c.position_at(c.length + 1.0)
    assert (p1.x, p1.y) == pytest.approx((p2.x, p2.y))


def test_closed_window_crosses_zero() -> None:
    c = circle_course()
    q = c.position_at(c.length - 0.2)
    p = c.project(Vec2(q.x * 1.05, q.y * 1.05), -0.5, 0.5)
    assert c.s_distance(p.s, c.length - 0.2) < 1e-3  # radial scaling is not exactly normal
    assert p.lateral_offset < 0  # outside a CCW circle is to the right
    far = c.project(Vec2(q.x, q.y), 5.0, 6.0)
    assert far.at_window_edge


def test_hairpin_candidates_are_ambiguous_near_midline() -> None:
    c = hairpin_course()
    pt = Vec2(2.0, 0.95)  # just past the midline between the straights
    cands = c.section_candidates(pt)
    assert len(cands) >= 2
    upper_s = HAIRPIN_STRAIGHT + math.pi * HAIRPIN_R + 2.0
    assert cands[0].s == pytest.approx(upper_s, abs=0.06)
    assert cands[1].s == pytest.approx(2.0, abs=0.06)
    assert cands[1].distance - cands[0].distance == pytest.approx(0.1, abs=1e-6)


def test_valid_fixtures() -> None:
    for c in (straight_course(), circle_course(), hairpin_course()):
        assert validate_course(c) == []


def test_validation_detects_problems() -> None:
    t = np.linspace(0, 2 * math.pi, 400, endpoint=False)
    eight = Course(np.column_stack((3 * np.sin(t), 3 * np.sin(t) * np.cos(t))), True, 0.2, 0.2)
    assert any("self-intersects" in i for i in validate_course(eight))
    tight = circle_course(0.5, 100, 0.6)
    assert any("turn radius" in i for i in validate_course(tight))
    assert any("turn radius" in i for i in validate_course(hairpin_course(half_width=1.0)))
    # a later section returns to 1.0 m from the first straight; half-widths 0.6 overlap
    pts = polyline_from_primitives([("S", 6.0), ("A", 1.5, 180.0), ("S", 4.0),
                                    ("A", 0.7, 90.0), ("S", 1.3)])
    close = Course(pts, False, 0.6, 0.6)
    issues = validate_course(close)
    assert issues and all("overlap" in i for i in issues)
    assert validate_course(Course(pts, False, 0.45, 0.45)) == []
    gap = Course(np.array([(0, 0), (0.1, 0), (2.0, 0)]), False, 0.5, 0.5)
    assert any("discontinuity" in i for i in validate_course(gap))
    kink = Course(np.array([(0, 0), (0.1, 0), (0.1, 0.1)]), False, 0.05, 0.05)
    assert any("kink" in i for i in validate_course(kink))
    jump = Course(np.array([(x, 0) for x in np.arange(0, 2, 0.1)]), False,
                  [0.5] * 10 + [1.5] * 10, 0.5)
    assert any("abruptly" in i for i in validate_course(jump))
    with pytest.raises(CourseValidationError):
        Course(np.array([(0, 0), (0, 0), (1, 0)]), False, 0.5, 0.5)
    with pytest.raises(CourseValidationError):
        Course(np.array([(0, 0), (math.nan, 0)]), False, 0.5, 0.5)
    with pytest.raises(CourseValidationError):
        require_valid(tight)


def test_variable_width_interpolation_and_margins() -> None:
    xs = np.arange(0, 10.01, 0.1)
    wl = 0.5 + 0.05 * xs  # 0.5 -> 1.0
    c = Course(np.column_stack((xs, np.zeros_like(xs))), False, wl, 0.6)
    assert c.width_left_at(5.0) == pytest.approx(0.75)
    assert c.lateral_margins(5.0, 0.25) == pytest.approx((0.5, 0.85))
    assert validate_course(c) == []


def test_footprint_clearance_straight() -> None:
    c = straight_course()
    centred = oriented_rectangle_corners(Vec2(5, 0), 0.0, 0.44, 0.19)
    r = footprint_clearance(c, centred, 5.0)
    assert r.inside and r.clearance_m == pytest.approx(0.6 - 0.095)
    out = oriented_rectangle_corners(Vec2(5, 0.55), 0.0, 0.44, 0.19)
    r2 = footprint_clearance(c, out, 5.0)
    assert not r2.inside
    assert r2.worst_corner_margin_m == pytest.approx(0.6 - 0.645)
    assert r2.clearance_m == pytest.approx(-0.045)


def test_footprint_edge_crossing_inner_corner_between_corners() -> None:
    """All four corners are on the track but the long side cuts the inner edge."""
    c = Course(np.column_stack((np.cos(np.linspace(0, 2 * math.pi, 300, endpoint=False)),
                                np.sin(np.linspace(0, 2 * math.pi, 300, endpoint=False)))),
               True, 0.6, 0.6)  # inner edge radius 0.4
    corners = oriented_rectangle_corners(Vec2(0.35, 0.0), math.pi / 2, 1.0, 0.02)
    r = footprint_clearance(c, corners, 0.0)
    assert r.worst_corner_margin_m > 0
    assert r.edge_crossing and not r.inside
