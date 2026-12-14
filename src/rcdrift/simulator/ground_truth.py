"""Privileged ground-truth records. NEVER hand these to production perception code.

Ground truth lives only in this module's types and in the run's ``ground_truth/``
export directory. Observations for downstream consumers are produced separately by
``rcdrift.simulator.observations`` using the public observation contracts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from rcdrift.contracts import (
    Contract,
    DataOrigin,
    MeasurementSource,
    TimeDomain,
    VehicleFootprint,
    WorldVehicleState,
)
from rcdrift.contracts.base import Identifier, Point2
from rcdrift.core.angles import normalize_angle
from rcdrift.core.course import footprint_clearance
from rcdrift.core.footprint import footprint_from_reference
from rcdrift.core.geometry import Vec2
from rcdrift.core.kinematics import DEFAULT_MIN_SPEED_FOR_DIRECTION_MPS
from rcdrift.core.polygon import convex_polygon_separation, point_in_polygon
from rcdrift.simulator.profiles import RampProgress
from rcdrift.simulator.tracks import SimTrack
from rcdrift.simulator.vehicle import KinematicSample, VehicleSpec, evaluate

#: Which ground-truth fields are scenario inputs vs. derived from them.
PRESCRIBED_FIELDS = ("progress_param_m", "progress_rate_mps", "line_offset_m", "slip_rad")
DERIVED_FIELDS = ("position", "velocity", "acceleration", "heading", "yaw_rate", "course",
                  "drift_angle", "footprint", "named_points", "boundary_clearance",
                  "zones_occupied", "pair_metrics", "events")


class PrescribedInputs(Contract):
    progress_param_m: float = Field(description="Unwrapped centreline progress parameter s.")
    progress_rate_mps: float
    line_offset_m: float
    slip_rad: float = Field(description="Prescribed sideslip (not wrapped).")


class GroundTruthVehicle(Contract):
    vehicle_id: Identifier
    role: Literal["solo", "lead", "chase"]
    state: WorldVehicleState
    footprint: VehicleFootprint
    named_points: dict[str, Point2]
    prescribed: PrescribedInputs
    inside_track: bool
    boundary_clearance_m: float = Field(description=">=0 distance to edge; <0 overshoot.")
    boundary_edge_crossing: bool
    zones_occupied: tuple[Identifier, ...]
    moving_backward: bool


class GroundTruthPair(Contract):
    vehicle_a: Identifier
    vehicle_b: Identifier
    center_distance_m: float = Field(ge=0.0)
    footprint_distance_m: float = Field(ge=0.0)
    footprint_relation: Literal["separated", "touching", "intersecting"]
    overlap_depth_m: float = Field(ge=0.0)
    progress_gap_m: float = Field(description="Progress of a minus progress of b.")
    same_position_time_lag_s: float | None = Field(
        default=None, description="t - (time a was at b's current progress); a must not "
        "reverse. Compares vehicles at equivalent course positions, not simultaneously.")


class GroundTruthFrame(Contract):
    simulation_id: Identifier
    scenario_id: Identifier
    frame_index: int = Field(ge=0)
    sim_time_ns: int = Field(ge=0)
    time_domain: Literal[TimeDomain.SIMULATION] = TimeDomain.SIMULATION
    origin: Literal[DataOrigin.SYNTHETIC] = DataOrigin.SYNTHETIC
    vehicles: tuple[GroundTruthVehicle, ...]
    pairs: tuple[GroundTruthPair, ...] = ()


@dataclass(frozen=True)
class FeasibilityReport:
    min_metric_factor: float  # min(1 - kappa n); <= 0 would fold the driven line
    max_speed_mps: float
    max_abs_yaw_rate_radps: float
    max_acceleration_mps2: float
    # reported, not enforced: spin-outs deliberately exceed normal drift limits
    max_abs_slip_deg: float = 0.0
    max_abs_slip_rate_degps: float = 0.0


def _progress_on_course(track: SimTrack, s: float) -> float | None:
    if track.spec.closed:
        return max(s, 0.0) if s >= 0 else None
    return s if 0.0 <= s <= track.geometry.length else None


def vehicle_ground_truth(track: SimTrack, spec: VehicleSpec, k: KinematicSample,
                         t_ns: int) -> GroundTruthVehicle:
    speed = k.speed
    course: float | None = None
    drift: float | None = None
    if speed >= DEFAULT_MIN_SPEED_FOR_DIRECTION_MPS:
        course = normalize_angle(math.atan2(k.velocity.y, k.velocity.x))
        drift = normalize_angle(k.heading - course)
    fp = footprint_from_reference(spec.geometry, k.position, k.heading)
    s_course = track.course.wrap_s(k.s) if track.spec.closed else min(
        max(k.s, 0.0), track.geometry.length)
    clr = footprint_clearance(track.course, fp.corners, s_course)
    zones: list[str] = []
    for z in track.zones:
        z0, z1 = z.course_progress_start_m, z.course_progress_end_m
        if z0 is not None and z1 is not None and track.course.s_distance(
                s_course, (z0 + z1) / 2) > (z1 - z0) / 2 + 1.0:
            continue
        if z.target_part == "rear":
            pts = [fp.points["rear_bumper"]]
        elif z.target_part == "front":
            pts = [fp.points["front_bumper"]]
        else:
            pts = list(fp.corners)
        poly = [Vec2(*p) for p in z.polygon]
        if any(point_in_polygon(p, poly) for p in pts):
            zones.append(z.zone_id)
    tangent = track.geometry.frame(k.s).tangent
    backward = k.velocity.dot(tangent) < 0 and speed >= DEFAULT_MIN_SPEED_FOR_DIRECTION_MPS
    state = WorldVehicleState(
        vehicle_track_id=spec.vehicle_id, capture_ts_ns=t_ns, position_m=k.position.as_tuple(),
        heading_rad=k.heading, velocity_mps=k.velocity.as_tuple(), speed_mps=speed,
        course_rad=course, drift_angle_rad=drift, yaw_rate_radps=k.yaw_rate,
        acceleration_mps2=k.acceleration.as_tuple(), length_m=spec.geometry.length_m,
        width_m=spec.geometry.width_m, course_progress_m=_progress_on_course(track, k.s),
        position_sigma_m=0.0, heading_sigma_rad=0.0, tracking_confidence=1.0,
        source=MeasurementSource.SIMULATOR_GROUND_TRUTH, origin=DataOrigin.SYNTHETIC,
    )
    return GroundTruthVehicle(
        vehicle_id=spec.vehicle_id, role=spec.role,
        state=state,
        footprint=VehicleFootprint(center_m=fp.center.as_tuple(), heading_rad=k.heading,
                                   length_m=spec.geometry.length_m,
                                   width_m=spec.geometry.width_m,
                                   corners_m=tuple(c.as_tuple() for c in fp.corners)),
        named_points={n: p.as_tuple() for n, p in fp.points.items()},
        prescribed=PrescribedInputs(progress_param_m=k.s, progress_rate_mps=k.rate,
                                    line_offset_m=k.line_offset, slip_rad=k.slip),
        inside_track=clr.inside, boundary_clearance_m=clr.clearance_m,
        boundary_edge_crossing=clr.edge_crossing, zones_occupied=tuple(zones),
        moving_backward=backward,
    )


def pair_ground_truth(a: GroundTruthVehicle, b: GroundTruthVehicle, spec_a: VehicleSpec,
                      t_s: float) -> GroundTruthPair:
    ca = [Vec2(*p) for p in a.footprint.corners_m]
    cb = [Vec2(*p) for p in b.footprint.corners_m]
    sep = convex_polygon_separation(ca, cb)
    lag: float | None = None
    prog = spec_a.progress
    if isinstance(prog, RampProgress) and prog.start_rate >= 0 and all(
            r >= 0 for _, r in prog.phases):
        sb = b.prescribed.progress_param_m
        if prog.eval(0.0)[0] <= sb <= a.prescribed.progress_param_m:
            lag = t_s - prog.time_at(sb, t_max=max(t_s, 1e-9))
    return GroundTruthPair(
        vehicle_a=a.vehicle_id, vehicle_b=b.vehicle_id,
        center_distance_m=(Vec2(*a.footprint.center_m) - Vec2(*b.footprint.center_m)
                           ).magnitude(),
        footprint_distance_m=sep.distance, footprint_relation=sep.relation.value,
        overlap_depth_m=sep.overlap_depth,
        progress_gap_m=a.prescribed.progress_param_m - b.prescribed.progress_param_m,
        same_position_time_lag_s=lag,
    )


def build_frames(simulation_id: str, scenario_id: str, track: SimTrack,
                 specs: list[VehicleSpec], times_ns: list[int]
                 ) -> tuple[list[GroundTruthFrame], FeasibilityReport]:
    frames: list[GroundTruthFrame] = []
    min_factor, max_speed, max_yaw, max_acc = math.inf, 0.0, 0.0, 0.0
    max_slip, max_slip_rate = 0.0, 0.0
    lead_index = next((i for i, s in enumerate(specs) if s.role == "lead"), None)
    for i, t_ns in enumerate(times_ns):
        t_s = t_ns / 1e9
        samples = [evaluate(sp, track.geometry, t_s) for sp in specs]
        for smp in samples:
            min_factor = min(min_factor, smp.one_minus_kn)
            max_speed = max(max_speed, smp.speed)
            max_yaw = max(max_yaw, abs(smp.yaw_rate))
            max_acc = max(max_acc, smp.acceleration.magnitude())
            max_slip = max(max_slip, abs(smp.slip))
            max_slip_rate = max(max_slip_rate, abs(smp.slip_rate))
        vehicles = [vehicle_ground_truth(track, sp, smp, t_ns)
                    for sp, smp in zip(specs, samples, strict=True)]
        pairs: list[GroundTruthPair] = []
        if len(vehicles) == 2:
            ai = lead_index if lead_index is not None else 0
            bi = 1 - ai
            pairs.append(pair_ground_truth(vehicles[ai], vehicles[bi], specs[ai], t_s))
        frames.append(GroundTruthFrame(simulation_id=simulation_id, scenario_id=scenario_id,
                                       frame_index=i, sim_time_ns=t_ns,
                                       vehicles=tuple(vehicles), pairs=tuple(pairs)))
    return frames, FeasibilityReport(min_factor, max_speed, max_yaw, max_acc,
                                     math.degrees(max_slip), math.degrees(max_slip_rate))
