"""Exact planar polygon geometry: segment distances, containment, convex separation.

Used for vehicle footprints (convex rectangles), judging zones (simple, possibly
non-convex polygons) and boundary checks. All inputs are world metres.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from itertools import pairwise

from rcdrift.core.geometry import Vec2

#: Absolute tolerance (m) below which a gap or overlap counts as "touching".
TOUCH_TOLERANCE_M = 1e-9


def point_segment_distance(p: Vec2, a: Vec2, b: Vec2) -> float:
    ab = b - a
    denom = ab.dot(ab)
    if denom == 0.0:
        return (p - a).magnitude()
    t = min(1.0, max(0.0, (p - a).dot(ab) / denom))
    return (p - (a + ab * t)).magnitude()


def _orient(a: Vec2, b: Vec2, c: Vec2) -> float:
    return (b - a).cross(c - a)


def _on_segment(a: Vec2, b: Vec2, p: Vec2) -> bool:
    return (
        min(a.x, b.x) - 1e-12 <= p.x <= max(a.x, b.x) + 1e-12
        and min(a.y, b.y) - 1e-12 <= p.y <= max(a.y, b.y) + 1e-12
    )


def segments_intersect(a: Vec2, b: Vec2, c: Vec2, d: Vec2) -> bool:
    """True if closed segments ab and cd share at least one point (touching counts)."""
    o1, o2, o3, o4 = _orient(a, b, c), _orient(a, b, d), _orient(c, d, a), _orient(c, d, b)
    if ((o1 > 0 and o2 < 0) or (o1 < 0 and o2 > 0)) and (
        (o3 > 0 and o4 < 0) or (o3 < 0 and o4 > 0)
    ):
        return True
    return (
        (o1 == 0 and _on_segment(a, b, c))
        or (o2 == 0 and _on_segment(a, b, d))
        or (o3 == 0 and _on_segment(c, d, a))
        or (o4 == 0 and _on_segment(c, d, b))
    )


def segment_segment_distance(a: Vec2, b: Vec2, c: Vec2, d: Vec2) -> float:
    if segments_intersect(a, b, c, d):
        return 0.0
    return min(
        point_segment_distance(a, c, d),
        point_segment_distance(b, c, d),
        point_segment_distance(c, a, b),
        point_segment_distance(d, a, b),
    )


def polygon_signed_area(poly: Sequence[Vec2]) -> float:
    """Shoelace area: positive for counter-clockwise vertex order."""
    n = len(poly)
    if n < 3:
        raise ValueError("a polygon needs at least 3 vertices")
    return 0.5 * sum(poly[i].cross(poly[(i + 1) % n]) for i in range(n))


def _edges(poly: Sequence[Vec2]) -> list[tuple[Vec2, Vec2]]:
    return [(poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly))]


def point_in_polygon(p: Vec2, poly: Sequence[Vec2], boundary_inside: bool = True) -> bool:
    """Even-odd test for a simple polygon (convex or not).

    Points within TOUCH_TOLERANCE_M of an edge return ``boundary_inside``.
    """
    if len(poly) < 3:
        raise ValueError("a polygon needs at least 3 vertices")
    for a, b in _edges(poly):
        if point_segment_distance(p, a, b) <= TOUCH_TOLERANCE_M:
            return boundary_inside
    inside = False
    for a, b in _edges(poly):
        if (a.y > p.y) != (b.y > p.y):
            x_cross = a.x + (p.y - a.y) * (b.x - a.x) / (b.y - a.y)
            if x_cross > p.x:
                inside = not inside
    return inside


def polygon_is_simple(poly: Sequence[Vec2]) -> bool:
    """True if no two non-adjacent edges intersect and no edge has zero length."""
    edges = _edges(poly)
    n = len(edges)
    if n < 3:
        return False
    for a, b in edges:
        if a == b:
            return False
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if segments_intersect(*edges[i], *edges[j]):
                return False
    return True


def is_convex(poly: Sequence[Vec2]) -> bool:
    n = len(poly)
    if n < 3:
        return False
    sign = 0.0
    for i in range(n):
        c = _orient(poly[i], poly[(i + 1) % n], poly[(i + 2) % n])
        if c != 0.0:
            if sign == 0.0:
                sign = c
            elif (c > 0) != (sign > 0):
                return False
    return sign != 0.0


class ContactRelation(Enum):
    """Purely geometric relation of two footprints. It does NOT prove physical contact."""

    SEPARATED = "separated"
    TOUCHING = "touching"
    INTERSECTING = "intersecting"


@dataclass(frozen=True, slots=True)
class ConvexSeparation:
    relation: ContactRelation
    distance: float  # exact minimum distance; 0 when touching or intersecting
    overlap_depth: float  # minimum translation distance to separate; 0 unless intersecting
    a_contains_b: bool
    b_contains_a: bool


def _project(poly: Sequence[Vec2], axis: Vec2) -> tuple[float, float]:
    vals = [axis.dot(p) for p in poly]
    return min(vals), max(vals)


def convex_polygon_separation(
    a: Sequence[Vec2], b: Sequence[Vec2], touch_tolerance: float = TOUCH_TOLERANCE_M
) -> ConvexSeparation:
    """Exact relation between two convex polygons (e.g. vehicle footprints).

    - Separating-axis theorem over all edge normals decides separated / touching /
      intersecting. The penetration depth is min over axes of
      min(maxA - minB, maxB - minA): the minimum translation distance for convex
      polygons, correct also when one polygon contains the other.
    - When separated, the exact distance is the minimum vertex-to-edge distance in both
      directions (the closest pair of two disjoint convex polygons always includes a
      vertex).
    """
    for poly in (a, b):
        if not is_convex(poly):
            raise ValueError("convex_polygon_separation requires convex polygons")
    min_overlap = math.inf
    for poly in (a, b):
        for p, q in _edges(poly):
            edge = q - p
            length = edge.magnitude()
            if length == 0.0:
                continue
            axis = Vec2(-edge.y / length, edge.x / length)
            amin, amax = _project(a, axis)
            bmin, bmax = _project(b, axis)
            # penetration along this axis (negative = gap); handles containment correctly
            min_overlap = min(min_overlap, min(amax - bmin, bmax - amin))
    a_in_b = all(point_in_polygon(p, b) for p in a)
    b_in_a = all(point_in_polygon(p, a) for p in b)
    if min_overlap > touch_tolerance:
        return ConvexSeparation(ContactRelation.INTERSECTING, 0.0, min_overlap, b_in_a, a_in_b)
    if min_overlap >= -touch_tolerance:
        return ConvexSeparation(ContactRelation.TOUCHING, 0.0, 0.0, False, False)
    dist = min(
        min(point_segment_distance(p, s, e) for p in a for s, e in _edges(b)),
        min(point_segment_distance(p, s, e) for p in b for s, e in _edges(a)),
    )
    return ConvexSeparation(ContactRelation.SEPARATED, dist, 0.0, False, False)


def polyline_polygon_intersect(polyline: Sequence[Vec2], poly: Sequence[Vec2]) -> bool:
    """True if any segment of an open polyline touches or crosses a polygon's edges."""
    edges = _edges(poly)
    return any(
        segments_intersect(p, q, s, e) for p, q in pairwise(polyline) for s, e in edges
    )


def polyline_polygon_distance(polyline: Sequence[Vec2], poly: Sequence[Vec2]) -> float:
    """Minimum distance between an open polyline and a polygon's boundary edges."""
    edges = _edges(poly)
    return min(
        segment_segment_distance(p, q, s, e) for p, q in pairwise(polyline) for s, e in edges
    )
