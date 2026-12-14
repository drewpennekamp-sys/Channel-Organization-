"""Prescribed profiles with exact analytic derivatives.

- ``SmoothProfile``: keyframed value(x) with quintic "smootherstep" blends (C2), used for
  lateral line offset n(s) and sideslip beta(s) as functions of course progress, and for
  tandem gaps g(t) as functions of time.
- ``RampProgress``: progress s(t) with piecewise-linear progress rate (exact s, ds/dt,
  d2s/dt2), used to prescribe acceleration, cruising, stopping and reversing.
- ``FollowProgress``: s_chase(t) = s_lead(t) - g(t).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


def _smootherstep(x: float) -> tuple[float, float, float]:
    """h, h', h'' of 6x^5 - 15x^4 + 10x^3 on [0, 1]."""
    h = x * x * x * (x * (6.0 * x - 15.0) + 10.0)
    d1 = 30.0 * x * x * (x - 1.0) ** 2
    d2 = 60.0 * x * (x - 1.0) * (2.0 * x - 1.0)
    return h, d1, d2


@dataclass(frozen=True, slots=True)
class SmoothProfile:
    """Piecewise quintic interpolation through keyframes; constant outside the range."""

    keys: tuple[tuple[float, float], ...]

    def __post_init__(self) -> None:
        if not self.keys:
            raise ValueError("a profile needs at least one keyframe")
        for x, v in self.keys:
            if not (math.isfinite(x) and math.isfinite(v)):
                raise ValueError("keyframes must be finite")
        xs = [k[0] for k in self.keys]
        if any(b <= a for a, b in itertools.pairwise(xs)):
            raise ValueError("keyframe positions must strictly increase")

    @staticmethod
    def constant(value: float) -> SmoothProfile:
        return SmoothProfile(((0.0, value),))

    @staticmethod
    def from_keys(keys: Sequence[tuple[float, float]], min_spacing: float = 1e-3
                  ) -> SmoothProfile:
        """Sort keys and drop any closer than ``min_spacing`` to the previous kept key."""
        out: list[tuple[float, float]] = []
        for x, v in sorted(keys, key=lambda k: k[0]):
            if out and x - out[-1][0] < min_spacing:
                continue
            out.append((float(x), float(v)))
        return SmoothProfile(tuple(out))

    def eval(self, x: float) -> tuple[float, float, float]:
        """(value, d/dx, d2/dx2) at x."""
        keys = self.keys
        if x <= keys[0][0]:
            return keys[0][1], 0.0, 0.0
        if x >= keys[-1][0]:
            return keys[-1][1], 0.0, 0.0
        lo, hi = 0, len(keys) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if keys[mid][0] <= x:
                lo = mid
            else:
                hi = mid
        (x0, v0), (x1, v1) = keys[lo], keys[hi]
        span = x1 - x0
        h, d1, d2 = _smootherstep((x - x0) / span)
        dv = v1 - v0
        return v0 + dv * h, dv * d1 / span, dv * d2 / (span * span)

    def value(self, x: float) -> float:
        return self.eval(x)[0]

    def with_window(self, x_a: float, x_b: float, value: float, ramp: float) -> SmoothProfile:
        """Replace the profile on [x_a, x_b] by ``value``, blending over ``ramp`` each side."""
        if x_b < x_a or ramp <= 0:
            raise ValueError("need x_a <= x_b and ramp > 0")
        lo, hi = x_a - ramp, x_b + ramp
        kept = [k for k in self.keys if not (lo <= k[0] <= hi)]
        new = [(lo, self.value(lo)), (x_a, value), (x_b, value), (hi, self.value(hi))]
        return SmoothProfile.from_keys(kept + new)

    def shifted(self, dx: float) -> SmoothProfile:
        return SmoothProfile(tuple((x + dx, v) for x, v in self.keys))

    def scaled(self, factor: float) -> SmoothProfile:
        return SmoothProfile(tuple((x, v * factor) for x, v in self.keys))


class ProgressProfile(Protocol):
    def eval(self, t: float) -> tuple[float, float, float]:
        """(s, ds/dt, d2s/dt2) at time t seconds (t >= 0)."""
        ...


@dataclass(frozen=True, slots=True)
class RampProgress:
    """Progress with a piecewise-linear rate.

    ``phases`` are (duration_s, end_rate_mps): the rate ramps linearly from the previous
    rate to ``end_rate`` over ``duration``. After the last phase the rate stays constant.
    Negative rates move backwards along the course (reverse driving).
    """

    s0: float
    phases: tuple[tuple[float, float], ...]
    start_rate: float = 0.0

    def __post_init__(self) -> None:
        if not math.isfinite(self.s0) or not math.isfinite(self.start_rate):
            raise ValueError("s0 and start_rate must be finite")
        for d, r in self.phases:
            if not (d > 0 and math.isfinite(d) and math.isfinite(r)):
                raise ValueError("phase durations must be positive and finite")

    def _breakpoints(self) -> list[tuple[float, float, float]]:
        pts = [(0.0, self.s0, self.start_rate)]
        for d, r in self.phases:
            t, s, u = pts[-1]
            pts.append((t + d, s + 0.5 * (u + r) * d, r))
        return pts

    def eval(self, t: float) -> tuple[float, float, float]:
        if t < 0:
            raise ValueError("t must be >= 0")
        pts = self._breakpoints()
        for (t0, s0, u0), (t1, _s1, u1) in itertools.pairwise(pts):
            if t < t1:
                a = (u1 - u0) / (t1 - t0)
                tau = t - t0
                return s0 + u0 * tau + 0.5 * a * tau * tau, u0 + a * tau, a
        t_end, s_end, u_end = pts[-1]
        return s_end + u_end * (t - t_end), u_end, 0.0

    def time_at(self, s_target: float, t_max: float = 3600.0) -> float:
        """Earliest t with s(t) >= s_target. Only for profiles that never reverse."""
        if self.start_rate < 0 or any(r < 0 for _, r in self.phases):
            raise ValueError("time_at requires a non-reversing profile")
        if self.eval(0.0)[0] >= s_target:
            return 0.0
        if self.eval(t_max)[0] < s_target:
            raise ValueError(f"progress {s_target} is never reached")
        lo, hi = 0.0, t_max
        for _ in range(100):
            mid = 0.5 * (lo + hi)
            if self.eval(mid)[0] >= s_target:
                hi = mid
            else:
                lo = mid
        return hi


@dataclass(frozen=True, slots=True)
class FollowProgress:
    """Chase progress = leader progress minus a time-varying gap g(t) (metres)."""

    leader: ProgressProfile
    gap: SmoothProfile

    def eval(self, t: float) -> tuple[float, float, float]:
        s, u, a = self.leader.eval(t)
        g, gd, gdd = self.gap.eval(t)
        return s - g, u - gd, a - gdd
