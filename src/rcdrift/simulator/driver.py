"""Turn a track + driving style into prescribed line, sideslip and progress profiles.

These are DEMONSTRATION trajectories, not optimised or approved "perfect lines". The
line keeps the car towards the outside of each corner; the drift angle follows the
corner direction with smooth initiation and transitions.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np

from rcdrift.simulator.profiles import RampProgress, SmoothProfile
from rcdrift.simulator.tracks import ArcInfo, SimTrack

START_BEHIND_GATE_M = 0.6  # open courses: cars start this far behind the start gate


@dataclass(frozen=True, slots=True)
class DriverStyle:
    drift_angle_deg: float = 35.0
    outside_fraction: float = 0.45  # line offset towards the outside, as a fraction of half-width
    cruise_rate_mps: float = 2.0  # progress rate along the centreline
    accel_time_s: float = 1.0
    initiation_lead_m: float = 1.0
    transition_length_m: float = 0.8
    transition_delay_m: float = 0.0
    exit_length_m: float = 0.8
    laps: int = 1
    arc_angle_scale: dict[int, float] = field(default_factory=dict)
    arc_outside_fraction: dict[int, float] = field(default_factory=dict)

    def perturbed(self, rng: np.random.Generator, angle_sd_deg: float = 0.75,
                  fraction_sd: float = 0.01, rate_rel_sd: float = 0.015) -> DriverStyle:
        """Small, bounded, seeded driver-to-driver variation."""
        def bounded(sd: float) -> float:
            return float(np.clip(rng.normal(0.0, sd), -2 * sd, 2 * sd))
        return replace(
            self,
            drift_angle_deg=self.drift_angle_deg + bounded(angle_sd_deg),
            outside_fraction=self.outside_fraction + bounded(fraction_sd),
            cruise_rate_mps=self.cruise_rate_mps * (1.0 + bounded(rate_rel_sd)),
        )


def _arcs_over_laps(track: SimTrack, laps: int) -> list[tuple[ArcInfo, float]]:
    arcs = track.geometry.arcs()
    n_laps = max(1, laps) if track.spec.closed else 1
    return [(a, k * track.geometry.length) for k in range(n_laps) for a in arcs]


def line_profile(track: SimTrack, style: DriverStyle) -> SmoothProfile:
    """Lateral offset n(s) of the footprint centre from the centreline (+ = left)."""
    keys: list[tuple[float, float]] = [(0.0, 0.0)]
    items = _arcs_over_laps(track, style.laps)
    for idx, (a, off) in enumerate(items):
        frac = style.arc_outside_fraction.get(a.arc_index, style.outside_fraction)
        s0, s1 = a.s0 + off, a.s1 + off
        fracs = (0.25, 0.5, 0.75) if s1 - s0 > 2.5 else (0.5,)
        for f in fracs:
            s = s0 + (s1 - s0) * f
            hw = track.geometry.frame(s).half_width
            keys.append((s, -a.sign * frac * hw))
        if idx + 1 < len(items):
            nxt, noff = items[idx + 1]
            gap = (nxt.s0 + noff) - s1
            if gap > 1.5:
                keys.append((s1 + gap / 2, 0.0))
    if not track.spec.closed:
        last_end = items[-1][0].s1
        keys.append((max(track.geometry.length, last_end + 0.5), 0.0))
    return SmoothProfile.from_keys(keys, min_spacing=0.05)


def slip_profile(track: SimTrack, style: DriverStyle) -> SmoothProfile:
    """Prescribed sideslip beta(s) (rad). Sign follows the corner (+ for left corners)."""
    items = _arcs_over_laps(track, style.laps)
    plateaus: list[list[float]] = []  # [a, b, value]
    for a, off in items:
        scale = style.arc_angle_scale.get(a.arc_index, 1.0)
        plateaus.append([a.s0 + off, a.s1 + off,
                         a.sign * math.radians(style.drift_angle_deg * scale)])
    half = style.transition_length_m / 2
    for i in range(len(plateaus) - 1):
        cur, nxt = plateaus[i], plateaus[i + 1]
        if cur[2] * nxt[2] < 0:  # direction change -> transition through zero
            z = (cur[1] + nxt[0]) / 2 + style.transition_delay_m
            cur[1] = min(cur[1], z - half)
            nxt[0] = max(nxt[0], z + half)
    first_s = plateaus[0][0]
    init_s = max(0.05, first_s - style.initiation_lead_m)
    keys: list[tuple[float, float]] = [(0.0, 0.0), (init_s, 0.0)]
    for a_, b_, v in plateaus:
        if b_ - a_ < 0.1:
            keys.append(((a_ + b_) / 2, v))
        else:
            keys.extend([(a_, v), (b_, v)])
    keys.append((plateaus[-1][1] + style.exit_length_m, 0.0))
    return SmoothProfile.from_keys(keys, min_spacing=0.02)


def start_progress(track: SimTrack) -> float:
    return 0.0 if track.spec.closed else -START_BEHIND_GATE_M


def cruise_progress(track: SimTrack, style: DriverStyle, s0: float | None = None
                    ) -> RampProgress:
    return RampProgress(start_progress(track) if s0 is None else s0,
                        ((style.accel_time_s, style.cruise_rate_mps),))


def progress_with_stop(track: SimTrack, style: DriverStyle, stop_at_s: float,
                       decel_s: float, hold_s: float, resume: bool = True,
                       reverse_rate_mps: float = 0.0, reverse_s: float = 0.0) -> RampProgress:
    """Cruise, decelerate to rest starting at ``stop_at_s``, optionally reverse, resume."""
    base = cruise_progress(track, style)
    t_stop = base.time_at(stop_at_s)
    phases: list[tuple[float, float]] = [(style.accel_time_s, style.cruise_rate_mps)]
    cruise_dur = t_stop - style.accel_time_s
    if cruise_dur > 1e-6:
        phases.append((cruise_dur, style.cruise_rate_mps))
    phases.append((decel_s, 0.0))
    if hold_s > 0:
        phases.append((hold_s, 0.0))
    if reverse_rate_mps < 0 and reverse_s > 0:
        phases += [(0.5, reverse_rate_mps), (reverse_s, reverse_rate_mps), (0.5, 0.0),
                   (0.3, 0.0)]
    if resume:
        phases.append((style.accel_time_s, style.cruise_rate_mps))
    return RampProgress(base.s0, tuple(phases))
