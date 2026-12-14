import math

import numpy as np
import pytest

from rcdrift.contracts import TrackMap
from rcdrift.core.angles import signed_angle_difference
from rcdrift.core.geometry import Vec2
from rcdrift.core.polygon import point_in_polygon, polygon_is_simple
from rcdrift.interfaces import course_from_track_map
from rcdrift.simulator.tracks import (
    TRACK_LIBRARY,
    Arc,
    Straight,
    TrackSpec,
    TrackValidationError,
    build_track,
    get_track,
    procedural_spec,
)

ALL = [*TRACK_LIBRARY, "procedural"]


@pytest.mark.parametrize("track_id", ALL)
def test_library_tracks_are_valid_and_complete(track_id: str) -> None:
    t = get_track(track_id, seed=5)
    assert t.track_id and t.spec.name
    assert len(t.geometry.arcs()) >= 1
    gate_ids = {g.gate_id for g in t.gates}
    assert {"start", "finish", "initiation"} <= gate_ids
    assert t.zones, "every track gets judging zones"
    for z in t.zones:
        assert polygon_is_simple([Vec2(*p) for p in z.polygon])
    tm = t.to_track_map()
    assert TrackMap.model_validate_json(tm.model_dump_json()) == tm
    assert tm.origin is not None and tm.origin.value == "synthetic"
    # the shared Course rebuilt from the public TrackMap matches the simulator's
    c2 = course_from_track_map(tm)
    assert c2.length == pytest.approx(t.course.length)
    assert c2.closed == t.spec.closed


def test_six_substantially_different_layouts() -> None:
    sigs = set()
    for tid in TRACK_LIBRARY:
        g = get_track(tid).geometry
        sigs.add((round(g.length, 1), tuple(round(a.sweep_deg) for a in g.arcs()),
                  g.closed))
    assert len(sigs) == len(TRACK_LIBRARY) >= 6


def test_analytic_frame_matches_sampled_course() -> None:
    t = get_track("technical")
    for s in np.linspace(0, t.geometry.length, 57):
        f = t.geometry.frame(float(s))
        p = t.course.project(Vec2(f.x, f.y))
        assert p.distance < 1e-3  # polyline chord error only
        # closed-form vs chord arc length differ by at most ~ L * dtheta^2 / 24
        assert t.course.s_distance(p.s, float(s)) < 5e-3


def test_closed_tracks_close_and_open_tracks_extrapolate() -> None:
    oval = get_track("oval").geometry
    a, b = oval.frame(0.0), oval.frame(oval.length)
    assert (a.x, a.y) == pytest.approx((b.x, b.y), abs=1e-9)
    hp = get_track("hairpin").geometry
    before = hp.frame(-1.0)
    assert (before.x, before.y) == pytest.approx((-1.0, 0.0))
    end = hp.frame(hp.length)
    beyond = hp.frame(hp.length + 1.0)
    assert math.hypot(beyond.x - end.x, beyond.y - end.y) == pytest.approx(1.0)


def test_variable_width_track() -> None:
    t = get_track("variable_width")
    widths = [t.geometry.frame(s).half_width * 2 for s in np.linspace(0, t.geometry.length, 200)]
    assert min(widths) == pytest.approx(1.0, abs=0.02)
    assert max(widths) == pytest.approx(1.6, abs=1e-9)
    assert t.course.width_left_at(4.0) != t.course.width_left_at(7.0)


def test_hairpin_sections_are_close_but_far_in_progress() -> None:
    t = get_track("hairpin")
    c = t.course
    p = Vec2(2.0, 0.0)  # on the first straight
    cands = c.section_candidates(p)
    assert len(cands) >= 2
    assert abs(cands[1].s - cands[0].s) > 4.0 and cands[1].distance < 2.0


@pytest.mark.parametrize(
    ("spec", "match"),
    [
        (TrackSpec("x", "x", "", True, (Straight(3.0), Arc(1.0, 90.0))), "does not close"),
        (TrackSpec("x", "x", "", False, (Straight(2.0, 1.2), Straight(2.0, 0.8))),
         "width discontinuity"),
        (TrackSpec("x", "x", "", False, (Straight(2.0), Arc(-1.0, 90.0), Straight(1.0))),
         "radius"),
        (TrackSpec("x", "x", "", False, (Straight(2.0), Arc(0.5, 90.0), Straight(1.0))),
         "turn radius"),
        (TrackSpec("x", "x", "", False, (Straight(2.0), Arc(2.0, 90.0))),
         "start and end with a straight"),
        (TrackSpec("x", "x", "", False, (Straight(5.0),)), "no corners"),
        (TrackSpec("x", "x", "", False, (Straight(3.0), Arc(1.0, 300.0), Straight(3.0))),
         "intersect"),
        (TrackSpec("x", "x", "", False, ()), "no primitives"),
    ],
)
def test_invalid_tracks_fail_explicitly(spec: TrackSpec, match: str) -> None:
    with pytest.raises(TrackValidationError, match=match):
        build_track(spec)


def test_procedural_is_seeded() -> None:
    assert procedural_spec(3) == procedural_spec(3)
    assert procedural_spec(3).primitives != procedural_spec(4).primitives


def test_outside_zones_are_on_the_outside() -> None:
    t = get_track("s_curve")
    for a in t.geometry.arcs():
        z = next(z for z in t.zones if z.zone_id == f"oz-{a.arc_index}")
        mid = (a.s0 + a.s1) / 2
        f = t.geometry.frame(mid)
        outside = Vec2(f.x, f.y) + f.normal * (-a.sign * (f.half_width - 0.1))
        inside = Vec2(f.x, f.y) + f.normal * (a.sign * (f.half_width - 0.1))
        poly = [Vec2(*p) for p in z.polygon]
        assert point_in_polygon(outside, poly) and not point_in_polygon(inside, poly)


@pytest.mark.parametrize("track_id", ALL)
def test_curvature_is_continuous_and_matches_heading(track_id: str) -> None:
    g = get_track(track_id, seed=5).geometry
    ss = np.linspace(-0.5 if not g.closed else 0.0, g.length + (0.5 if not g.closed else 0.0),
                     4001)
    k = np.array([g.frame(float(x)).kappa for x in ss])
    ds = ss[1] - ss[0]
    max_dk = max(abs(p.dkappa) for p in g.pieces)
    assert np.max(np.abs(np.diff(k))) <= max_dk * ds + 1e-9  # no jumps anywhere
    # kappa is the derivative of the heading (independent finite-difference check)
    for x in np.linspace(0.2, g.length - 0.2, 61):
        h = 1e-4
        dth = signed_angle_difference(g.frame(x + h).heading, g.frame(x - h).heading)
        assert dth / (2 * h) == pytest.approx(g.frame(float(x)).kappa, abs=1e-6)
        # and the heading is the direction of the position derivative
        a, b = g.frame(x - h), g.frame(x + h)
        assert math.atan2(b.y - a.y, b.x - a.x) == pytest.approx(
            g.frame(float(x)).heading, abs=1e-6) or abs(g.frame(float(x)).heading) > 3.1


def test_transitions_preserve_length_turning_and_joints() -> None:
    raw = TRACK_LIBRARY["s_curve"]
    g = get_track("s_curve").geometry
    expected_len = sum(p.length_m if isinstance(p, Straight)
                       else p.radius_m * math.radians(abs(p.sweep_deg)) for p in raw.primitives)
    assert g.length == pytest.approx(expected_len)
    turn = sum(p.sweep_deg for p in raw.primitives if isinstance(p, Arc))
    end = g.frame(g.length)
    assert signed_angle_difference(end.heading, math.radians(turn)) == pytest.approx(0.0,
                                                                                    abs=1e-12)
    a0 = g.arcs()[0]
    assert a0.s0 == pytest.approx(2.5) and g.frame(a0.s0).kappa == pytest.approx(0.5 / 1.6)
    assert g.frame(a0.s0 + 0.5).kappa == pytest.approx(1 / 1.6)  # past the 0.3 m half-ramp
