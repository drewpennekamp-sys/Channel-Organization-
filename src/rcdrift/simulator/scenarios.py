"""Scenario library: solo and tandem runs with known, documented physical differences.

Scenarios create trajectories for testing measurement and future judging code. They do
NOT score runs or declare winners. The ``expected`` text of each scenario lists the
physical property it is designed to exhibit; tests verify these against ground truth.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from rcdrift.core.footprint import VehicleGeometry
from rcdrift.simulator.driver import (
    DriverStyle,
    cruise_progress,
    line_profile,
    progress_with_stop,
    slip_profile,
    start_progress,
)
from rcdrift.simulator.observations import (
    CorruptionConfig,
    IdentitySwapSpec,
    OcclusionSpec,
)
from rcdrift.simulator.profiles import FollowProgress, SmoothProfile
from rcdrift.simulator.rng import stream
from rcdrift.simulator.tracks import ArcInfo, SimTrack
from rcdrift.simulator.vehicle import Appearance, VehicleSpec

RED = Appearance((0.85, 0.10, 0.10), "livery-red")
BLUE = Appearance((0.10, 0.30, 0.90), "livery-blue")
WHITE_A = Appearance((0.92, 0.92, 0.92), "livery-white")
WHITE_B = Appearance((0.92, 0.92, 0.92), "livery-white")

DEFAULT_CORRUPTION = CorruptionConfig(position_sigma_m=0.01, heading_sigma_deg=2.0,
                                      timestamp_jitter_sigma_ms=1.0,
                                      frame_drop_probability=0.01)


class ScenarioError(ValueError):
    pass


@dataclass(frozen=True)
class ScenarioPlan:
    vehicles: tuple[VehicleSpec, ...]
    duration_s: float
    corruption: CorruptionConfig
    parameters: dict[str, float | str] = field(default_factory=dict)


@dataclass(frozen=True)
class ScenarioDefinition:
    scenario_id: str
    kind: str  # "solo" | "tandem"
    description: str
    expected: str
    default_track: str
    build: Callable[[SimTrack, int], ScenarioPlan]


# --- helpers -----------------------------------------------------------------------

def _arc(track: SimTrack, idx: int) -> ArcInfo:
    arcs = track.geometry.arcs()
    if idx >= len(arcs):
        raise ScenarioError(f"track {track.track_id!r} has only {len(arcs)} corner(s)")
    return arcs[idx]


def _style(seed: int, who: str, **overrides: object) -> DriverStyle:
    base = replace(DriverStyle(), **overrides)  # type: ignore[arg-type]
    return base.perturbed(stream(seed, f"driver-{who}"))


def _run_duration(track: SimTrack, style: DriverStyle, extra_m: float = 0.0) -> float:
    dist = (track.geometry.length * style.laps if track.spec.closed
            else track.geometry.length - start_progress(track) + 1.0) + extra_m
    return style.accel_time_s / 2 + dist / style.cruise_rate_mps + 0.5


def _solo(track: SimTrack, style: DriverStyle, line: SmoothProfile | None = None,
          slip: SmoothProfile | None = None, progress: object = None,
          duration: float | None = None, corruption: CorruptionConfig = DEFAULT_CORRUPTION,
          **params: float | str) -> ScenarioPlan:
    spec = VehicleSpec(
        "car-1", "Solo", "solo", VehicleGeometry.rc_drift_1_10(), RED,
        progress if progress is not None else cruise_progress(track, style),  # type: ignore[arg-type]
        line or line_profile(track, style), slip or slip_profile(track, style))
    return ScenarioPlan((spec,), duration or _run_duration(track, style), corruption,
                        dict(params))


def _transition_points(track: SimTrack) -> list[float]:
    arcs = track.geometry.arcs()
    return [(a.s1 + b.s0) / 2 for a, b in itertools.pairwise(arcs) if a.sign != b.sign]


# --- solo scenarios ----------------------------------------------------------------

def solo_reference(track: SimTrack, seed: int) -> ScenarioPlan:
    return _solo(track, _style(seed, "solo"))


def solo_wide(track: SimTrack, seed: int) -> ScenarioPlan:
    return _solo(track, _style(seed, "solo", outside_fraction=0.62), outside_fraction=0.62)


def solo_shallow(track: SimTrack, seed: int) -> ScenarioPlan:
    return _solo(track, _style(seed, "solo", outside_fraction=-0.15), outside_fraction=-0.15)


def solo_low_angle(track: SimTrack, seed: int) -> ScenarioPlan:
    return _solo(track, _style(seed, "solo", drift_angle_deg=15.0), drift_angle_deg=15.0)


def solo_high_angle(track: SimTrack, seed: int) -> ScenarioPlan:
    return _solo(track, _style(seed, "solo", drift_angle_deg=60.0), drift_angle_deg=60.0)


def solo_missed_zone(track: SimTrack, seed: int) -> ScenarioPlan:
    arc = _arc(track, 1 if len(track.geometry.arcs()) > 1 else 0)
    st = _style(seed, "solo", arc_outside_fraction={arc.arc_index: -0.1})
    return _solo(track, st, missed_arc_index=arc.arc_index)


def solo_late_transition(track: SimTrack, seed: int) -> ScenarioPlan:
    if not _transition_points(track):
        raise ScenarioError(f"track {track.track_id!r} has no direction change")
    return _solo(track, _style(seed, "solo", transition_delay_m=0.6), transition_delay_m=0.6)


def solo_straightening(track: SimTrack, seed: int) -> ScenarioPlan:
    st = _style(seed, "solo")
    arc = _arc(track, 0)
    mid = (arc.s0 + arc.s1) / 2
    slip = slip_profile(track, st).with_window(mid - 0.25, mid + 0.25, arc.sign *
                                               math.radians(2.0), 0.3)
    return _solo(track, st, slip=slip, straighten_from_m=mid - 0.25, straighten_to_m=mid + 0.25)


def solo_spinout(track: SimTrack, seed: int) -> ScenarioPlan:
    st = _style(seed, "solo")
    arc = _arc(track, 0)
    s_spin = arc.s0 + 0.6 * (arc.s1 - arc.s0)
    decel = 0.8
    prog = progress_with_stop(track, st, s_spin, decel_s=decel, hold_s=0.0, resume=False)
    stop_dist = st.cruise_rate_mps * decel / 2
    base = slip_profile(track, st)
    beta0 = base.value(s_spin)
    keys = [k for k in base.keys if k[0] < s_spin] + [
        (s_spin, beta0), (s_spin + 0.9 * stop_dist, beta0 + arc.sign * math.radians(150.0))]
    slip = SmoothProfile.from_keys(keys)
    dur = prog.time_at(s_spin) + decel + 1.5
    return _solo(track, st, slip=slip, progress=prog, duration=dur, spin_at_m=s_spin)


def solo_off_track(track: SimTrack, seed: int) -> ScenarioPlan:
    st = _style(seed, "solo")
    arc = _arc(track, 1 if len(track.geometry.arcs()) > 1 else 0)
    mid = (arc.s0 + arc.s1) / 2
    hw = track.geometry.frame(mid).half_width
    # 1.2 m ramps keep the excursion's peak acceleration near 1 g (0.6 m gave ~3.7 g)
    line = line_profile(track, st).with_window(mid - 0.2, mid + 0.2, -arc.sign * (hw + 0.15),
                                               1.2)
    return _solo(track, st, line=line, off_track_at_m=mid)


def _stop_location(track: SimTrack) -> float:
    first = track.geometry.arcs()[0]
    return max(0.3, min(first.s0 - 1.3, first.s0 / 2))


def solo_stop(track: SimTrack, seed: int) -> ScenarioPlan:
    st = _style(seed, "solo")
    s_stop = _stop_location(track)
    prog = progress_with_stop(track, st, s_stop, decel_s=0.6, hold_s=1.5)
    return _solo(track, st, progress=prog, duration=_run_duration(track, st) + 2.6,
                 stop_at_m=s_stop, hold_s=1.5)


def solo_reverse(track: SimTrack, seed: int) -> ScenarioPlan:
    st = _style(seed, "solo")
    s_stop = _stop_location(track)
    prog = progress_with_stop(track, st, s_stop, decel_s=0.6, hold_s=0.3,
                              reverse_rate_mps=-0.6, reverse_s=0.8)
    return _solo(track, st, progress=prog, duration=_run_duration(track, st) + 4.5,
                 stop_at_m=s_stop, reverse_rate_mps=-0.6)


# --- tandem scenarios --------------------------------------------------------------

def _tandem(track: SimTrack, seed: int, gap: SmoothProfile,
            chase_overrides: dict[str, object] | None = None,
            appearances: tuple[Appearance, Appearance] = (RED, BLUE),
            corruption: CorruptionConfig = DEFAULT_CORRUPTION,
            **params: float | str) -> ScenarioPlan:
    lead_style = _style(seed, "lead")
    chase_style = _style(seed, "chase", **(chase_overrides or {}))
    lead_prog = cruise_progress(track, lead_style)
    lead = VehicleSpec("car-lead", "Lead", "lead", VehicleGeometry.rc_drift_1_10(),
                       appearances[0], lead_prog, line_profile(track, lead_style),
                       slip_profile(track, lead_style))
    chase = VehicleSpec("car-chase", "Chase", "chase", VehicleGeometry.rc_drift_1_10(),
                        appearances[1], FollowProgress(lead_prog, gap),
                        line_profile(track, chase_style), slip_profile(track, chase_style))
    max_gap = max(v for _, v in gap.keys)
    dur = _run_duration(track, lead_style, extra_m=max_gap)
    return ScenarioPlan((lead, chase), dur, corruption, dict(params))


def tandem_matched(track: SimTrack, seed: int) -> ScenarioPlan:
    return _tandem(track, seed, SmoothProfile.constant(0.9), gap_m=0.9)


def tandem_far(track: SimTrack, seed: int) -> ScenarioPlan:
    return _tandem(track, seed, SmoothProfile.constant(3.0), gap_m=3.0)


def tandem_close(track: SimTrack, seed: int) -> ScenarioPlan:
    return _tandem(track, seed, SmoothProfile(((0.0, 0.9), (2.0, 0.55))), gap_m=0.55)


def tandem_cut(track: SimTrack, seed: int) -> ScenarioPlan:
    return _tandem(track, seed, SmoothProfile.constant(0.9),
                   {"outside_fraction": -0.15}, chase_outside_fraction=-0.15)


def tandem_wrong_angle(track: SimTrack, seed: int) -> ScenarioPlan:
    return _tandem(track, seed, SmoothProfile.constant(0.9), {"drift_angle_deg": 15.0},
                   chase_drift_angle_deg=15.0)


def tandem_late_transition(track: SimTrack, seed: int) -> ScenarioPlan:
    if not _transition_points(track):
        raise ScenarioError(f"track {track.track_id!r} has no direction change")
    return _tandem(track, seed, SmoothProfile.constant(0.9), {"transition_delay_m": 0.6},
                   chase_transition_delay_m=0.6)


def tandem_contact(track: SimTrack, seed: int) -> ScenarioPlan:
    t_c = 3.0
    gap = SmoothProfile(((0.0, 0.9), (t_c - 0.6, 0.9), (t_c, 0.33), (t_c + 0.4, 0.33),
                         (t_c + 1.0, 0.9)))
    return _tandem(track, seed, gap, min_gap_m=0.33, contact_time_s=t_c)


def tandem_similar_cars(track: SimTrack, seed: int) -> ScenarioPlan:
    return _tandem(track, seed, SmoothProfile.constant(0.9), appearances=(WHITE_A, WHITE_B),
                   gap_m=0.9)


def tandem_missing_observations(track: SimTrack, seed: int) -> ScenarioPlan:
    corr = DEFAULT_CORRUPTION.model_copy(update={
        "occlusions": (OcclusionSpec(vehicle_id="car-chase", start_s=2.0, end_s=2.8),),
        "missing_probability": 0.03})
    return _tandem(track, seed, SmoothProfile.constant(0.9), corruption=corr,
                   occlusion_start_s=2.0, occlusion_end_s=2.8)


def tandem_identity_ambiguity(track: SimTrack, seed: int) -> ScenarioPlan:
    corr = DEFAULT_CORRUPTION.model_copy(update={
        "identity_swaps": (IdentitySwapSpec(start_s=2.5, end_s=3.1),),
        "ambiguity_distance_m": 0.15})
    return _tandem(track, seed, SmoothProfile(((0.0, 0.9), (2.0, 0.5))),
                   appearances=(WHITE_A, WHITE_B), corruption=corr, swap_start_s=2.5,
                   swap_end_s=3.1)


SCENARIOS: dict[str, ScenarioDefinition] = {d.scenario_id: d for d in [
    ScenarioDefinition("solo_reference", "solo", "Demonstration reference run (not an "
                       "approved ideal line).", "stays on track; rear enters every outside "
                       "zone; drift ~35°", "s_curve", solo_reference),
    ScenarioDefinition("solo_wide", "solo", "Line pushed further to the outside.",
                       "outward line offset ~0.10 m larger than reference at corner mids",
                       "s_curve", solo_wide),
    ScenarioDefinition("solo_shallow", "solo", "Line kept towards the inside.",
                       "rear never reaches the outside zones", "s_curve", solo_shallow),
    ScenarioDefinition("solo_low_angle", "solo", "Insufficient drift angle.",
                       "corner drift ~15° instead of ~35°", "s_curve", solo_low_angle),
    ScenarioDefinition("solo_high_angle", "solo", "Excessive drift angle.",
                       "corner drift ~60°", "s_curve", solo_high_angle),
    ScenarioDefinition("solo_missed_zone", "solo", "Line pulled inside at one corner.",
                       "one outside zone (corner 1) is never entered", "s_curve",
                       solo_missed_zone),
    ScenarioDefinition("solo_late_transition", "solo", "Direction change delayed 0.6 m.",
                       "drift sign change occurs ~0.6 m later than reference", "s_curve",
                       solo_late_transition),
    ScenarioDefinition("solo_straightening", "solo", "Drift angle collapses mid-corner.",
                       "|drift| < 5° while moving inside corner 0", "s_curve",
                       solo_straightening),
    ScenarioDefinition("solo_spinout", "solo", "Rotation past 90° then stop.",
                       "|drift| > 90°, then speed -> 0", "s_curve", solo_spinout),
    ScenarioDefinition("solo_off_track", "solo", "Excursion past the outside edge.",
                       "footprint leaves the track at corner 1", "s_curve", solo_off_track),
    ScenarioDefinition("solo_stop", "solo", "Stops for 1.5 s on the entry straight.",
                       "speed 0 for ~1.5 s, then resumes", "s_curve", solo_stop),
    ScenarioDefinition("solo_reverse", "solo", "Stops and reverses on the entry straight.",
                       "moves backwards (drift ~180°) then resumes", "s_curve", solo_reverse),
    ScenarioDefinition("tandem_matched", "tandem", "Chase 0.9 m of progress behind, same "
                       "line and angle.", "steady gap; similar drift angles", "s_curve",
                       tandem_matched),
    ScenarioDefinition("tandem_far", "tandem", "Chase 3.0 m behind.", "large gap",
                       "s_curve", tandem_far),
    ScenarioDefinition("tandem_close", "tandem", "Chase closes to 0.55 m.",
                       "small footprint separation without overlap", "s_curve",
                       tandem_close),
    ScenarioDefinition("tandem_cut", "tandem", "Chase takes an inside line.",
                       "chase line offset towards the inside of corners", "s_curve",
                       tandem_cut),
    ScenarioDefinition("tandem_wrong_angle", "tandem", "Chase holds ~15° instead of ~35°.",
                       "chase |drift| ~20° lower than lead in corners", "s_curve",
                       tandem_wrong_angle),
    ScenarioDefinition("tandem_late_transition", "tandem", "Chase transitions 0.6 m late.",
                       "chase drift sign change later in progress than lead", "s_curve",
                       tandem_late_transition),
    ScenarioDefinition("tandem_contact", "tandem", "Gap briefly 0.33 m (< car length).",
                       "footprints geometrically intersect around t=3 s (not proof of real "
                       "contact)", "s_curve", tandem_contact),
    ScenarioDefinition("tandem_similar_cars", "tandem", "Identical-looking cars.",
                       "appearance signatures indistinguishable", "s_curve",
                       tandem_similar_cars),
    ScenarioDefinition("tandem_missing_observations", "tandem", "Chase occluded 2.0–2.8 s.",
                       "no chase observations during the occlusion; ground truth complete",
                       "s_curve", tandem_missing_observations),
    ScenarioDefinition("tandem_identity_ambiguity", "tandem", "Look-alike cars close "
                       "together with an observed label swap at 2.5–3.1 s.",
                       "observed labels swapped and identity confidence lowered in that "
                       "window", "s_curve", tandem_identity_ambiguity),
]}


def get_scenario(scenario_id: str) -> ScenarioDefinition:
    if scenario_id not in SCENARIOS:
        raise KeyError(f"unknown scenario {scenario_id!r}; run 'rcdrift simulate "
                       "--list-scenarios'")
    return SCENARIOS[scenario_id]
