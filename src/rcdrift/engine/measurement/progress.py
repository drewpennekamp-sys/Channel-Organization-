"""Progress-constrained course-progress tracking.

Nearest-point projection alone is unsafe: on a hairpin, two straights can be physically
close but far apart in progress, so a noisy or off-track position can "teleport" a car
to the other straight. This tracker:

1. Searches only a window [s_prev - v_rev*dt - m, s_prev + v_fwd*dt + m] that a car can
   physically reach since its last trusted fix.
2. Compares the windowed match with the global nearest section. If the global match is
   a different section and clearly closer, the conflict is reported (UNCERTAIN) instead
   of silently jumping or silently ignoring it.
3. After ``lost_after_uncertain`` consecutive uncertain updates the track becomes LOST
   (no progress value). Re-acquisition requires an unambiguous global match inside the
   track corridor. Missing positions never produce a progress value.

Confidence values are heuristic (documented in docs/simulator.md), not calibrated.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from rcdrift.contracts import (
    CourseProgressEstimate,
    DataOrigin,
    ProgressStatus,
    TimeDomain,
)
from rcdrift.core.course import Course, CourseProjection
from rcdrift.core.geometry import Vec2
from rcdrift.core.units import ns_to_s


@dataclass(frozen=True, slots=True)
class ProgressTrackerConfig:
    max_forward_speed_mps: float = 8.0
    max_reverse_speed_mps: float = 3.0
    window_margin_m: float = 0.3
    max_lateral_excess_m: float = 0.3  # distance beyond a track edge still trusted
    ambiguity_margin_m: float = 0.15  # candidates within this of the best are ambiguous
    section_separation_m: float = 1.0  # min progress gap for "a different section"
    lost_after_uncertain: int = 8
    max_gap_s: float = 2.0  # longer gaps force re-acquisition

    def __post_init__(self) -> None:
        for name in ("max_forward_speed_mps", "max_reverse_speed_mps", "window_margin_m",
                     "section_separation_m", "max_gap_s"):
            v = getattr(self, name)
            if not (math.isfinite(v) and v > 0):
                raise ValueError(f"{name} must be positive and finite")
        if self.lost_after_uncertain < 1:
            raise ValueError("lost_after_uncertain must be >= 1")


@dataclass(frozen=True, slots=True)
class ProgressUpdate:
    status: ProgressStatus
    progress_m: float | None  # cumulative (laps included); None unless trusted enough
    course_s: float | None  # position on the course, wrapped for closed courses
    lap: int
    lateral_offset_m: float | None
    confidence: float
    global_conflict: bool  # global nearest section disagreed with the windowed match
    rejected_global_s: float | None
    reasons: tuple[str, ...] = field(default=())

    def to_contract(self, vehicle_track_id: str, capture_ts_ns: int, time_domain: TimeDomain,
                    origin: DataOrigin) -> CourseProgressEstimate:
        prog = self.progress_m if self.progress_m is None or self.progress_m >= 0 else None
        status = self.status
        if status is ProgressStatus.LOCKED and prog is None:
            status = ProgressStatus.OFF_COURSE
        return CourseProgressEstimate(
            vehicle_track_id=vehicle_track_id, capture_ts_ns=capture_ts_ns,
            time_domain=time_domain, status=status, progress_m=prog, lap=max(self.lap, 0),
            lateral_offset_m=self.lateral_offset_m, confidence=self.confidence, origin=origin,
        )


class ProgressTracker:
    def __init__(self, course: Course, config: ProgressTrackerConfig | None = None,
                 initial_progress_m: float | None = None) -> None:
        self.course = course
        self.config = config or ProgressTrackerConfig()
        self._s_unwrapped: float | None = initial_progress_m
        self._hint = initial_progress_m is not None
        self._last_fix_ns: int | None = None
        self._last_ns: int | None = None
        self._uncertain = 0
        self._lost = False

    # -- helpers --------------------------------------------------------------------
    def _excess(self, proj: CourseProjection) -> float:
        wl = self.course.width_left_at(proj.s)
        wr = self.course.width_right_at(proj.s)
        return max(0.0, proj.lateral_offset - wl, -proj.lateral_offset - wr)

    def _unwrap(self, s_wrapped: float) -> float:
        assert self._s_unwrapped is not None
        if not self.course.closed:
            return s_wrapped
        L = self.course.length  # noqa: N806
        prev_w = self._s_unwrapped % L
        delta = (s_wrapped - prev_w + L / 2) % L - L / 2
        return self._s_unwrapped + delta

    def _result(self, status: ProgressStatus, proj: CourseProjection | None,
                conflict: bool, rejected: float | None, reasons: list[str]) -> ProgressUpdate:
        if proj is None or self._s_unwrapped is None:
            return ProgressUpdate(status, None, None, 0, None, 0.0, conflict, rejected,
                                  tuple(reasons))
        lap = math.floor(self._s_unwrapped / self.course.length) if self.course.closed else 0
        excess = self._excess(proj)
        if status is ProgressStatus.LOCKED:
            conf = 0.95 if excess == 0.0 else 0.7
        elif status is ProgressStatus.UNCERTAIN:
            conf = 0.4
        else:
            conf = 0.2
        progress: float | None = self._s_unwrapped
        if status is ProgressStatus.OFF_COURSE:
            progress = None
        return ProgressUpdate(status, progress, proj.s, lap, proj.lateral_offset, conf,
                              conflict, rejected, tuple(reasons))

    def _acquire(self, pos: Vec2, t_ns: int) -> ProgressUpdate:
        cfg = self.config
        cands = self.course.section_candidates(pos, cfg.section_separation_m)
        best = cands[0]
        proj = self.course.project(pos)
        ambiguous = len(cands) > 1 and cands[1].distance - best.distance <= cfg.ambiguity_margin_m
        excess = self._excess(proj)
        if ambiguous or excess > cfg.max_lateral_excess_m:
            reasons = ["ambiguous: several course sections fit"] if ambiguous else []
            if excess > cfg.max_lateral_excess_m:
                reasons.append(f"position {excess:.2f} m outside the track")
            self._lost = True
            return ProgressUpdate(ProgressStatus.LOST, None, None, 0, None, 0.0,
                                  ambiguous, cands[1].s if ambiguous else None, tuple(reasons))
        self._s_unwrapped = proj.s
        self._last_fix_ns = t_ns
        self._uncertain = 0
        self._lost = False
        status = ProgressStatus.OFF_COURSE if (proj.before_start or proj.after_end) \
            else ProgressStatus.LOCKED
        return self._result(status, proj, False, None, ["acquired"])

    # -- public API -----------------------------------------------------------------
    def update(self, position: Vec2 | None, t_ns: int) -> ProgressUpdate:
        if self._last_ns is not None and t_ns <= self._last_ns:
            raise ValueError("timestamps must strictly increase")
        self._last_ns = t_ns
        cfg = self.config
        if position is None:
            if self._s_unwrapped is None or self._lost:
                return ProgressUpdate(ProgressStatus.LOST, None, None, 0, None, 0.0, False,
                                      None, ("no measurement",))
            self._uncertain += 1
            if self._uncertain >= cfg.lost_after_uncertain:
                self._lost = True
                return ProgressUpdate(ProgressStatus.LOST, None, None, 0, None, 0.0, False,
                                      None, ("no measurement; lost",))
            return ProgressUpdate(ProgressStatus.UNCERTAIN, None, None, 0, None, 0.0, False,
                                  None, ("no measurement",))

        if self._s_unwrapped is None or self._lost:
            return self._acquire(position, t_ns)
        if self._last_fix_ns is None:
            if not self._hint:
                return self._acquire(position, t_ns)
            dt = 0.0
        else:
            dt = ns_to_s(t_ns - self._last_fix_ns)
        if dt > cfg.max_gap_s:
            self._lost = True
            return self._acquire(position, t_ns)

        s_prev = self._s_unwrapped
        lo = s_prev - cfg.max_reverse_speed_mps * dt - cfg.window_margin_m
        hi = s_prev + cfg.max_forward_speed_mps * dt + cfg.window_margin_m
        proj = self.course.project(position, lo, hi)
        reasons: list[str] = []
        uncertain = False
        if proj.at_window_edge:
            uncertain = True
            reasons.append("match at the edge of the plausible-motion window")
        excess = self._excess(proj)
        if excess > cfg.max_lateral_excess_m:
            uncertain = True
            reasons.append(f"position {excess:.2f} m outside the track")
        glob = self.course.project(position)
        conflict = False
        rejected: float | None = None
        sep = self.course.s_distance(glob.s, proj.s)
        if sep > cfg.section_separation_m and glob.distance + cfg.ambiguity_margin_m \
                < proj.distance:
            conflict, uncertain, rejected = True, True, glob.s
            reasons.append(f"nearer course section at s={glob.s:.2f} m rejected as "
                           "physically unreachable")

        self._s_unwrapped = self._unwrap(proj.s)
        if uncertain:
            self._uncertain += 1
            if self._uncertain >= cfg.lost_after_uncertain:
                self._lost = True
                reasons.append("lost after repeated uncertainty")
                return ProgressUpdate(ProgressStatus.LOST, None, None, 0, None, 0.0, conflict,
                                      rejected, tuple(reasons))
            return self._result(ProgressStatus.UNCERTAIN, proj, conflict, rejected, reasons)
        self._uncertain = 0
        self._last_fix_ns = t_ns
        if proj.before_start or proj.after_end:
            return self._result(ProgressStatus.OFF_COURSE, proj, False, None,
                                ["outside the open course's start/end"])
        return self._result(ProgressStatus.LOCKED, proj, False, None, reasons)
