"""Observation corruption: noisy, incomplete, possibly mislabelled measurements.

Reads ground truth, writes public ``ObservationFrame`` contracts. Ground truth is never
modified. Every random draw comes from named seeded streams and is drawn in a fixed order
for every frame and vehicle, whether or not it is used, so changing one corruption
setting does not reshuffle the others.

Observed labels are neutral ("obs-A", "obs-B") so the observation stream does not leak
ground-truth identifiers; the label mapping is recorded only in the corruption log
(which belongs to ground truth).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from pydantic import Field

from rcdrift.contracts import (
    Contract,
    DataOrigin,
    ObservationFrame,
    TimeDomain,
    VehicleObservation,
)
from rcdrift.core.angles import normalize_angle
from rcdrift.simulator.ground_truth import GroundTruthFrame
from rcdrift.simulator.rng import stream
from rcdrift.simulator.vehicle import VehicleSpec


class OcclusionSpec(Contract):
    vehicle_id: str
    start_s: float = Field(ge=0.0)
    end_s: float = Field(ge=0.0)


class IdentitySwapSpec(Contract):
    start_s: float = Field(ge=0.0)
    end_s: float = Field(ge=0.0)


class CorruptionConfig(Contract):
    """All observation corruption settings (serialised into the run manifest)."""

    position_sigma_m: float = Field(default=0.0, ge=0.0)
    heading_sigma_deg: float = Field(default=0.0, ge=0.0)
    heading_flip_probability: float = Field(default=0.0, ge=0.0, le=1.0)
    timestamp_jitter_sigma_ms: float = Field(default=0.0, ge=0.0)
    frame_drop_probability: float = Field(default=0.0, ge=0.0, le=1.0)
    missing_probability: float = Field(default=0.0, ge=0.0, le=1.0)
    occlusions: tuple[OcclusionSpec, ...] = ()
    length_scale: float = Field(default=1.0, gt=0.0)
    width_scale: float = Field(default=1.0, gt=0.0)
    identity_swaps: tuple[IdentitySwapSpec, ...] = ()
    ambiguity_distance_m: float | None = Field(
        default=None, ge=0.0, description="Footprints closer than this lower identity "
        "confidence (similar-looking cars).")
    base_confidence: float = Field(default=0.95, ge=0.0, le=1.0)
    appearance_sigma: float = Field(default=0.02, ge=0.0)

    def techniques(self) -> list[str]:
        t = []
        if self.position_sigma_m:
            t.append("position_noise")
        if self.heading_sigma_deg:
            t.append("heading_noise")
        if self.heading_flip_probability:
            t.append("heading_180_flip")
        if self.timestamp_jitter_sigma_ms:
            t.append("timestamp_jitter")
        if self.frame_drop_probability:
            t.append("dropped_frames")
        if self.missing_probability:
            t.append("random_missing_measurements")
        if self.occlusions:
            t.append("occlusion_intervals")
        if self.length_scale != 1.0 or self.width_scale != 1.0:
            t.append("dimension_bias")
        if self.identity_swaps:
            t.append("identity_swaps")
        if self.ambiguity_distance_m is not None:
            t.append("proximity_identity_ambiguity")
        t.append("confidence_degradation")
        return t


@dataclass
class CorruptionLog:
    """Ground-truth-side record of exactly what corruption was applied."""

    label_map: dict[str, str]
    techniques: list[str]
    dropped_frames: list[int] = field(default_factory=list)
    missing: list[tuple[int, str, str]] = field(default_factory=list)  # frame, vehicle, why
    heading_flips: list[tuple[int, str]] = field(default_factory=list)
    swapped_frames: list[int] = field(default_factory=list)

    def summary(self) -> dict[str, object]:
        return {
            "label_map": self.label_map,
            "techniques": self.techniques,
            "dropped_frame_count": len(self.dropped_frames),
            "missing_measurement_count": len(self.missing),
            "heading_flip_count": len(self.heading_flips),
            "swapped_frame_count": len(self.swapped_frames),
            "dropped_frames": self.dropped_frames,
            "missing": [list(m) for m in self.missing],
            "heading_flips": [list(h) for h in self.heading_flips],
            "swapped_frames": self.swapped_frames,
        }


def _in_any(t_s: float, spans: list[tuple[float, float]]) -> bool:
    return any(a <= t_s <= b for a, b in spans)


def corrupt(frames: list[GroundTruthFrame], specs: list[VehicleSpec], cfg: CorruptionConfig,
            seed: int, source_id: str = "sim-cam-0"
            ) -> tuple[list[ObservationFrame], CorruptionLog]:
    rng_noise = stream(seed, "observation-noise")
    rng_timing = stream(seed, "observation-timing")
    # observation order must not reveal ground-truth identity: shuffle every frame
    rng_order = stream(seed, "observation-order")
    labels = {sp.vehicle_id: f"obs-{chr(ord('A') + i)}" for i, sp in enumerate(specs)}
    appearance = {sp.vehicle_id: sp.appearance.color_rgb for sp in specs}
    log = CorruptionLog(label_map=dict(labels), techniques=cfg.techniques())
    occl = {sp.vehicle_id: [(o.start_s, o.end_s) for o in cfg.occlusions
                            if o.vehicle_id == sp.vehicle_id] for sp in specs}
    swaps = [(w.start_s, w.end_s) for w in cfg.identity_swaps]
    out: list[ObservationFrame] = []
    dropped_since = 0
    last_ts = -1
    for f in frames:
        t_s = f.sim_time_ns / 1e9
        drop_u = float(rng_timing.random())
        jitter = float(rng_timing.normal(0.0, 1.0))
        draws = {v.vehicle_id: rng_noise.standard_normal(8) for v in f.vehicles}
        uni = {v.vehicle_id: rng_noise.random(3) for v in f.vehicles}
        order = rng_order.permutation(len(f.vehicles))
        if drop_u < cfg.frame_drop_probability:
            dropped_since += 1
            log.dropped_frames.append(f.frame_index)
            continue
        ts = f.sim_time_ns + round(jitter * cfg.timestamp_jitter_sigma_ms * 1e6)
        ts = max(ts, last_ts + 1, 0)
        last_ts = ts
        swapped = _in_any(t_s, swaps) and len(f.vehicles) == 2
        if swapped:
            log.swapped_frames.append(f.frame_index)
        min_gap = min((p.footprint_distance_m for p in f.pairs), default=math.inf)
        obs: list[VehicleObservation] = []
        for idx, v in enumerate(f.vehicles):
            vid = v.vehicle_id
            z, u = draws[vid], uni[vid]
            if _in_any(t_s, occl[vid]):
                log.missing.append((f.frame_index, vid, "occlusion"))
                continue
            if u[0] < cfg.missing_probability:
                log.missing.append((f.frame_index, vid, "random_missing"))
                continue
            st = v.state
            x = st.position_m[0] + z[0] * cfg.position_sigma_m
            y = st.position_m[1] + z[1] * cfg.position_sigma_m
            heading = None
            if st.heading_rad is not None:
                h = st.heading_rad + math.radians(z[2] * cfg.heading_sigma_deg)
                if u[1] < cfg.heading_flip_probability:
                    h += math.pi
                    log.heading_flips.append((f.frame_index, vid))
                heading = normalize_angle(h)
            noise_mag = float(np.hypot(z[0], z[1]))
            conf = cfg.base_confidence * math.exp(-0.15 * noise_mag)
            near_occ = any(abs(t_s - a) < 0.3 or abs(t_s - b) < 0.3 for a, b in occl[vid])
            if near_occ:
                conf *= 0.6
            id_conf = 0.95
            if cfg.ambiguity_distance_m is not None and min_gap < cfg.ambiguity_distance_m:
                id_conf = 0.5
            if swapped:
                id_conf = min(id_conf, 0.5)
            other = f.vehicles[1 - idx].vehicle_id if swapped else vid
            sig = tuple(float(c + z[3 + k] * cfg.appearance_sigma)
                        for k, c in enumerate(appearance[vid]))
            obs.append(VehicleObservation(
                observation_id="pending", observed_label=labels[other],
                identity_confidence=id_conf, position_m=(x, y),
                position_sigma_m=max(cfg.position_sigma_m, 1e-4), heading_rad=heading,
                heading_sigma_rad=math.radians(max(cfg.heading_sigma_deg, 0.01)),
                length_m=(st.length_m or 0.0) * cfg.length_scale or None,
                width_m=(st.width_m or 0.0) * cfg.width_scale or None,
                appearance_signature=sig, confidence=float(np.clip(conf, 0.01, 1.0)),
            ))
        ranked = sorted(range(len(obs)), key=lambda i: int(order[i]))
        obs = [obs[i].model_copy(update={"observation_id": f"o{f.frame_index}-{k}"})
               for k, i in enumerate(ranked)]
        out.append(ObservationFrame(source_id=source_id, frame_index=f.frame_index,
                                    capture_ts_ns=ts, time_domain=TimeDomain.SIMULATION,
                                    observations=tuple(obs), dropped_before=dropped_since,
                                    origin=DataOrigin.SYNTHETIC))
        dropped_since = 0
    return out, log
