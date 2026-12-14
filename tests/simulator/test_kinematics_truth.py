"""Ground-truth kinematics checked by methods independent of the simulator's formulas."""

import math

import pytest

from rcdrift.core.angles import signed_angle_difference
from rcdrift.core.footprint import VehicleGeometry
from rcdrift.core.geometry import Vec2
from rcdrift.core.kinematics import velocities_from_samples
from rcdrift.simulator.profiles import RampProgress, SmoothProfile
from rcdrift.simulator.run import SimulationConfig, frame_times_ns, simulate
from rcdrift.simulator.tracks import get_track
from rcdrift.simulator.vehicle import Appearance, VehicleSpec, evaluate

APP = Appearance((1, 0, 0), "x")


def _spec(progress: RampProgress, n: float, beta: float) -> VehicleSpec:
    return VehicleSpec("v", "v", "solo", VehicleGeometry.rc_drift_1_10(), APP, progress,
                       SmoothProfile.constant(n), SmoothProfile.constant(beta))


def test_constant_arc_closed_form() -> None:
    """On the oval's arc with constant offset n, rate u and slip beta:
    speed = u (1 - k n), yaw rate = k u (offset arc of radius R - n swept at k u)."""
    oval = get_track("oval").geometry
    arc = oval.arcs()[0]
    u, n, beta = 2.0, -0.3, math.radians(35)
    spec = _spec(RampProgress(arc.s0, (), start_rate=u), n, beta)
    k = 1 / arc.radius_m
    # sample mid-arc, away from the clothoid transitions at both joints
    spec = _spec(RampProgress((arc.s0 + arc.s1) / 2 - 0.8, (), start_rate=u), n, beta)
    smp = evaluate(spec, oval, 0.4)
    assert smp.speed == pytest.approx(u * (1 - k * n))
    assert smp.yaw_rate == pytest.approx(k * u)
    course = math.atan2(smp.velocity.y, smp.velocity.x)
    assert signed_angle_difference(smp.heading, course) == pytest.approx(beta)
    # centripetal acceleration of uniform circular motion: v^2 / (R - n)
    assert smp.acceleration.magnitude() == pytest.approx(smp.speed**2 / (arc.radius_m - n))


def _fd_error(fps: int) -> float:
    res = simulate(SimulationConfig("solo_reference", fps=fps, seed=1,
                                    include_observations=False))
    st = [f.vehicles[0].state for f in res.frames]
    # irregular sampling (keep 2 of every 5 frames) exercises non-uniform differencing
    idx = [i for i in range(len(st)) if i % 5 in (0, 2)]
    pos = [Vec2(*st[i].position_m) for i in idx]
    vel = velocities_from_samples(pos, [st[i].capture_ts_ns for i in idx])
    worst = 0.0
    for j in range(1, len(idx) - 1):
        v = st[idx[j]].velocity_mps
        assert v is not None
        worst = max(worst, (Vec2(*v) - vel[j]).magnitude())
    return worst


def test_velocity_matches_independent_numerical_differentiation() -> None:
    """Finite differences of exported positions converge to the exported velocity:
    the non-uniform central difference has O(dt) error, so doubling the rate
    roughly halves the discrepancy."""
    e240, e480 = _fd_error(240), _fd_error(480)
    assert e240 < 0.01
    assert e480 < 0.6 * e240


def test_state_conventions_hold_for_every_frame() -> None:
    res = simulate(SimulationConfig("solo_high_angle", track_id="technical", fps=30, seed=2,
                                    include_observations=False))
    for f in res.frames:
        v = f.vehicles[0]
        s = v.state
        assert s.heading_rad is not None and -math.pi <= s.heading_rad < math.pi
        if s.course_rad is not None:
            assert s.drift_angle_rad == pytest.approx(
                signed_angle_difference(s.heading_rad, s.course_rad), abs=1e-12)
            # forward motion: drift equals the prescribed slip (wrapped)
            assert s.drift_angle_rad == pytest.approx(
                signed_angle_difference(v.prescribed.slip_rad, 0.0), abs=1e-9)
        else:
            assert s.drift_angle_rad is None


def test_reverse_motion_and_near_zero_speed() -> None:
    res = simulate(SimulationConfig("solo_reverse", fps=60, seed=0,
                                    include_observations=False))
    rev = [f.vehicles[0] for f in res.frames if f.vehicles[0].moving_backward]
    assert rev, "the reverse scenario must contain backward motion"
    for v in rev:
        # moving backwards: course is opposite the line direction, so
        # drift = wrap(slip + pi); with the slip decaying to 0 it ends at +-180 deg
        assert v.state.drift_angle_rad is not None
        assert abs(signed_angle_difference(v.state.drift_angle_rad,
                                           v.prescribed.slip_rad + math.pi)) < 1e-9
    assert abs(abs(rev[-1].state.drift_angle_rad or 0.0) - math.pi) < math.radians(1)
    slow = [f.vehicles[0].state for f in res.frames
            if (f.vehicles[0].state.speed_mps or 0) < 0.15]
    assert slow and all(s.course_rad is None and s.drift_angle_rad is None for s in slow)


def test_frame_times_exact_and_shared_between_rates() -> None:
    t30, t60 = frame_times_ns(30, 2.0), frame_times_ns(60, 2.0)
    assert len(t30) == 61 and len(t60) == 121
    assert set(t30) <= set(t60)
    assert t60[1] == 16_666_667 and t30[1] == 33_333_333
    r30 = simulate(SimulationConfig("tandem_matched", fps=30, duration_s=2.0, seed=4,
                                    include_observations=False))
    r60 = simulate(SimulationConfig("tandem_matched", fps=60, duration_s=2.0, seed=4,
                                    include_observations=False))
    by_t = {f.sim_time_ns: f for f in r60.frames}
    for f in r30.frames:
        g = by_t[f.sim_time_ns]
        assert f.vehicles[0].state == g.vehicles[0].state  # rate-independent truth


def test_exact_derivatives_match_finite_differences_through_transitions() -> None:
    """Velocity, acceleration and yaw rate vs central differences of the exact
    position/heading at tiny dt, sampled densely across corner entries/exits."""
    tr = get_track("technical").geometry
    spec = VehicleSpec("v", "v", "solo", VehicleGeometry.rc_drift_1_10(), APP,
                       RampProgress(0.0, ((1.0, 2.5),)),
                       SmoothProfile(((0.0, -0.3), (4.0, 0.35), (9.0, -0.2))),
                       SmoothProfile(((0.0, 0.0), (3.0, 0.6), (8.0, -0.5))))
    h = 1e-5
    for t_s in [x / 37 for x in range(20, 250)]:
        m, c, p = evaluate(spec, tr, t_s - h), evaluate(spec, tr, t_s), evaluate(spec, tr, t_s + h)
        assert ((p.position - m.position) * (1 / (2 * h)) - c.velocity).magnitude() < 1e-5
        if abs(t_s - 1.0) > 1e-3:  # RampProgress acceleration steps at t = 1 s by design
            acc_fd = (p.position - c.position * 2 + m.position) * (1 / h**2)
            assert (acc_fd - c.acceleration).magnitude() < 2e-3
        yaw_fd = signed_angle_difference(p.heading, m.heading) / (2 * h)
        assert yaw_fd == pytest.approx(c.yaw_rate, abs=1e-5)
