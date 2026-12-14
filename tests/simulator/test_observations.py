import math
from functools import cache
from itertools import pairwise

import numpy as np
import pytest

from rcdrift.contracts import DataOrigin, ObservationFrame, TimeDomain
from rcdrift.simulator.observations import (
    CorruptionConfig,
    CorruptionLog,
    OcclusionSpec,
    corrupt,
)
from rcdrift.simulator.run import SimulationConfig, SimulationResult, simulate


@cache
def truth() -> SimulationResult:
    return simulate(SimulationConfig("tandem_matched", fps=60, seed=0,
                                     include_observations=False))


def _corrupt(cfg: CorruptionConfig, seed: int = 0
             ) -> tuple[list[ObservationFrame], CorruptionLog]:
    r = truth()
    return corrupt(r.frames, list(r.plan.vehicles), cfg, seed)


def test_deterministic_and_ground_truth_untouched() -> None:
    before = [f.model_dump_json() for f in truth().frames]
    cfg = CorruptionConfig(position_sigma_m=0.05, frame_drop_probability=0.1,
                           missing_probability=0.1, timestamp_jitter_sigma_ms=2.0)
    a, la = _corrupt(cfg, 3)
    b, lb = _corrupt(cfg, 3)
    assert a == b and la.summary() == lb.summary()
    assert [f.model_dump_json() for f in truth().frames] == before


def test_labels_are_neutral_and_order_is_not_identity() -> None:
    obs, log = _corrupt(CorruptionConfig())
    vids = {v.vehicle_id for v in truth().frames[0].vehicles}
    blob = "".join(f.model_dump_json() for f in obs)
    for vid in vids:
        assert vid not in blob  # ground-truth ids never leak into observations
    assert set(log.label_map.values()) == {"obs-A", "obs-B"}
    first_labels = [f.observations[0].observed_label for f in obs]
    assert len(set(first_labels)) == 2  # order is shuffled, not fixed by identity
    assert all(f.origin == DataOrigin.SYNTHETIC and f.time_domain == TimeDomain.SIMULATION
               for f in obs)


def test_noise_statistics_match_configuration() -> None:
    sigma = 0.04
    obs, _ = _corrupt(CorruptionConfig(position_sigma_m=sigma), seed=11)
    lab = {v: k for k, v in _corrupt(CorruptionConfig())[1].label_map.items()}
    errs = []
    for f, g in zip(obs, truth().frames, strict=True):
        by_id = {v.vehicle_id: v for v in g.vehicles}
        for o in f.observations:
            t = by_id[lab[o.observed_label]].state.position_m
            assert o.position_m is not None
            errs.append((o.position_m[0] - t[0], o.position_m[1] - t[1]))
    e = np.array(errs)
    n = len(e)
    assert abs(float(np.mean(e[:, 0]))) < 4 * sigma / math.sqrt(n)
    assert float(np.std(e[:, 0])) == pytest.approx(sigma, rel=0.1)
    assert float(np.std(e[:, 1])) == pytest.approx(sigma, rel=0.1)


def test_drops_missing_and_occlusion_stay_missing() -> None:
    cfg = CorruptionConfig(frame_drop_probability=0.2,
                           occlusions=(OcclusionSpec(vehicle_id="car-chase", start_s=1.0,
                                                     end_s=1.5),))
    obs, log = _corrupt(cfg, seed=5)
    n = len(truth().frames)
    assert len(obs) + len(log.dropped_frames) == n
    assert 0.1 * n < len(log.dropped_frames) < 0.3 * n
    assert sum(f.dropped_before for f in obs) <= len(log.dropped_frames)
    car2 = log.label_map["car-chase"]
    for f in obs:
        t = f.frame_index / 60
        if 1.0 <= t <= 1.5:
            assert all(o.observed_label != car2 for o in f.observations)
            # no placeholder, interpolated or zero position is emitted for it
            assert len(f.observations) == 1
    ts = [f.capture_ts_ns for f in obs]
    assert all(b > a for a, b in pairwise(ts))


def test_dimension_scale_and_heading_flips() -> None:
    obs, log = _corrupt(CorruptionConfig(length_scale=1.1, width_scale=0.9,
                                         heading_flip_probability=0.2), seed=2)
    geo = truth().plan.vehicles[0].geometry
    o = obs[0].observations[0]
    assert abs((o.length_m or 0) - geo.length_m * 1.1) < 1e-12
    assert abs((o.width_m or 0) - geo.width_m * 0.9) < 1e-12
    assert log.heading_flips
