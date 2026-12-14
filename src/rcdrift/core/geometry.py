"""2-D geometry in the world ground plane (metres)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise


@dataclass(frozen=True, slots=True)
class Vec2:
    """Immutable 2-D vector / point. Units are whatever the caller uses (metres in world)."""

    x: float
    y: float

    def __post_init__(self) -> None:
        if not (math.isfinite(self.x) and math.isfinite(self.y)):
            raise ValueError(f"Vec2 components must be finite, got ({self.x}, {self.y})")

    def __add__(self, other: Vec2) -> Vec2:
        return Vec2(self.x + other.x, self.y + other.y)

    def __sub__(self, other: Vec2) -> Vec2:
        return Vec2(self.x - other.x, self.y - other.y)

    def __mul__(self, scalar: float) -> Vec2:
        return Vec2(self.x * scalar, self.y * scalar)

    __rmul__ = __mul__

    def __neg__(self) -> Vec2:
        return Vec2(-self.x, -self.y)

    def dot(self, other: Vec2) -> float:
        return self.x * other.x + self.y * other.y

    def cross(self, other: Vec2) -> float:
        """Z component of the 3-D cross product; positive if ``other`` is CCW of self."""
        return self.x * other.y - self.y * other.x

    def magnitude(self) -> float:
        return math.hypot(self.x, self.y)

    def normalized(self) -> Vec2:
        m = self.magnitude()
        if m == 0.0:
            raise ValueError("cannot normalise a zero-length vector")
        return Vec2(self.x / m, self.y / m)

    def rotated(self, angle: float) -> Vec2:
        """Rotate counter-clockwise by ``angle`` radians about the origin."""
        c, s = math.cos(angle), math.sin(angle)
        return Vec2(c * self.x - s * self.y, s * self.x + c * self.y)

    def as_tuple(self) -> tuple[float, float]:
        return (self.x, self.y)

    @staticmethod
    def from_polar(length: float, angle: float) -> Vec2:
        return Vec2(length * math.cos(angle), length * math.sin(angle))


def vector_magnitude(v: Vec2) -> float:
    return v.magnitude()


def euclidean_distance(a: Vec2, b: Vec2) -> float:
    return math.hypot(a.x - b.x, a.y - b.y)


@dataclass(frozen=True, slots=True)
class PolylineProjection:
    """Result of projecting a point onto a polyline."""

    point: Vec2  # closest point on the polyline
    distance: float  # unsigned distance from query point to ``point``
    signed_offset: float  # + if query is left of the travel direction, - if right
    arc_length: float  # distance along the polyline from its first vertex to ``point``
    segment_index: int  # index i of the segment (vertices i, i+1) containing ``point``


def polyline_length(vertices: Sequence[Vec2]) -> float:
    return sum(euclidean_distance(a, b) for a, b in pairwise(vertices))


def project_point_to_polyline(query: Vec2, vertices: Sequence[Vec2]) -> PolylineProjection:
    """Closest point on an open polyline to ``query``.

    Ties (equidistant segments) resolve to the earliest segment, which keeps results
    deterministic. For course-progress tracking on self-approaching courses the caller
    must additionally constrain the search window using the previous progress value;
    a pure nearest-point query can jump between course sections.
    """
    if len(vertices) < 2:
        raise ValueError("polyline needs at least two vertices")
    best: PolylineProjection | None = None
    cumulative = 0.0
    for i, (a, b) in enumerate(pairwise(vertices)):
        seg = b - a
        seg_len_sq = seg.dot(seg)
        seg_len = math.sqrt(seg_len_sq)
        t = 0.0 if seg_len_sq == 0.0 else min(1.0, max(0.0, (query - a).dot(seg) / seg_len_sq))
        closest = a + seg * t
        dist = euclidean_distance(query, closest)
        if best is None or dist < best.distance:
            side = seg.cross(query - a) if seg_len_sq > 0.0 else 0.0
            sign = 1.0 if side > 0.0 else (-1.0 if side < 0.0 else 0.0)
            best = PolylineProjection(
                point=closest,
                distance=dist,
                signed_offset=sign * dist,
                arc_length=cumulative + t * seg_len,
                segment_index=i,
            )
        cumulative += seg_len
    assert best is not None
    return best


def oriented_rectangle_corners(
    center: Vec2, heading: float, length: float, width: float
) -> tuple[Vec2, Vec2, Vec2, Vec2]:
    """Corners of a vehicle footprint rectangle.

    Order: front-left, front-right, rear-right, rear-left (counter-clockwise when
    viewed from above with +Z up, starting front-left).
    """
    if length <= 0.0 or width <= 0.0:
        raise ValueError("length and width must be positive")
    fwd = Vec2.from_polar(length / 2.0, heading)
    left = Vec2.from_polar(width / 2.0, heading + math.pi / 2.0)
    return (
        center + fwd + left,
        center + fwd - left,
        center - fwd - left,
        center - fwd + left,
    )
