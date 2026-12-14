import math

import numpy as np
import pytest

from rcdrift.core.geometry import Vec2, oriented_rectangle_corners
from rcdrift.core.polygon import (
    ContactRelation,
    convex_polygon_separation,
    is_convex,
    point_in_polygon,
    point_segment_distance,
    polygon_is_simple,
    polygon_signed_area,
    polyline_polygon_distance,
    polyline_polygon_intersect,
    segment_segment_distance,
    segments_intersect,
)


def sq(x0: float, y0: float, s: float = 1.0) -> list[Vec2]:
    return [Vec2(x0, y0), Vec2(x0 + s, y0), Vec2(x0 + s, y0 + s), Vec2(x0, y0 + s)]


def test_point_segment_distance() -> None:
    a, b = Vec2(0, 0), Vec2(4, 0)
    assert point_segment_distance(Vec2(2, 3), a, b) == 3.0
    assert point_segment_distance(Vec2(-3, 4), a, b) == 5.0  # beyond the start
    assert point_segment_distance(Vec2(1, 1), a, a) == math.sqrt(2)


def test_segment_intersection_and_distance() -> None:
    assert segments_intersect(Vec2(0, 0), Vec2(2, 2), Vec2(0, 2), Vec2(2, 0))
    assert segments_intersect(Vec2(0, 0), Vec2(2, 0), Vec2(2, 0), Vec2(3, 1))  # touching
    assert not segments_intersect(Vec2(0, 0), Vec2(1, 0), Vec2(2, 0), Vec2(3, 0))  # collinear
    assert segment_segment_distance(Vec2(0, 0), Vec2(1, 0), Vec2(0, 2), Vec2(1, 2)) == 2.0
    assert segment_segment_distance(Vec2(0, 0), Vec2(2, 2), Vec2(0, 2), Vec2(2, 0)) == 0.0


def test_area_convexity_simplicity() -> None:
    assert polygon_signed_area(sq(0, 0, 2)) == 4.0
    assert polygon_signed_area(list(reversed(sq(0, 0, 2)))) == -4.0
    assert is_convex(sq(0, 0))
    concave = [Vec2(0, 0), Vec2(2, 0), Vec2(2, 2), Vec2(1, 0.5), Vec2(0, 2)]
    assert not is_convex(concave)
    assert polygon_is_simple(concave)
    bowtie = [Vec2(0, 0), Vec2(1, 1), Vec2(1, 0), Vec2(0, 1)]
    assert not polygon_is_simple(bowtie)


def test_point_in_concave_polygon() -> None:
    concave = [Vec2(0, 0), Vec2(2, 0), Vec2(2, 2), Vec2(1, 0.5), Vec2(0, 2)]
    assert point_in_polygon(Vec2(0.5, 0.5), concave)
    assert not point_in_polygon(Vec2(1, 1.5), concave)  # inside the notch
    assert point_in_polygon(Vec2(1, 0), concave)  # on edge -> boundary_inside
    assert not point_in_polygon(Vec2(1, 0), concave, boundary_inside=False)


@pytest.mark.parametrize(
    ("b", "relation", "distance", "depth"),
    [
        (sq(3, 0), ContactRelation.SEPARATED, 2.0, 0.0),  # parallel faces
        (sq(2, 2), ContactRelation.SEPARATED, math.sqrt(2), 0.0),  # corner to corner
        (sq(1, 0), ContactRelation.TOUCHING, 0.0, 0.0),  # shared edge
        (sq(1, 1), ContactRelation.TOUCHING, 0.0, 0.0),  # shared corner
        (sq(0.8, 0), ContactRelation.INTERSECTING, 0.0, 0.2),
    ],
)
def test_axis_aligned_square_relations(b: list[Vec2], relation: ContactRelation,
                                       distance: float, depth: float) -> None:
    r = convex_polygon_separation(sq(0, 0), b)
    assert r.relation is relation
    assert r.distance == pytest.approx(distance, abs=1e-12)
    assert r.overlap_depth == pytest.approx(depth, abs=1e-12)
    r2 = convex_polygon_separation(b, sq(0, 0))
    assert r2.relation is relation and r2.distance == pytest.approx(distance, abs=1e-12)


def test_corner_to_edge_rotated() -> None:
    # unit square rotated 45 deg; half-diagonal sqrt(2)/2; leftmost corner at x = 1.5
    c = Vec2(1.5 + math.sqrt(2) / 2, 0.5)
    diamond = list(oriented_rectangle_corners(c, math.pi / 4, 1.0, 1.0))
    r = convex_polygon_separation(sq(0, 0), diamond)
    assert r.relation is ContactRelation.SEPARATED
    assert r.distance == pytest.approx(0.5, abs=1e-12)


def test_parallel_rotated_cars_side_by_side() -> None:
    h = math.radians(30)
    lateral = Vec2(-math.sin(h), math.cos(h))
    a = list(oriented_rectangle_corners(Vec2(1, 1), h, 0.44, 0.19))
    b = list(oriented_rectangle_corners(Vec2(1, 1) + lateral * 0.5, h, 0.44, 0.19))
    assert convex_polygon_separation(a, b).distance == pytest.approx(0.5 - 0.19, abs=1e-12)


def test_containment() -> None:
    r = convex_polygon_separation(sq(0, 0, 4), sq(1, 1, 1))
    assert r.relation is ContactRelation.INTERSECTING
    assert r.a_contains_b and not r.b_contains_a
    assert r.overlap_depth == pytest.approx(2.0)  # must move 2 m to separate (x or y)


def test_non_convex_rejected() -> None:
    with pytest.raises(ValueError):
        convex_polygon_separation([Vec2(0, 0), Vec2(2, 0), Vec2(2, 2), Vec2(1, 0.5),
                                   Vec2(0, 2)], sq(5, 5))


def _sample_boundary(poly: list[Vec2], n: int = 400) -> np.ndarray:
    pts = []
    for i in range(len(poly)):
        a, b = poly[i], poly[(i + 1) % len(poly)]
        for t in np.linspace(0, 1, n, endpoint=False):
            pts.append((a.x + (b.x - a.x) * t, a.y + (b.y - a.y) * t))
    return np.array(pts)


def test_distance_matches_brute_force_sampling() -> None:
    """Independent check: dense boundary sampling gives an upper bound that converges."""
    rng = np.random.default_rng(1)
    for _ in range(25):
        a = list(oriented_rectangle_corners(Vec2(0, 0), rng.uniform(-3, 3), 0.44, 0.19))
        c = Vec2(rng.uniform(0.6, 1.2), rng.uniform(-0.8, 0.8))
        b = list(oriented_rectangle_corners(c, rng.uniform(-3, 3), 0.44, 0.19))
        exact = convex_polygon_separation(a, b)
        sa, sb = _sample_boundary(a), _sample_boundary(b)
        brute = np.min(np.hypot(sa[:, None, 0] - sb[None, :, 0], sa[:, None, 1] - sb[None, :, 1]))
        if exact.relation is ContactRelation.SEPARATED:
            assert exact.distance <= brute + 1e-12
            assert brute - exact.distance < 2e-3  # sampling resolution ~1.1 mm
        else:
            assert brute < 2e-3


def test_polyline_vs_polygon() -> None:
    line = [Vec2(-1, 0.5), Vec2(0.5, 0.5)]
    assert polyline_polygon_intersect(line, sq(0, 0))
    far = [Vec2(-3, 0.5), Vec2(-2, 0.5)]
    assert not polyline_polygon_intersect(far, sq(0, 0))
    assert polyline_polygon_distance(far, sq(0, 0)) == pytest.approx(2.0)
