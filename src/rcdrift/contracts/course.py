"""Course-progress estimate contract (consumed by measurement and scoring)."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, model_validator

from rcdrift.contracts.base import (
    Confidence,
    Contract,
    DataOrigin,
    Identifier,
    Metres,
    NonNegMetres,
    TimeDomain,
    TimestampNs,
)


class ProgressStatus(StrEnum):
    LOCKED = "locked"  # continuous with the previous estimate, within plausible motion
    UNCERTAIN = "uncertain"  # an estimate exists but the evidence is weak or conflicting
    LOST = "lost"  # no trustworthy estimate; progress_m is None
    OFF_COURSE = "off_course"  # before the start / after the end of an open course


class CourseProgressEstimate(Contract):
    vehicle_track_id: Identifier
    capture_ts_ns: TimestampNs
    time_domain: TimeDomain
    status: ProgressStatus
    progress_m: NonNegMetres | None = Field(
        default=None, description="Cumulative arc length from the start (laps included)."
    )
    lap: int = Field(default=0, ge=0)
    lateral_offset_m: Metres | None = Field(default=None, description="+ = left of route.")
    confidence: Confidence
    origin: DataOrigin

    @model_validator(mode="after")
    def _check(self) -> CourseProgressEstimate:
        if self.status is ProgressStatus.LOST and self.progress_m is not None:
            raise ValueError("a LOST estimate must not carry a progress value")
        if self.status is ProgressStatus.LOCKED and self.progress_m is None:
            raise ValueError("a LOCKED estimate needs a progress value")
        return self
