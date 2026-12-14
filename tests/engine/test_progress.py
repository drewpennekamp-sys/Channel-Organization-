import math

import numpy as np
import pytest

from rcdrift.contracts import DataOrigin, ProgressStatus, TimeDomain
from rcdrift.core.geometry import Vec2
from rcdrift.engine.measurement.progress import ProgressTracker, ProgressTrackerConfig
from tests.fixtures_geometry import (
    HAIRPIN_R,
    HAIRPIN_STRAIGHT,
    circle_course,
    hairpin_course,
    straight_course,
)

MS = 1_000_000


def hairpin_point(s: float, lateral: float = 0.0) -> Vec2:
    """Exact point on the analytic hairpin at progress s with a left offset."""
    arc = math.pi * HAIRPIN_R
    if s <= HAIRPIN_STRAIGHT:
        return Vec2(s, lateral)
    if s <= HAIRPIN_STRAIGHT + arc:
        a = -math.pi / 2 + (s - HAIRPIN_STRAIGHT) / HAIRPIN_R
        r = HAIRPIN_R - lateral
        return Vec2(HAIRPIN_STRAIGHT + r * math.cos(a), HAIRPIN_R + r * math.sin(a))
    return Vec2(HAIRPIN_STRAIGHT - (s - HAIRPIN_STRAIGHT - arc), 2 * HAIRPIN_R - lateral)


def test_noisy_drive_through_hairpin_is_continuous() -> None:
    course = hairpin_course()
    tr = ProgressTracker(course)
    rng = np.random.default_rng(0)
    prev = None
    for i in range(0, 300):
        t = i * 33 * MS
        s_true = 0.2 + 2.0 * i * 0.033
        if s_true > course.length - 0.2:
            break
        lateral = 0.35 * math.sin(s_true)  # weave across the lane
        p = hairpin_point(s_true, lateral)
        p = Vec2(p.x + rng.normal(0, 0.02), p.y + rng.normal(0, 0.02))
        u = tr.update(p, t)
        assert u.status is ProgressStatus.LOCKED, u.reasons
        assert u.progress_m is not None
        assert abs(u.progress_m - s_true) < 0.08
        if prev is not None:
            assert u.progress_m - prev < 2.0 * 0.033 + 0.15  # no jumps
        prev = u.progress_m


def test_nearer_section_is_rejected_not_jumped_to() -> None:
    course = hairpin_course()
    tr = ProgressTracker(course)
    tr.update(Vec2(2.0, 0.0), 0)
    off = Vec2(2.3, 1.0)  # past the midline: the other straight is nearer
    naive = course.project(off)
    assert naive.s > 8.0  # the problem: nearest point is on the far straight
    u = tr.update(off, 33 * MS)
    assert u.status is ProgressStatus.UNCERTAIN
    assert u.global_conflict and u.rejected_global_s is not None and u.rejected_global_s > 8
    assert u.progress_m == pytest.approx(2.3, abs=0.06)


def test_lost_then_reacquire_only_when_unambiguous() -> None:
    course = hairpin_course()
    cfg = ProgressTrackerConfig(lost_after_uncertain=3)
    tr = ProgressTracker(course, cfg)
    tr.update(Vec2(2.0, 0.0), 0)
    statuses = [tr.update(Vec2(2.0, 1.0), (k + 1) * 33 * MS).status for k in range(3)]
    assert statuses[-1] is ProgressStatus.LOST
    still = tr.update(Vec2(2.5, 0.9), 200 * MS)  # exactly between both straights
    assert still.status is ProgressStatus.LOST and still.progress_m is None
    back = tr.update(Vec2(2.6, 0.05), 233 * MS)
    assert back.status is ProgressStatus.LOCKED
    assert back.progress_m == pytest.approx(2.6, abs=1e-6)


def test_missing_measurements_never_invent_progress() -> None:
    tr = ProgressTracker(straight_course(), ProgressTrackerConfig(lost_after_uncertain=4))
    tr.update(Vec2(1.0, 0.0), 0)
    outs = [tr.update(None, (k + 1) * 33 * MS) for k in range(4)]
    assert all(o.progress_m is None for o in outs)
    assert outs[0].status is ProgressStatus.UNCERTAIN
    assert outs[-1].status is ProgressStatus.LOST


def test_closed_course_laps() -> None:
    c = circle_course(2.0, 400)
    tr = ProgressTracker(c)
    u = None
    for i in range(0, 520):
        s = i * 0.06
        p = c.position_at(s)
        u = tr.update(p, i * 20 * MS)
        assert u.status is ProgressStatus.LOCKED
    assert u is not None and u.progress_m is not None
    assert u.progress_m == pytest.approx(519 * 0.06, abs=1e-6)
    assert u.lap == math.floor(519 * 0.06 / c.length)


def test_open_course_before_start_and_contract() -> None:
    tr = ProgressTracker(straight_course())
    u = tr.update(Vec2(-0.5, 0.1), 0)
    assert u.status is ProgressStatus.OFF_COURSE and u.progress_m is None
    est = u.to_contract("car-1", 0, TimeDomain.SIMULATION, DataOrigin.SYNTHETIC)
    assert est.status is ProgressStatus.OFF_COURSE and est.progress_m is None
    u2 = tr.update(Vec2(0.5, 0.1), 33 * MS)
    est2 = u2.to_contract("car-1", 33 * MS, TimeDomain.SIMULATION, DataOrigin.SYNTHETIC)
    assert est2.status is ProgressStatus.LOCKED and est2.progress_m == pytest.approx(0.5)


def test_timestamps_must_increase() -> None:
    tr = ProgressTracker(straight_course())
    tr.update(Vec2(1, 0), 10)
    with pytest.raises(ValueError):
        tr.update(Vec2(1, 0), 10)
