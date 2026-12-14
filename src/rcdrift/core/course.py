"""Course (route) geometry on a densely sampled centreline polyline.

Provides arc-length parameterisation, tangents/normals, curvature, variable widths,
windowed (progress-constrained) projection, boundary polylines and validation.
Open courses extrapolate linearly beyond their ends; closed courses wrap around.

Sign conventions: lateral offset and normals are positive to the LEFT of the direction
of travel; curvature is positive for left (counter-clockwise) turns.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

from rcdrift.core.geometry import Vec2

FloatArray = npt.NDArray[np.float64]


class CourseValidationError(ValueError):
    """Raised with every detected problem listed, not just the first."""

    def __init__(self, issues: list[str]) -> None:
        self.issues = issues
        super().__init__("invalid course geometry:\n  - " + "\n  - ".join(issues))


@dataclass(frozen=True, slots=True)
class CourseProjection:
    s: float  # arc length on the course (wrapped for closed courses)
    lateral_offset: float  # signed, + = left of travel direction
    distance: float  # unsigned distance from the query point to the course
    point: Vec2  # closest point on the centreline
    segment_index: int
    at_window_edge: bool  # the closest point lies on a search-window limit
    before_start: bool  # open course: query lies behind the start
    after_end: bool  # open course: query lies beyond the end


@dataclass(frozen=True, slots=True)
class SectionCandidate:
    """A distinct local minimum of distance-to-course (one per nearby course section)."""

    s: float
    distance: float
    lateral_offset: float


def _as_array(points: FloatArray | list[tuple[float, float]]) -> FloatArray:
    arr = np.asarray(points, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != 2:
        raise ValueError("points must have shape (N, 2)")
    return arr


class Course:
    """Immutable course built from centreline vertices and per-vertex half-widths."""

    def __init__(
        self,
        points: FloatArray | list[tuple[float, float]],
        closed: bool,
        width_left: FloatArray | list[float] | float,
        width_right: FloatArray | list[float] | float,
        curvature: FloatArray | list[float] | None = None,
    ) -> None:
        pts = _as_array(points)
        n = len(pts)
        if n < (3 if closed else 2):
            raise CourseValidationError([f"need at least {3 if closed else 2} points, got {n}"])
        if not np.all(np.isfinite(pts)):
            raise CourseValidationError(["centreline contains non-finite values"])
        self.closed = closed
        self.vertices: FloatArray = pts
        self.width_left: FloatArray = np.broadcast_to(
            np.asarray(width_left, dtype=np.float64), (n,)).copy()
        self.width_right: FloatArray = np.broadcast_to(
            np.asarray(width_right, dtype=np.float64), (n,)).copy()
        ends = np.roll(pts, -1, axis=0) if closed else pts[1:]
        starts = pts if closed else pts[:-1]
        self.seg_start: FloatArray = starts
        self.seg_vec: FloatArray = ends - starts
        self.seg_len: FloatArray = np.hypot(self.seg_vec[:, 0], self.seg_vec[:, 1])
        if np.any(self.seg_len <= 1e-12):
            idx = np.flatnonzero(self.seg_len <= 1e-12).tolist()
            raise CourseValidationError([f"zero-length segment(s) at index {idx}"])
        self.cum_s: FloatArray = np.concatenate(([0.0], np.cumsum(self.seg_len)))
        self.length: float = float(self.cum_s[-1])
        self.vertex_s: FloatArray = self.cum_s[:n]
        seg_dir = self.seg_vec / self.seg_len[:, None]
        self._seg_dir = seg_dir
        # vertex tangents: normalised mean of adjacent segment directions
        if closed:
            prev_dir = np.roll(seg_dir, 1, axis=0)
            vt = prev_dir + seg_dir
        else:
            vt = np.empty_like(pts)
            vt[0], vt[-1] = seg_dir[0], seg_dir[-1]
            vt[1:-1] = seg_dir[:-1] + seg_dir[1:]
        norms = np.hypot(vt[:, 0], vt[:, 1])
        if np.any(norms < 1e-9):
            raise CourseValidationError(["centreline reverses direction (180° kink)"])
        self.vertex_tangent: FloatArray = vt / norms[:, None]
        if curvature is not None:
            self.vertex_curvature: FloatArray = np.broadcast_to(
                np.asarray(curvature, dtype=np.float64), (n,)).copy()
        else:
            self.vertex_curvature = self._estimate_curvature()

    # --- parameterisation -----------------------------------------------------------
    def _estimate_curvature(self) -> FloatArray:
        """Discrete curvature: turning angle at a vertex / mean adjacent segment length."""
        n = len(self.vertices)
        k = np.zeros(n)
        d = self._seg_dir
        lens = self.seg_len
        idx = range(n) if self.closed else range(1, n - 1)
        for i in idx:
            prev = (i - 1) % len(d)
            turn = math.atan2(
                d[prev, 0] * d[i, 1] - d[prev, 1] * d[i, 0], float(np.dot(d[prev], d[i]))
            )
            k[i] = turn / (0.5 * (lens[prev] + lens[i]))
        if not self.closed and n > 2:
            k[0], k[-1] = k[1], k[-2]
        return k

    def wrap_s(self, s: float) -> float:
        if not math.isfinite(s):
            raise ValueError("s must be finite")
        return s % self.length if self.closed else s

    def _locate(self, s: float) -> tuple[int, float]:
        """Segment index and local parameter t in [0,1] (open: t may extrapolate)."""
        s = self.wrap_s(s)
        nseg = len(self.seg_len)
        if not self.closed and s <= 0.0:
            return 0, s / self.seg_len[0]
        if not self.closed and s >= self.length:
            return nseg - 1, 1.0 + (s - self.length) / self.seg_len[-1]
        i = int(np.searchsorted(self.cum_s, s, side="right") - 1)
        i = min(max(i, 0), nseg - 1)
        return i, (s - self.cum_s[i]) / self.seg_len[i]

    def _vertex_interp(self, values: FloatArray, s: float) -> float:
        i, t = self._locate(s)
        t = min(max(t, 0.0), 1.0)
        j = (i + 1) % len(values)
        return float(values[i] * (1.0 - t) + values[j] * t)

    def position_at(self, s: float) -> Vec2:
        i, t = self._locate(s)
        p = self.seg_start[i] + self.seg_vec[i] * t
        return Vec2(float(p[0]), float(p[1]))

    def tangent_at(self, s: float) -> Vec2:
        """Unit tangent, interpolated between vertex tangents (continuous in s)."""
        i, t = self._locate(s)
        t = min(max(t, 0.0), 1.0)
        j = (i + 1) % len(self.vertices)
        v = self.vertex_tangent[i] * (1.0 - t) + self.vertex_tangent[j] * t
        return Vec2(float(v[0]), float(v[1])).normalized()

    def normal_at(self, s: float) -> Vec2:
        """Unit normal pointing to the LEFT of travel."""
        t = self.tangent_at(s)
        return Vec2(-t.y, t.x)

    def heading_at(self, s: float) -> float:
        t = self.tangent_at(s)
        return math.atan2(t.y, t.x)

    def curvature_at(self, s: float) -> float:
        return self._vertex_interp(self.vertex_curvature, s)

    def width_left_at(self, s: float) -> float:
        return self._vertex_interp(self.width_left, s)

    def width_right_at(self, s: float) -> float:
        return self._vertex_interp(self.width_right, s)

    def lateral_margins(self, s: float, lateral_offset: float) -> tuple[float, float]:
        """(left, right) distance to the edges in the course frame; negative = outside."""
        return (self.width_left_at(s) - lateral_offset, self.width_right_at(s) + lateral_offset)

    # --- projection -----------------------------------------------------------------
    def _segment_ranges(self, s_min: float | None, s_max: float | None
                        ) -> list[tuple[int, float, float]]:
        """Segments (index, t_lo, t_hi) covering the arc-length window [s_min, s_max]."""
        nseg = len(self.seg_len)
        if s_min is None or s_max is None:
            return [(i, 0.0, 1.0) for i in range(nseg)]
        if s_max < s_min:
            raise ValueError("s_max must be >= s_min")
        if self.closed and s_max - s_min >= self.length:
            return [(i, 0.0, 1.0) for i in range(nseg)]
        out: list[tuple[int, float, float]] = []
        if self.closed:
            base = math.floor(s_min / self.length) * self.length  # any lap count
            lo0, hi0 = s_min - base, s_max - base  # lo0 in [0, L)
            windows = [(lo0, min(hi0, self.length))]
            if hi0 > self.length:
                windows.append((0.0, hi0 - self.length))
        else:
            windows = [(max(s_min, 0.0), min(s_max, self.length))]
        for lo, hi in windows:
            if hi < 0.0 or lo > self.length or hi < lo:
                continue
            i0 = int(np.searchsorted(self.cum_s, max(lo, 0.0), side="right") - 1)
            i1 = int(np.searchsorted(self.cum_s, min(hi, self.length), side="left") - 1)
            for i in range(max(i0, 0), min(max(i1, i0), nseg - 1) + 1):
                a, length = self.cum_s[i], self.seg_len[i]
                t_lo = min(max((lo - a) / length, 0.0), 1.0)
                t_hi = min(max((hi - a) / length, 0.0), 1.0)
                if t_hi >= t_lo:
                    out.append((i, t_lo, t_hi))
        return out

    def project(self, point: Vec2, s_min: float | None = None, s_max: float | None = None
                ) -> CourseProjection:
        """Closest centreline point, optionally restricted to the window [s_min, s_max].

        For closed courses the window may extend below 0 or beyond the length; it wraps.
        Ties resolve to the lowest segment index (deterministic).
        """
        ranges = self._segment_ranges(s_min, s_max)
        if not ranges:
            raise ValueError("projection window does not intersect the course")
        idx = np.array([r[0] for r in ranges])
        t_lo = np.array([r[1] for r in ranges])
        t_hi = np.array([r[2] for r in ranges])
        a = self.seg_start[idx]
        v = self.seg_vec[idx]
        q = np.array([point.x, point.y])
        t_raw = np.einsum("ij,ij->i", q - a, v) / (self.seg_len[idx] ** 2)
        t = np.clip(t_raw, t_lo, t_hi)
        closest = a + v * t[:, None]
        d = np.hypot(closest[:, 0] - q[0], closest[:, 1] - q[1])
        k = int(np.argmin(d))
        i = int(idx[k])
        tk = float(t[k])
        cross = v[k, 0] * (q[1] - a[k, 1]) - v[k, 1] * (q[0] - a[k, 0])
        sign = 1.0 if cross > 0 else (-1.0 if cross < 0 else 0.0)
        s = float(self.cum_s[i] + tk * self.seg_len[i])
        before = bool(not self.closed and i == 0 and tk <= 1e-9 and t_raw[k] < 0.0)
        after = bool(not self.closed and i == len(self.seg_len) - 1 and tk >= 1.0 - 1e-9
                     and t_raw[k] > 1.0)
        lateral = sign * float(d[k])
        if before or after:
            # open courses extend straight beyond their ends: lateral offset is the
            # perpendicular distance from the extended end segment, not the distance to
            # the endpoint.
            lateral = float(cross) / float(self.seg_len[i])
        at_edge = False
        if s_min is not None and s_max is not None:
            clamped = (tk == t_lo[k] and t_raw[k] < t_lo[k]) or (
                tk == t_hi[k] and t_raw[k] > t_hi[k])
            at_course_end = before or after
            at_edge = bool(clamped and not at_course_end and self._is_window_limit(
                s, s_min, s_max))
        return CourseProjection(
            s=s, lateral_offset=lateral, distance=float(d[k]),
            point=Vec2(float(closest[k, 0]), float(closest[k, 1])), segment_index=i,
            at_window_edge=at_edge, before_start=before, after_end=after,
        )

    def _is_window_limit(self, s: float, s_min: float, s_max: float) -> bool:
        tol = 1e-9 * max(1.0, self.length)
        for limit in (s_min, s_max):
            lim = self.wrap_s(limit) if self.closed else min(max(limit, 0.0), self.length)
            diff = abs(s - lim)
            if self.closed:
                diff = min(diff, self.length - diff)
            if diff <= tol:
                return True
        return False

    def section_candidates(self, point: Vec2, min_separation_m: float = 1.0
                           ) -> list[SectionCandidate]:
        """All local minima of distance along the course, best first.

        Candidates closer than ``min_separation_m`` in arc length are merged. More than
        one candidate at similar distance means the position is ambiguous (e.g. between
        two nearby but distant-in-progress sections such as a hairpin's straights).
        """
        q = np.array([point.x, point.y])
        a, v = self.seg_start, self.seg_vec
        t = np.clip(np.einsum("ij,ij->i", q - a, v) / self.seg_len ** 2, 0.0, 1.0)
        c = a + v * t[:, None]
        d = np.hypot(c[:, 0] - q[0], c[:, 1] - q[1])
        n = len(d)
        prev = np.roll(d, 1) if self.closed else np.concatenate(([np.inf], d[:-1]))
        nxt = np.roll(d, -1) if self.closed else np.concatenate((d[1:], [np.inf]))
        minima = np.flatnonzero((d <= prev) & (d <= nxt))
        order = minima[np.argsort(d[minima], kind="stable")]
        chosen: list[SectionCandidate] = []
        for i in order.tolist():
            s = float(self.cum_s[i] + t[i] * self.seg_len[i])
            if any(self.s_distance(s, c_.s) < min_separation_m for c_ in chosen):
                continue
            cross = v[i, 0] * (q[1] - a[i, 1]) - v[i, 1] * (q[0] - a[i, 0])
            chosen.append(SectionCandidate(s, float(d[i]), math.copysign(float(d[i]), cross)
                                           if cross != 0 else 0.0))
        assert chosen or n == 0
        return chosen

    def s_distance(self, s1: float, s2: float) -> float:
        """Arc-length separation (shortest way round for closed courses)."""
        d = abs(s1 - s2)
        return min(d, self.length - d) if self.closed else d

    # --- boundaries -----------------------------------------------------------------
    def boundary_polylines(self) -> tuple[FloatArray, FloatArray]:
        """(left, right) edge polylines from vertex normals and per-vertex widths."""
        nrm = np.column_stack((-self.vertex_tangent[:, 1], self.vertex_tangent[:, 0]))
        left = self.vertices + nrm * self.width_left[:, None]
        right = self.vertices - nrm * self.width_right[:, None]
        return left, right

    def bounding_box(self) -> tuple[float, float, float, float]:
        left, right = self.boundary_polylines()
        allp = np.vstack((left, right))
        return (float(np.min(allp[:, 0])), float(np.min(allp[:, 1])),
                float(np.max(allp[:, 0])), float(np.max(allp[:, 1])))


# --- validation -------------------------------------------------------------------

def _segments_cross_matrix(p: FloatArray, q: FloatArray, r: FloatArray, s: FloatArray,
                           eps: float = 1e-12) -> npt.NDArray[np.bool_]:
    """Pairwise intersection (touching counts) of segments p->q (rows) and r->s (cols).

    Orientation values with magnitude below ``eps`` (m^2) are treated as collinear, and
    collinear pairs only count when their extents actually overlap.
    """
    def orient(a: FloatArray, b: FloatArray, c: FloatArray) -> FloatArray:
        o = ((b[..., 0] - a[..., 0]) * (c[..., 1] - a[..., 1])
             - (b[..., 1] - a[..., 1]) * (c[..., 0] - a[..., 0]))
        return np.where(np.abs(o) < eps, 0.0, np.sign(o))

    def on_seg(a: FloatArray, b: FloatArray, c: FloatArray) -> npt.NDArray[np.bool_]:
        return ((np.minimum(a[..., 0], b[..., 0]) - eps <= c[..., 0])
                & (c[..., 0] <= np.maximum(a[..., 0], b[..., 0]) + eps)
                & (np.minimum(a[..., 1], b[..., 1]) - eps <= c[..., 1])
                & (c[..., 1] <= np.maximum(a[..., 1], b[..., 1]) + eps))

    pa, pb = p[:, None, :], q[:, None, :]
    ra, rb = r[None, :, :], s[None, :, :]
    o1, o2 = orient(pa, pb, ra), orient(pa, pb, rb)
    o3, o4 = orient(ra, rb, pa), orient(ra, rb, pb)
    proper = (o1 * o2 < 0) & (o3 * o4 < 0)
    result: npt.NDArray[np.bool_] = (
        proper
        | ((o1 == 0) & on_seg(pa, pb, ra)) | ((o2 == 0) & on_seg(pa, pb, rb))
        | ((o3 == 0) & on_seg(ra, rb, pa)) | ((o4 == 0) & on_seg(ra, rb, pb))
    )
    return result


def _self_intersections(poly: FloatArray, closed: bool) -> int:
    p = poly
    q = np.roll(poly, -1, axis=0) if closed else poly[1:]
    p = p if closed else poly[:-1]
    m = len(p)
    hits = _segments_cross_matrix(p, q, p, q)
    i, j = np.triu_indices(m, k=2)
    mask = hits[i, j]
    if closed:
        mask &= ~((i == 0) & (j == m - 1))
    return int(np.count_nonzero(mask))


def validate_course(
    course: Course,
    max_segment_length_m: float = 0.25,
    max_vertex_turn_deg: float = 20.0,
    max_width_slope: float = 0.5,
) -> list[str]:
    """Return a list of problems (empty if valid). Use ``require_valid`` to raise."""
    issues: list[str] = []
    if np.any(course.width_left <= 0) or np.any(course.width_right <= 0):
        issues.append("widths must be strictly positive")
    if not (np.all(np.isfinite(course.width_left)) and np.all(np.isfinite(course.width_right))):
        issues.append("widths must be finite")
    long_segs = np.flatnonzero(course.seg_len > max_segment_length_m)
    if long_segs.size:
        issues.append(
            f"discontinuity: {long_segs.size} segment(s) longer than {max_segment_length_m} m "
            f"(first at index {int(long_segs[0])}, length {course.seg_len[long_segs[0]]:.3f} m)"
        )
    d = course._seg_dir
    if course.closed:
        prev, cur = np.roll(d, 1, axis=0), d
    else:
        prev, cur = d[:-1], d[1:]
    turn = np.degrees(np.abs(np.arctan2(prev[:, 0] * cur[:, 1] - prev[:, 1] * cur[:, 0],
                                        np.einsum("ij,ij->i", prev, cur))))
    if turn.size and float(np.max(turn)) > max_vertex_turn_deg:
        worst = float(np.max(turn))
        issues.append(f"kink: vertex turn {worst:.1f}° exceeds {max_vertex_turn_deg}°")
    k = course.vertex_curvature
    inner_left = (k > 0) & (course.width_left * k >= 1.0)
    inner_right = (k < 0) & (course.width_right * -k >= 1.0)
    if np.any(inner_left | inner_right):
        issues.append("track half-width exceeds the turn radius on the inside of a corner")
    ws = np.concatenate((course.width_left, course.width_right))
    if np.all(np.isfinite(ws)):
        for name, w in (("left", course.width_left), ("right", course.width_right)):
            nxt = np.roll(w, -1) if course.closed else w[1:]
            cur_w = w if course.closed else w[:-1]
            slope = np.abs(nxt - cur_w) / course.seg_len
            if slope.size and float(np.max(slope)) > max_width_slope:
                issues.append(
                    f"{name} width changes too abruptly (slope {float(np.max(slope)):.2f})")
    if not issues:
        left, right = course.boundary_polylines()
        n_c = _self_intersections(course.vertices, course.closed)
        if n_c:
            issues.append(f"centreline self-intersects ({n_c} crossing(s))")
        for name, poly in (("left", left), ("right", right)):
            n_b = _self_intersections(poly, course.closed)
            if n_b:
                issues.append(f"{name} boundary self-intersects ({n_b} crossing(s))")
        lq = np.roll(left, -1, axis=0) if course.closed else left[1:]
        rq = np.roll(right, -1, axis=0) if course.closed else right[1:]
        lp = left if course.closed else left[:-1]
        rp = right if course.closed else right[:-1]
        if np.any(_segments_cross_matrix(lp, lq, rp, rq)):
            issues.append("left and right boundaries intersect")
        issues.extend(_corridor_overlap(course))
    return issues


def _corridor_overlap(course: Course, sample_step_m: float = 0.1) -> list[str]:
    """Non-local course sections must not be closer than the sum of their half-widths."""
    step = max(1, round(sample_step_m / float(np.median(course.seg_len))))
    idx = np.arange(0, len(course.vertices), step)
    pts = course.vertices[idx]
    s = course.vertex_s[idx]
    wmax = np.maximum(course.width_left, course.width_right)[idx]
    dx = pts[:, None, 0] - pts[None, :, 0]
    dy = pts[:, None, 1] - pts[None, :, 1]
    dist = np.hypot(dx, dy)
    ds = np.abs(s[:, None] - s[None, :])
    if course.closed:
        ds = np.minimum(ds, course.length - ds)
    need = wmax[:, None] + wmax[None, :]
    nonlocal_pair = ds > np.pi * need
    bad = nonlocal_pair & (dist < need)
    if np.any(bad):
        i, j = np.argwhere(bad)[0]
        return [f"course sections overlap near s={s[i]:.2f} m and s={s[j]:.2f} m "
                f"(gap {dist[i, j]:.3f} m < {need[i, j]:.3f} m)"]
    return []


def require_valid(course: Course, **kwargs: float) -> Course:
    issues = validate_course(course, **kwargs)
    if issues:
        raise CourseValidationError(issues)
    return course


# --- footprint vs. track boundaries -----------------------------------------------

@dataclass(frozen=True, slots=True)
class FootprintClearance:
    inside: bool  # every point of the footprint is within the track edges
    clearance_m: float  # >=0: exact distance to the nearest edge; <0: corner overshoot
    worst_corner_margin_m: float  # min lateral margin over the corners (course frame)
    edge_crossing: bool  # a footprint edge crosses a boundary (even if corners are inside)
    nearest_side: str  # "left" | "right"


def _point_seg_dist(points: FloatArray, a: FloatArray, b: FloatArray) -> FloatArray:
    """Distance matrix between points (P,2) and segments a->b (M,2)."""
    ab = b - a
    denom = np.einsum("ij,ij->i", ab, ab)
    denom = np.where(denom == 0.0, 1.0, denom)
    ap = points[:, None, :] - a[None, :, :]
    t = np.clip(np.einsum("pmj,mj->pm", ap, ab) / denom[None, :], 0.0, 1.0)
    closest = a[None, :, :] + ab[None, :, :] * t[..., None]
    result: FloatArray = np.hypot(points[:, None, 0] - closest[..., 0],
                                  points[:, None, 1] - closest[..., 1])
    return result


def segment_set_distance(p: FloatArray, q: FloatArray, r: FloatArray, s: FloatArray) -> float:
    """Exact minimum distance between two sets of segments (0 if any intersect)."""
    if np.any(_segments_cross_matrix(p, q, r, s)):
        return 0.0
    return float(min(np.min(_point_seg_dist(p, r, s)), np.min(_point_seg_dist(q, r, s)),
                     np.min(_point_seg_dist(r, p, q)), np.min(_point_seg_dist(s, p, q))))


def footprint_clearance(course: Course, corners: tuple[Vec2, Vec2, Vec2, Vec2],
                        s_hint: float, window_m: float = 1.5) -> FootprintClearance:
    """Check a whole footprint (not just its centre) against the track edges.

    ``s_hint`` must be the vehicle's own (trusted) progress so that nearby but unrelated
    course sections are ignored.
    """
    ranges = course._segment_ranges(s_hint - window_m, s_hint + window_m)
    if not ranges:
        raise ValueError("s_hint window does not intersect the course")
    seg_idx = np.unique(np.array([r[0] for r in ranges]))
    left, right = course.boundary_polylines()
    nv = len(course.vertices)
    j = (seg_idx + 1) % nv
    fp = np.array([[c.x, c.y] for c in corners])
    fq = np.roll(fp, -1, axis=0)
    worst = math.inf
    for c in corners:
        pr = course.project(c, s_hint - window_m, s_hint + window_m)
        ml, mr = course.lateral_margins(pr.s, pr.lateral_offset)
        worst = min(worst, ml, mr)
    d_left = segment_set_distance(fp, fq, left[seg_idx], left[j])
    d_right = segment_set_distance(fp, fq, right[seg_idx], right[j])
    crossing = d_left == 0.0 or d_right == 0.0
    inside = worst >= 0.0 and not crossing
    side = "left" if d_left <= d_right else "right"
    clearance = min(d_left, d_right) if inside else min(worst, 0.0)
    return FootprintClearance(inside, clearance, worst, crossing, side)
