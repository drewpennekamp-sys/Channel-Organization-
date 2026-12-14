"""Each scenario must exhibit the property it exists to test (measured from ground truth).

No scores, rankings or winners are computed anywhere in the simulator.
"""

import math
from functools import cache

import pytest

from rcdrift.contracts import MeasurementEventKind as K
from rcdrift.simulator.run import SimulationConfig, SimulationResult, simulate
from rcdrift.simulator.scenarios import SCENARIOS, ScenarioError, get_scenario
from rcdrift.simulator.tracks import TRACK_LIBRARY


@cache
def run(sid: str, track: str | None = None) -> SimulationResult:
    return simulate(SimulationConfig(sid, track_id=track, fps=30, seed=0))


def kinds(r: SimulationResult) -> set[K]:
    return {e.kind for e in r.events}


def zones(r: SimulationResult, role: str | None = None) -> set[str]:
    return {z for f in r.frames for v in f.vehicles if role in (None, v.role)
            for z in v.zones_occupied}


def off_frames(r: SimulationResult) -> int:
    return sum(1 for f in r.frames for v in f.vehicles if not v.inside_track)


def min_gap(r: SimulationResult) -> float:
    return min(p.footprint_distance_m for f in r.frames for p in f.pairs)


def max_abs_drift_deg(r: SimulationResult, role: str) -> float:
    return max(abs(math.degrees(v.state.drift_angle_rad)) for f in r.frames
               for v in f.vehicles if v.role == role and v.state.drift_angle_rad is not None)


def test_library_size_and_metadata() -> None:
    solo = [s for s in SCENARIOS.values() if s.kind == "solo"]
    tandem = [s for s in SCENARIOS.values() if s.kind == "tandem"]
    assert len(solo) >= 12 and len(tandem) >= 10
    for s in SCENARIOS.values():
        assert s.description and s.expected and s.default_track
    with pytest.raises(KeyError):
        get_scenario("nope")


def test_reference_run_is_clean() -> None:
    r = run("solo_reference")
    assert off_frames(r) == 0 and zones(r) == {"oz-0", "oz-1", "oz-2"}
    assert K.BOUNDARY_VIOLATION_START not in kinds(r)
    assert 30 < max_abs_drift_deg(r, "solo") < 40


def test_line_variants() -> None:
    assert zones(run("solo_shallow")) == set()
    assert "oz-1" not in zones(run("solo_missed_zone"))
    assert {"oz-0", "oz-2"} <= zones(run("solo_missed_zone"))
    assert off_frames(run("solo_off_track")) > 0
    assert K.BOUNDARY_VIOLATION_START in kinds(run("solo_off_track"))


def test_angle_variants() -> None:
    assert max_abs_drift_deg(run("solo_low_angle"), "solo") < 20
    assert max_abs_drift_deg(run("solo_high_angle"), "solo") > 55


def test_failure_modes() -> None:
    assert {K.SPIN_THRESHOLD_EXCEEDED, K.STOPPED} <= kinds(run("solo_spinout"))
    assert K.STOPPED in kinds(run("solo_stop"))
    assert {K.REVERSE_MOTION_START, K.REVERSE_MOTION_END} <= kinds(run("solo_reverse"))


def test_tandem_proximity_ordering() -> None:
    far, matched, close = (min_gap(run(s)) for s in ("tandem_far", "tandem_matched",
                                                       "tandem_close"))
    assert far > matched > close > 0
    assert min_gap(run("tandem_contact")) == 0.0
    assert {K.FOOTPRINT_OVERLAP_START, K.FOOTPRINT_OVERLAP_END} <= kinds(run("tandem_contact"))
    assert K.FOOTPRINT_OVERLAP_START not in kinds(run("tandem_matched"))


def test_tandem_chase_variants() -> None:
    assert zones(run("tandem_cut"), "chase") == set()
    assert zones(run("tandem_cut"), "lead") == {"oz-0", "oz-1", "oz-2"}
    assert max_abs_drift_deg(run("tandem_wrong_angle"), "chase") < 20
    assert max_abs_drift_deg(run("tandem_wrong_angle"), "lead") > 30


def test_tandem_observation_scenarios() -> None:
    r = run("tandem_missing_observations")
    assert r.corruption_log is not None
    assert any(why == "occlusion" for _, _, why in r.corruption_log.missing)
    amb = run("tandem_identity_ambiguity")
    assert amb.corruption_log is not None and amb.corruption_log.swapped_frames
    assert any(o.identity_confidence <= 0.5 for f in amb.observations for o in f.observations)


@pytest.mark.parametrize("track_id", [*TRACK_LIBRARY, "procedural"])
def test_reference_and_tandem_run_on_every_track(track_id: str) -> None:
    for sid in ("solo_reference", "tandem_matched"):
        r = simulate(SimulationConfig(sid, track_id=track_id, fps=20, seed=3,
                                      include_observations=False))
        assert off_frames(r) == 0
        assert r.feasibility.min_metric_factor > 0.5


def test_scenario_needing_more_corners_fails_explicitly() -> None:
    with pytest.raises((ScenarioError, ValueError)):
        simulate(SimulationConfig("solo_late_transition", track_id="sweeper", fps=10))


def test_no_scores_or_winners_anywhere() -> None:
    r = run("tandem_matched")
    blob = r.frames[0].model_dump_json() + "".join(e.model_dump_json() for e in r.events)
    for word in ("score", "winner", "ranking", "verdict"):
        assert word not in blob.lower()


@pytest.mark.parametrize("sid", sorted(SCENARIOS))
def test_reported_plausibility_envelope(sid: str) -> None:
    """Regression guard on the reported (not enforced) kinematic envelope. The values
    are plausibility bounds for a 1/10 RC drift car, not a physics validation."""
    f = run(sid).feasibility
    assert f.min_metric_factor > 0.9
    assert f.max_acceleration_mps2 < 16.0
    assert f.max_speed_mps < 6.0  # 1/10 drift cars on small tracks: ~2-6 m/s
    if sid != "solo_spinout":
        assert f.max_abs_slip_deg <= 70.0
    else:
        assert f.max_abs_slip_deg > 90.0
