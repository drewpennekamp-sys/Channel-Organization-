"""Incremental measurement events: factual, physical observations about a run.

These carry NO points and NO judging verdict. Scoring engines may consume them; they
are produced by measurement code or (as ground truth) by the simulator.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, model_validator

from rcdrift.contracts.base import (
    Confidence,
    Contract,
    DataOrigin,
    Identifier,
    MeasurementSource,
    NonNegMetres,
    Point2,
    TimeDomain,
    TimestampNs,
)


class MeasurementEventKind(StrEnum):
    ZONE_ENTERED = "zone_entered"
    ZONE_EXITED = "zone_exited"
    BOUNDARY_VIOLATION_START = "boundary_violation_start"
    BOUNDARY_VIOLATION_END = "boundary_violation_end"
    FOOTPRINT_OVERLAP_START = "footprint_overlap_start"
    FOOTPRINT_OVERLAP_END = "footprint_overlap_end"
    DRIFT_DIRECTION_CHANGE = "drift_direction_change"
    LOW_DRIFT_ANGLE_START = "low_drift_angle_start"
    LOW_DRIFT_ANGLE_END = "low_drift_angle_end"
    SPIN_THRESHOLD_EXCEEDED = "spin_threshold_exceeded"
    STOPPED = "stopped"
    MOVING = "moving"
    REVERSE_MOTION_START = "reverse_motion_start"
    REVERSE_MOTION_END = "reverse_motion_end"
    GATE_CROSSED = "gate_crossed"


class MeasurementEvent(Contract):
    event_id: Identifier
    run_id: Identifier
    kind: MeasurementEventKind
    capture_ts_ns: TimestampNs
    time_domain: TimeDomain
    vehicle_ids: tuple[Identifier, ...] = Field(min_length=1, max_length=2)
    subject_id: Identifier | None = Field(
        default=None, description="Zone or gate id the event refers to, if any."
    )
    course_progress_m: NonNegMetres | None = None
    position_m: Point2 | None = None
    measurements: dict[str, float] = Field(default_factory=dict)
    confidence: Confidence
    source: MeasurementSource
    origin: DataOrigin

    @model_validator(mode="after")
    def _check(self) -> MeasurementEvent:
        if len(set(self.vehicle_ids)) != len(self.vehicle_ids):
            raise ValueError("vehicle_ids must be distinct")
        return self
