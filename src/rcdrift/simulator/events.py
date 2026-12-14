"""Derive factual ground-truth events from a sequence of ground-truth frames.

Events are computed from the derived state (footprint, velocity, drift angle) rather than
from the scenario's prescribed inputs, so they independently describe what happened.
They carry no points and no verdicts.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from rcdrift.contracts import (
    DataOrigin,
    MeasurementEvent,
    MeasurementEventKind,
    MeasurementSource,
    TimeDomain,
)
from rcdrift.core.geometry import Vec2
from rcdrift.core.polygon import segments_intersect
from rcdrift.simulator.ground_truth import GroundTruthFrame
from rcdrift.simulator.tracks import SimTrack

LOW_DRIFT_DEG = 5.0  # |drift| below this while moving counts as "low drift"
LOW_DRIFT_MIN_SPEED = 0.5
SPIN_DEG = 90.0
STOP_SPEED = 0.05
MOVE_SPEED = 0.10
DIRECTION_HYSTERESIS_DEG = 5.0


@dataclass
class _VState:
    zones: set[str] = field(default_factory=set)
    inside: bool = True
    stopped: bool = False
    backward: bool = False
    low: bool = False
    spun: bool = False
    drift_sign: int = 0
    center: Vec2 | None = None


def extract_events(run_id: str, track: SimTrack, frames: list[GroundTruthFrame]
                   ) -> list[MeasurementEvent]:
    out: list[MeasurementEvent] = []
    states: dict[str, _VState] = {}
    overlap: dict[tuple[str, str], bool] = {}

    def emit(kind: MeasurementEventKind, t_ns: int, vids: tuple[str, ...], subject: str | None,
             progress: float | None, pos: tuple[float, float] | None,
             meas: dict[str, float]) -> None:
        out.append(MeasurementEvent(
            event_id=f"ev-{len(out) + 1:05d}", run_id=run_id, kind=kind, capture_ts_ns=t_ns,
            time_domain=TimeDomain.SIMULATION, vehicle_ids=vids, subject_id=subject,
            course_progress_m=progress, position_m=pos, measurements=meas, confidence=1.0,
            source=MeasurementSource.SIMULATOR_GROUND_TRUTH, origin=DataOrigin.SYNTHETIC))

    for f in frames:
        t = f.sim_time_ns
        for v in f.vehicles:
            st = states.setdefault(v.vehicle_id, _VState())
            first = st.center is None
            s = v.state
            pos, prog, vid = s.position_m, s.course_progress_m, (v.vehicle_id,)
            speed = s.speed_mps or 0.0
            zones = set(v.zones_occupied)
            for z in sorted(zones - st.zones):
                emit(MeasurementEventKind.ZONE_ENTERED, t, vid, z, prog, pos, {})
            for z in sorted(st.zones - zones):
                emit(MeasurementEventKind.ZONE_EXITED, t, vid, z, prog, pos, {})
            st.zones = zones
            if v.inside_track != st.inside:
                kind = (MeasurementEventKind.BOUNDARY_VIOLATION_END if v.inside_track
                        else MeasurementEventKind.BOUNDARY_VIOLATION_START)
                emit(kind, t, vid, None, prog, pos,
                     {"boundary_clearance_m": v.boundary_clearance_m})
                st.inside = v.inside_track
            if not first:
                if not st.stopped and speed < STOP_SPEED:
                    st.stopped = True
                    emit(MeasurementEventKind.STOPPED, t, vid, None, prog, pos,
                         {"speed_mps": speed})
                elif st.stopped and speed > MOVE_SPEED:
                    st.stopped = False
                    emit(MeasurementEventKind.MOVING, t, vid, None, prog, pos,
                         {"speed_mps": speed})
            if v.moving_backward != st.backward:
                kind = (MeasurementEventKind.REVERSE_MOTION_START if v.moving_backward
                        else MeasurementEventKind.REVERSE_MOTION_END)
                emit(kind, t, vid, None, prog, pos, {"speed_mps": speed})
                st.backward = v.moving_backward
            d = s.drift_angle_rad
            if d is not None and not v.moving_backward:
                deg = math.degrees(d)
                low = abs(deg) < LOW_DRIFT_DEG and speed >= LOW_DRIFT_MIN_SPEED
                if low != st.low:
                    kind = (MeasurementEventKind.LOW_DRIFT_ANGLE_START if low
                            else MeasurementEventKind.LOW_DRIFT_ANGLE_END)
                    emit(kind, t, vid, None, prog, pos, {"drift_angle_deg": deg})
                    st.low = low
                if abs(deg) > SPIN_DEG and not st.spun:
                    st.spun = True
                    emit(MeasurementEventKind.SPIN_THRESHOLD_EXCEEDED, t, vid, None, prog, pos,
                         {"drift_angle_deg": deg})
                sign = 1 if deg > DIRECTION_HYSTERESIS_DEG else (
                    -1 if deg < -DIRECTION_HYSTERESIS_DEG else 0)
                if sign and st.drift_sign and sign != st.drift_sign:
                    emit(MeasurementEventKind.DRIFT_DIRECTION_CHANGE, t, vid, None, prog, pos,
                         {"drift_angle_deg": deg})
                if sign:
                    st.drift_sign = sign
            c = Vec2(*v.footprint.center_m)
            if st.center is not None and st.center != c:
                for g in track.gates:
                    if segments_intersect(st.center, c, Vec2(*g.p1), Vec2(*g.p2)):
                        emit(MeasurementEventKind.GATE_CROSSED, t, vid, g.gate_id, prog,
                             pos, {})
            st.center = c
        for p in f.pairs:
            key = (p.vehicle_a, p.vehicle_b)
            now = p.footprint_relation == "intersecting"
            if now != overlap.get(key, False):
                kind = (MeasurementEventKind.FOOTPRINT_OVERLAP_START if now
                        else MeasurementEventKind.FOOTPRINT_OVERLAP_END)
                emit(kind, t, key, None, None, None, {"overlap_depth_m": p.overlap_depth_m})
                overlap[key] = now
    return out
