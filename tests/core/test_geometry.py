import math

import pytest

from rcdrift.core.geometry import (
    Vec2,
    euclidean_distance,
    oriented_rectangle_corners,
    polyline_length,
    project_point_to_polyline,
    vector_magnitude,
)


def test_distance_and_magnitude_known_triangles() -> None:
    assert euclidean_distance(Vec2(0, 0), Vec2(3, 4)) == 5.0
    assert euclidean_distance(Vec2(-1, -1), Vec2(4, 11)) == 13.0  # 5-12-13
    assert vector_magnitude(Vec2(8, 15)) == 17.0
    assert euclidean_distance(Vec2(1.5, 2.5), Vec2(1.5, 2.5)) == 0.0


def test_vec2_ops() -> None:
    a, b = Vec2(1, 2), Vec2(3, -1)
    assert a + b == Vec2(4, 1)
    assert a - b == Vec2(-2, 3)
    assert 2 * a == Vec2(2, 4)
    assert a.dot(b) == 1.0
    assert Vec2(1, 0).cross(Vec2(0, 1)) == 1.0
    r = Vec2(1, 0).rotated(math.pi / 2)
    assert r.x == pytest.approx(0.0, abs=1e-15)
    assert r.y == pytest.approx(1.0)
    with pytest.raises(ValueError):
        Vec2(0, 0).normalized()
    with pytest.raises(ValueError):
        Vec2(math.nan, 0)


def test_polyline_length() -> None:
    assert polyline_length([Vec2(0, 0), Vec2(3, 4), Vec2(3, 10)]) == 11.0


def test_projection_on_segment_interior_and_side() -> None:
    line = [Vec2(0, 0), Vec2(10, 0)]
    left = project_point_to_polyline(Vec2(4, 2), line)
    assert left.point == Vec2(4, 0)
    assert left.distance == 2.0
    assert left.signed_offset == 2.0  # left of +X travel
    assert left.arc_length == 4.0
    right = project_point_to_polyline(Vec2(4, -0.5), line)
    assert right.signed_offset == -0.5


def test_projection_clamps_to_endpoints() -> None:
    line = [Vec2(0, 0), Vec2(10, 0)]
    before = project_point_to_polyline(Vec2(-3, 4), line)
    assert before.point == Vec2(0, 0)
    assert before.distance == 5.0
    assert before.arc_length == 0.0
    after = project_point_to_polyline(Vec2(13, 0), line)
    assert after.arc_length == 10.0


def test_projection_multi_segment_progress() -> None:
    path = [Vec2(0, 0), Vec2(2, 0), Vec2(2, 3)]
    p = project_point_to_polyline(Vec2(2.5, 1.5), path)
    assert p.segment_index == 1
    assert p.arc_length == pytest.approx(3.5)
    assert p.distance == pytest.approx(0.5)
    assert p.signed_offset == pytest.approx(-0.5)  # +Y travel, point at +X is right


def test_projection_requires_two_vertices() -> None:
    with pytest.raises(ValueError):
        project_point_to_polyline(Vec2(0, 0), [Vec2(1, 1)])


def test_oriented_rectangle_corners() -> None:
    # 0.4 m x 0.2 m car at (1, 1) facing +Y
    fl, fr, rr, rl = oriented_rectangle_corners(Vec2(1, 1), math.pi / 2, 0.4, 0.2)
    for got, exp in [(fl, (0.9, 1.2)), (fr, (1.1, 1.2)), (rr, (1.1, 0.8)), (rl, (0.9, 0.8))]:
        assert got.x == pytest.approx(exp[0])
        assert got.y == pytest.approx(exp[1])
    with pytest.raises(ValueError):
        oriented_rectangle_corners(Vec2(0, 0), 0.0, 0.0, 0.2)
