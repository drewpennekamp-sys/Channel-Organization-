"""Analytic track definitions (straights + circular arcs) and the built-in library.

A track is a sequence of primitives joined with matching tangents. Its centreline
is evaluated in closed form (Gauss-Legendre quadrature inside transitions), so
ground-truth positions, headings and curvature are exact; a densely sampled ``Course``
is derived for projection and validation.
Curvature jumps at joints are smoothed by short linear-curvature (clothoid)
transitions, so curvature is continuous along the whole centreline.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

import numpy as np
import numpy.typing as npt

from rcdrift.contracts import (
    BoundaryKind,
    ClipKind,
    ClippingZone,
    CourseGate,
    DataOrigin,
    GateKind,
    TrackBoundary,
    TrackMap,
)
from rcdrift.core.angles import normalize_angle
from rcdrift.core.course import Course, CourseValidationError, validate_course
from rcdrift.core.geometry import Vec2
from rcdrift.core.polygon import polygon_is_simple
from rcdrift.simulator.rng import stream

SAMPLE_STEP_M = 0.05


class TrackValidationError(ValueError):
    def __init__(self, track_id: str, issues: list[str]) -> None:
        self.issues = issues
        super().__init__(f"track {track_id!r} is invalid:\n  - " + "\n  - ".join(issues))


@dataclass(frozen=True, slots=True)
class Straight:
    length_m: float
    width_m: float | None = None
    width_end_m: float | None = None


@dataclass(frozen=True, slots=True)
class Arc:
    radius_m: float
    sweep_deg: float  # + = left (counter-clockwise), - = right
    width_m: float | None = None
    width_end_m: float | None = None


Primitive = Straight | Arc


@dataclass(frozen=True, slots=True)
class InsideClipSpec:
    arc_index: int  # index among the track's arcs (0-based)
    center_fraction: float = 0.5
    length_m: float = 0.6
    depth_m: float = 0.15


@dataclass(frozen=True, slots=True)
class TrackSpec:
    track_id: str
    name: str
    description: str
    closed: bool
    primitives: tuple[Primitive, ...]
    default_width_m: float = 1.2
    start_xy: tuple[float, float] = (0.0, 0.0)
    start_heading_deg: float = 0.0
    outside_zone_min_sweep_deg: float = 45.0
    outside_zone_depth_m: float = 0.3
    outside_zone_fraction: float = 0.6
    inside_clips: tuple[InsideClipSpec, ...] = ()
    initiation_lead_m: float = 1.0
    transition_m: float = 0.6  # clothoid length centred on each curvature joint
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Piece:
    """Evaluation piece with linearly varying curvature (constant for arcs/straights)."""

    index: int  # index of the primitive this piece belongs to
    s0: float
    length: float
    x0: float
    y0: float
    th0: float
    kappa0: float
    kappa1: float
    w0: float  # full width at start
    w1: float  # full width at end

    @property
    def dkappa(self) -> float:
        return (self.kappa1 - self.kappa0) / self.length


@dataclass(frozen=True, slots=True)
class CourseFrame:
    """Exact centreline frame at arc length s."""

    x: float
    y: float
    heading: float
    kappa: float
    half_width: float
    dkappa: float = 0.0  # d(kappa)/ds; non-zero only inside curvature transitions

    @property
    def tangent(self) -> Vec2:
        return Vec2(math.cos(self.heading), math.sin(self.heading))

    @property
    def normal(self) -> Vec2:
        return Vec2(-math.sin(self.heading), math.cos(self.heading))


@dataclass(frozen=True, slots=True)
class ArcInfo:
    arc_index: int
    piece_index: int  # primitive index
    s0: float
    s1: float
    sign: int  # +1 left, -1 right
    radius_m: float
    sweep_deg: float


@dataclass(frozen=True, slots=True)
class _Raw:
    index: int
    s0: float
    length: float
    kappa: float
    w0: float
    w1: float


_GL_X, _GL_W = np.polynomial.legendre.leggauss(24)


def _advance(x: float, y: float, th: float, k0: float, dk: float,
             u: float) -> tuple[float, float, float]:
    """Integrate the centreline over local arc length u with curvature k0 + dk*u."""
    th1 = th + k0 * u + 0.5 * dk * u * u
    if u == 0.0:
        return x, y, th1
    if dk == 0.0:
        if k0 == 0.0:
            return x + u * math.cos(th), y + u * math.sin(th), th1
        return (x + (math.sin(th1) - math.sin(th)) / k0,
                y - (math.cos(th1) - math.cos(th)) / k0, th1)
    # clothoid segment: Gauss-Legendre quadrature (24 nodes; exact to ~1e-15 for the
    # short, gently turning transitions used here)
    t = 0.5 * u * (_GL_X + 1.0)
    ang = th + k0 * t + 0.5 * dk * t * t
    return (x + 0.5 * u * float(np.dot(_GL_W, np.cos(ang))),
            y + 0.5 * u * float(np.dot(_GL_W, np.sin(ang))), th1)


class TrackGeometry:
    """Closed-form centreline evaluation with curvature-continuous joints.

    The spec is a chain of straights and arcs. Where curvature jumps between two
    primitives, a linear-curvature (clothoid) transition of length
    ``spec.transition_m`` (shortened for short neighbours) is centred on the joint.
    That is a box filter on kappa(s): total length, total turning and the s-position
    of every joint are preserved, so point-symmetric tracks still close exactly. A
    continuous kappa keeps an offset driving line's speed u*(1 - kappa*n) continuous.
    """

    def __init__(self, spec: TrackSpec) -> None:
        issues: list[str] = []
        if not spec.primitives:
            raise TrackValidationError(spec.track_id, ["track has no primitives"])
        if not (spec.transition_m >= 0 and math.isfinite(spec.transition_m)):
            issues.append("transition_m must be finite and >= 0")
        if not spec.closed and not (isinstance(spec.primitives[0], Straight)
                                    and isinstance(spec.primitives[-1], Straight)):
            issues.append("an open course must start and end with a straight "
                          "(its straight extensions must join with zero curvature)")
        raws: list[_Raw] = []
        s = 0.0
        prev_w_end: float | None = None
        first_w: float | None = None
        for i, prim in enumerate(spec.primitives):
            w0 = prim.width_m if prim.width_m is not None else (
                prev_w_end if prev_w_end is not None else spec.default_width_m)
            w1 = prim.width_end_m if prim.width_end_m is not None else w0
            if prev_w_end is not None and abs(w0 - prev_w_end) > 1e-9:
                issues.append(f"width discontinuity at primitive {i}: {prev_w_end} -> {w0}")
            if w0 <= 0 or w1 <= 0 or not (math.isfinite(w0) and math.isfinite(w1)):
                issues.append(f"primitive {i} has a non-positive width")
            if first_w is None:
                first_w = w0
            if isinstance(prim, Straight):
                if not (prim.length_m > 0 and math.isfinite(prim.length_m)):
                    issues.append(f"primitive {i}: straight length must be positive")
                    continue
                length, kappa = prim.length_m, 0.0
            else:
                if not (prim.radius_m > 0 and math.isfinite(prim.radius_m)):
                    issues.append(f"primitive {i}: arc radius must be positive")
                    continue
                if not (0 < abs(prim.sweep_deg) < 360):
                    issues.append(f"primitive {i}: arc sweep must be in (0, 360) degrees")
                    continue
                sweep = math.radians(prim.sweep_deg)
                length = prim.radius_m * abs(sweep)
                kappa = math.copysign(1.0 / prim.radius_m, sweep)
            raws.append(_Raw(i, s, length, kappa, w0, w1))
            s += length
            prev_w_end = w1
        if spec.closed and prev_w_end is not None and first_w is not None \
                and abs(prev_w_end - first_w) > 1e-9:
            issues.append("closed track width does not match at the start/finish")
        if issues:
            raise TrackValidationError(spec.track_id, issues)

        self.spec = spec
        self.length = s
        self.closed = spec.closed
        self._raw = tuple(raws)
        self.pieces = self._build_pieces(raws, spec)
        last = self.pieces[-1]
        self.end_xy_heading = _advance(last.x0, last.y0, last.th0, last.kappa0, last.dkappa,
                                       last.length)
        x, y, th = self.end_xy_heading
        if spec.closed:
            gap = math.hypot(x - spec.start_xy[0], y - spec.start_xy[1])
            dth = abs(normalize_angle(th - math.radians(spec.start_heading_deg)))
            if gap > 1e-6 or dth > 1e-6:
                raise TrackValidationError(spec.track_id, [
                    f"closed track does not close: end gap {gap:.4f} m, "
                    f"heading error {math.degrees(dth):.3f}°"])
        self._starts = np.array([p.s0 for p in self.pieces])

    @staticmethod
    def _build_pieces(raws: list[_Raw], spec: TrackSpec) -> tuple[Piece, ...]:
        n = len(raws)
        # half-length of the transition centred on the joint *before* raw j
        half = [0.0] * n
        for j in range(n):
            if j == 0 and not spec.closed:
                continue
            a, b = raws[j - 1], raws[j]
            if a.kappa != b.kappa:
                half[j] = min(spec.transition_m / 2, a.length / 2, b.length / 2)
        segs: list[tuple[int, float, float, float, float]] = []  # idx, s0, len, k0, k1

        def width_at(r: _Raw, s_abs: float) -> float:
            return r.w0 + (r.w1 - r.w0) * ((s_abs - r.s0) / r.length)

        for j, r in enumerate(raws):
            nxt = (j + 1) % n
            h_in = half[j]
            h_out = half[nxt] if (nxt != 0 or spec.closed) else 0.0
            prev_k = raws[j - 1].kappa
            next_k = raws[nxt].kappa
            mid_in = 0.5 * (prev_k + r.kappa)
            mid_out = 0.5 * (r.kappa + next_k)
            if h_in > 0:
                segs.append((r.index, r.s0, h_in, mid_in, r.kappa))
            core = r.length - h_in - h_out
            if core > 1e-12:
                segs.append((r.index, r.s0 + h_in, core, r.kappa, r.kappa))
            if h_out > 0:
                segs.append((r.index, r.s0 + r.length - h_out, h_out, r.kappa, mid_out))
        x, y = spec.start_xy
        th = math.radians(spec.start_heading_deg)
        out: list[Piece] = []
        by_index = {r.index: r for r in raws}
        for idx, s0, length, k0, k1 in segs:
            r = by_index[idx]
            pc = Piece(idx, s0, length, x, y, th, k0, k1, width_at(r, s0),
                       width_at(r, s0 + length))
            out.append(pc)
            x, y, th = _advance(x, y, th, k0, pc.dkappa, length)
        return tuple(out)

    def _piece_at(self, s: float) -> tuple[Piece, float]:
        if self.closed:
            s = s % self.length
        i = int(np.searchsorted(self._starts, s, side="right")) - 1
        i = min(max(i, 0), len(self.pieces) - 1)
        p = self.pieces[i]
        return p, s - p.s0

    def frame(self, s: float) -> CourseFrame:
        """Exact frame at s. Open courses extend straight beyond both ends."""
        if not self.closed and s < 0:
            p = self.pieces[0]
            return CourseFrame(p.x0 + s * math.cos(p.th0), p.y0 + s * math.sin(p.th0),
                               normalize_angle(p.th0), 0.0, p.w0 / 2)
        if not self.closed and s > self.length:
            ex = s - self.length
            x, y, th = self.end_xy_heading
            return CourseFrame(x + ex * math.cos(th), y + ex * math.sin(th),
                               normalize_angle(th), 0.0, self.pieces[-1].w1 / 2)
        p, u = self._piece_at(s)
        u = min(max(u, 0.0), p.length)
        w = p.w0 + (p.w1 - p.w0) * (u / p.length)
        dk = p.dkappa
        x, y, th = _advance(p.x0, p.y0, p.th0, p.kappa0, dk, u)
        return CourseFrame(x, y, normalize_angle(th), p.kappa0 + dk * u, w / 2, dk)

    def arcs(self) -> list[ArcInfo]:
        """The spec's arcs with their joint-to-joint progress range."""
        out: list[ArcInfo] = []
        for r in self._raw:
            if r.kappa != 0.0:
                out.append(ArcInfo(len(out), r.index, r.s0, r.s0 + r.length,
                                   1 if r.kappa > 0 else -1, 1.0 / abs(r.kappa),
                                   math.degrees(r.length * r.kappa)))
        return out

    def sample(self, step_m: float = SAMPLE_STEP_M) -> Course:
        pts: list[tuple[float, float]] = []
        kap: list[float] = []
        hw: list[float] = []
        for p in self.pieces:
            n = max(1, math.ceil(p.length / step_m))
            for j in range(n):
                f = self.frame(p.s0 + p.length * j / n)
                pts.append((f.x, f.y))
                kap.append(f.kappa)
                hw.append(f.half_width)
        if not self.closed:
            f = self.frame(self.length)
            pts.append((f.x, f.y))
            kap.append(f.kappa)
            hw.append(f.half_width)
        return Course(np.array(pts), self.closed, np.array(hw), np.array(hw), np.array(kap))


@dataclass(frozen=True)
class SimTrack:
    spec: TrackSpec
    geometry: TrackGeometry
    course: Course
    zones: tuple[ClippingZone, ...]
    gates: tuple[CourseGate, ...]
    initiation_s: float

    @property
    def track_id(self) -> str:
        return self.spec.track_id

    def edge_point(self, s: float, lateral: float) -> tuple[float, float]:
        f = self.geometry.frame(s)
        n = f.normal
        return (f.x + n.x * lateral, f.y + n.y * lateral)

    def course_direction(self) -> Literal["clockwise", "counterclockwise", "unspecified"]:
        if not self.spec.closed:
            return "unspecified"
        v = self.course.vertices
        area = 0.5 * float(np.sum(v[:, 0] * np.roll(v[:, 1], -1) - np.roll(v[:, 0], -1) * v[:, 1]))
        return "counterclockwise" if area > 0 else "clockwise"

    def to_track_map(self) -> TrackMap:
        left, right = self.course.boundary_polylines()
        c = self.course
        direction = self.course_direction()
        return TrackMap(
            track_id=self.spec.track_id, version=1, name=self.spec.name,
            boundaries=(
                TrackBoundary(boundary_id="left", kind=BoundaryKind.OUTER if direction ==
                              "clockwise" else BoundaryKind.INNER, points=to_pts(left),
                              closed=self.spec.closed),
                TrackBoundary(boundary_id="right", kind=BoundaryKind.INNER if direction ==
                              "clockwise" else BoundaryKind.OUTER, points=to_pts(right),
                              closed=self.spec.closed),
            ),
            clipping_zones=self.zones, gates=self.gates,
            centerline=to_pts(c.vertices), centerline_closed=self.spec.closed,
            centerline_width_left_m=tuple(float(w) for w in c.width_left),
            centerline_width_right_m=tuple(float(w) for w in c.width_right),
            nominal_width_m=self.spec.default_width_m,
            course_direction=direction,
            direction_confirmed=self.spec.closed,
            origin=DataOrigin.SYNTHETIC,
        )


def to_pts(arr: npt.NDArray[np.float64]) -> tuple[tuple[float, float], ...]:
    return tuple((float(x), float(y)) for x, y in arr)


def _band_polygon(track: TrackGeometry, s0: float, s1: float, lateral_outer: Callable[[float],
                  float], lateral_inner: Callable[[float], float]) -> tuple[tuple[float, float],
                                                                         ...]:
    n = max(2, math.ceil((s1 - s0) / SAMPLE_STEP_M))
    ss = [s0 + (s1 - s0) * j / n for j in range(n + 1)]
    outer = []
    inner = []
    for s in ss:
        f = track.frame(s)
        nv = f.normal
        lo, li = lateral_outer(s), lateral_inner(s)
        outer.append((f.x + nv.x * lo, f.y + nv.y * lo))
        inner.append((f.x + nv.x * li, f.y + nv.y * li))
    return tuple(outer + inner[::-1])


def build_track(spec: TrackSpec) -> SimTrack:
    geom = TrackGeometry(spec)
    try:
        course = geom.sample()
    except CourseValidationError as e:
        raise TrackValidationError(spec.track_id, e.issues) from e
    issues = validate_course(course)
    arcs = geom.arcs()
    zones: list[ClippingZone] = []
    for a in arcs:
        if abs(a.sweep_deg) < spec.outside_zone_min_sweep_deg:
            continue
        span = (a.s1 - a.s0) * spec.outside_zone_fraction
        z0, z1 = (a.s0 + a.s1) / 2 - span / 2, (a.s0 + a.s1) / 2 + span / 2
        out_sign = -a.sign  # outside of a left turn is the right side

        def outer(s: float, sg: int = out_sign) -> float:
            return sg * geom.frame(s).half_width

        def inner(s: float, sg: int = out_sign) -> float:
            return sg * (geom.frame(s).half_width - spec.outside_zone_depth_m)

        zones.append(ClippingZone(
            zone_id=f"oz-{a.arc_index}", kind=ClipKind.OUTSIDE_ZONE,
            polygon=_band_polygon(geom, z0, z1, outer, inner), target_part="rear",
            course_progress_start_m=z0, course_progress_end_m=z1, confirmed_by_operator=True))
    for k, ic in enumerate(spec.inside_clips):
        if not 0 <= ic.arc_index < len(arcs):
            issues.append(f"inside clip {k} references missing arc {ic.arc_index}")
            continue
        a = arcs[ic.arc_index]
        c = a.s0 + (a.s1 - a.s0) * ic.center_fraction
        z0, z1 = c - ic.length_m / 2, c + ic.length_m / 2
        sg = a.sign

        def ic_outer(s: float, sg: int = sg) -> float:
            return sg * geom.frame(s).half_width

        def ic_inner(s: float, sg: int = sg, d: float = ic.depth_m) -> float:
            return sg * (geom.frame(s).half_width - d)

        zones.append(ClippingZone(
            zone_id=f"ic-{k}", kind=ClipKind.INSIDE_CLIP,
            polygon=_band_polygon(geom, z0, z1, ic_outer, ic_inner),
            target_part="front", course_progress_start_m=max(z0, 0.0),
            course_progress_end_m=max(z1, 0.0), confirmed_by_operator=True))
    for z in zones:
        if not polygon_is_simple([Vec2(*p) for p in z.polygon]):
            issues.append(f"zone {z.zone_id} polygon is not simple")
    if not arcs:
        issues.append("track has no corners")
    if issues:
        raise TrackValidationError(spec.track_id, issues)

    def gate(gid: str, kind: GateKind, s: float) -> CourseGate:
        f = geom.frame(s)
        n = f.normal
        hw = f.half_width
        return CourseGate(gate_id=gid, kind=kind, p1=(f.x + n.x * hw, f.y + n.y * hw),
                          p2=(f.x - n.x * hw, f.y - n.y * hw), confirmed_by_operator=True)

    init_s = max(0.2, arcs[0].s0 - spec.initiation_lead_m)
    gates = (
        gate("start", GateKind.START, 0.0),
        gate("initiation", GateKind.INITIATION, init_s),
        gate("finish", GateKind.FINISH, 0.0 if spec.closed else geom.length),
    )
    return SimTrack(spec, geom, course, tuple(zones), gates, init_s)


# --- library ---------------------------------------------------------------------

def _point_symmetric(half: tuple[Primitive, ...]) -> tuple[Primitive, ...]:
    """half + half closes exactly when the half turns by 180° (point symmetry)."""
    return half + half


def _library() -> dict[str, TrackSpec]:
    specs = [
        TrackSpec("oval", "Oval", "Closed oval: two 180° left-hand corners.", True,
                  _point_symmetric((Straight(4.0), Arc(1.5, 180.0)))),
        TrackSpec("hairpin", "Technical hairpin",
                  "Open course; a tight 180° hairpin brings two straights within 0.6 m of "
                  "each other while they are ~2.8 m apart in progress.", False,
                  (Straight(4.0), Arc(0.9, 180.0), Straight(4.0), Arc(1.5, -90.0),
                   Straight(1.5)),
                  inside_clips=(InsideClipSpec(arc_index=0),)),
        TrackSpec("s_curve", "S-curve", "Open course: left, right, left with transitions.",
                  False, (Straight(2.5), Arc(1.6, 100.0), Arc(1.6, -120.0), Arc(2.0, 70.0),
                          Straight(2.0))),
        TrackSpec("sweeper", "Long sweeper", "Open course: one long 160° sweeping left.",
                  False, (Straight(3.0), Arc(4.0, 160.0), Straight(2.5)),
                  default_width_m=1.4),
        TrackSpec("variable_width", "Variable width", "Closed course whose width varies "
                  "between 1.6 m and 1.0 m.", True,
                  _point_symmetric((Straight(3.0, 1.6), Arc(2.0, 90.0, 1.6, 1.0),
                                    Straight(2.0, 1.0), Arc(1.6, 90.0, 1.0, 1.6)))),
        TrackSpec("technical", "Technical multi-corner",
                  "Closed course with left and right corners of different radii.", True,
                  _point_symmetric((Straight(2.5), Arc(1.2, 120.0), Straight(0.8),
                                    Arc(1.0, -60.0), Arc(1.1, 120.0)))),
    ]
    return {s.track_id: s for s in specs}


TRACK_LIBRARY: dict[str, TrackSpec] = _library()


def procedural_spec(seed: int, max_attempts: int = 500) -> TrackSpec:
    """Seeded random closed course (point-symmetric construction, validated)."""
    rng = stream(seed, "procedural-track")
    for _attempt in range(max_attempts):
        prims: list[Primitive] = []
        turn = 0.0
        for _ in range(int(rng.integers(2, 4))):
            prims.append(Straight(float(rng.uniform(0.8, 3.0))))
            sweep = float(rng.uniform(40.0, 130.0)) * (1 if rng.random() < 0.7 else -1)
            prims.append(Arc(float(rng.uniform(1.0, 3.0)), sweep))
            turn += sweep
        remaining = 180.0 - turn
        if not 30.0 <= abs(remaining) <= 200.0:
            continue
        prims.append(Arc(float(rng.uniform(1.0, 2.5)), remaining))
        spec = TrackSpec(f"procedural-{seed}", f"Procedural #{seed}",
                         f"Seeded random closed course (seed {seed}).", True,
                         _point_symmetric(tuple(prims)), metadata={"seed": str(seed)})
        try:
            build_track(spec)
        except TrackValidationError:
            continue
        return spec
    raise TrackValidationError(f"procedural-{seed}", ["no valid layout found"])


def get_track(track_id: str, seed: int = 0) -> SimTrack:
    if track_id == "procedural":
        return build_track(procedural_spec(seed))
    if track_id not in TRACK_LIBRARY:
        raise KeyError(f"unknown track {track_id!r}; choose from "
                       f"{', '.join([*TRACK_LIBRARY, 'procedural'])}")
    return build_track(TRACK_LIBRARY[track_id])
