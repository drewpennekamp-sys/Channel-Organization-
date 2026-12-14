import math

import numpy as np
import pytest

from rcdrift.simulator.profiles import FollowProgress, RampProgress, SmoothProfile
from rcdrift.simulator.rng import stream


def test_streams_are_reproducible_and_independent() -> None:
    a1 = stream(42, "noise").random(5)
    a2 = stream(42, "noise").random(5)
    assert np.array_equal(a1, a2)
    assert not np.array_equal(a1, stream(43, "noise").random(5))
    assert not np.array_equal(a1, stream(42, "timing").random(5))
    for bad in (-1, 1.5, True):
        with pytest.raises(ValueError):
            stream(bad, "x")  # type: ignore[arg-type]


def test_smooth_profile_values_and_derivatives() -> None:
    p = SmoothProfile(((0.0, 0.0), (2.0, 1.0), (3.0, -1.0)))
    assert p.value(-5) == 0.0 and p.value(10) == -1.0
    assert p.value(1.0) == pytest.approx(0.5)  # smootherstep(0.5) = 0.5
    _, d1, d2 = p.eval(1.0)
    assert d1 == pytest.approx(1.0 * (30 / 16) / 2.0)  # h'(0.5) = 30/16, span 2
    assert d2 == pytest.approx(0.0, abs=1e-12)
    # derivatives agree with central differences everywhere (independent method)
    for x in np.linspace(0.05, 2.95, 40):
        h = 1e-5
        fd1 = (p.value(x + h) - p.value(x - h)) / (2 * h)
        fd2 = (p.value(x + h) - 2 * p.value(x) + p.value(x - h)) / h**2
        assert p.eval(x)[1] == pytest.approx(fd1, abs=1e-6)
        assert p.eval(x)[2] == pytest.approx(fd2, abs=1e-3)
    # C1/C2: zero slope and curvature at keyframes
    assert p.eval(2.0)[1] == pytest.approx(0.0) and p.eval(2.0)[2] == pytest.approx(0.0)


def test_smooth_profile_validation_and_window() -> None:
    with pytest.raises(ValueError):
        SmoothProfile(((1.0, 0.0), (1.0, 2.0)))
    with pytest.raises(ValueError):
        SmoothProfile(((0.0, math.nan),))
    p = SmoothProfile(((0.0, 1.0), (10.0, 1.0)))
    w = p.with_window(4.0, 6.0, 0.0, 1.0)
    assert w.value(5.0) == 0.0 and w.value(1.0) == 1.0 and w.value(9.0) == 1.0


def test_ramp_progress_matches_closed_form() -> None:
    r = RampProgress(-0.5, ((1.0, 2.0), (2.0, 2.0), (0.5, 0.0)))
    # accelerate 0->2 m/s over 1 s: s = -0.5 + t^2
    assert r.eval(0.5) == pytest.approx((-0.5 + 0.25, 1.0, 2.0))
    assert r.eval(2.0) == pytest.approx((0.5 + 2.0, 2.0, 0.0))
    # decel 2->0 over 0.5 s from s=4.5: distance 0.5
    assert r.eval(3.5)[0] == pytest.approx(5.0)
    assert r.eval(10.0) == pytest.approx((5.0, 0.0, 0.0))
    assert r.time_at(0.5) == pytest.approx(1.0, abs=1e-9)
    with pytest.raises(ValueError):
        r.time_at(6.0)
    with pytest.raises(ValueError):
        RampProgress(0.0, ((1.0, -1.0),)).time_at(-0.1 + 0.05)


def test_follow_progress() -> None:
    lead = RampProgress(0.0, ((1.0, 2.0),))
    f = FollowProgress(lead, SmoothProfile(((0.0, 1.0), (2.0, 0.5))))
    s, u, a = f.eval(3.0)
    assert s == pytest.approx(lead.eval(3.0)[0] - 0.5)
    assert u == pytest.approx(2.0) and a == pytest.approx(0.0)
