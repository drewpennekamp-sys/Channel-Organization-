"""Vehicle detection, pose and state contracts.

Heading (where the body points) and course (where it moves) are ALWAYS separate fields.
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
    NonNegRadians,
    Point2,
    PosMetres,
    Radians,
    TimestampNs,
)


class OrientedBoxPx(Contract):
    """Oriented box in image pixels.

    ``angle_rad`` is atan2(dv, du) of the box length axis: measured from +u toward +v,
    which looks CLOCKWISE on screen because v points down (OpenCV convention).
    """

    center_px: Point2
    length_px: float = Field(gt=0.0)
    width_px: float = Field(gt=0.0)
    angle_rad: Radians


class Keypoint(Contract):
    position_px: Point2
    confidence: Confidence


class VehicleDetection(Contract):
    """One detector output in image space. Produced only from image pixels."""

    source_id: Identifier
    frame_index: int = Field(ge=0)
    capture_ts_ns: TimestampNs
    detector_id: Identifier
    detector_version: str = Field(min_length=1, max_length=64)
    confidence: Confidence
    box: OrientedBoxPx
    front: Keypoint | None = None
    rear: Keypoint | None = None
    origin: DataOrigin


class VehiclePose(Contract):
    """Single-frame pose estimate in world coordinates, before temporal tracking."""

    calibration_id: Identifier
    capture_ts_ns: TimestampNs
    position_m: Point2
    heading_rad: Radians | None
    heading_ambiguous_180: bool = Field(
        default=False, description="True if front/back could not be distinguished."
    )
    length_m: PosMetres | None = None
    width_m: PosMetres | None = None
    position_sigma_m: NonNegMetres
    heading_sigma_rad: NonNegRadians | None = None
    confidence: Confidence
    source: MeasurementSource


class WorldVehicleState(Contract):
    """Tracked vehicle state at one instant. Units: m, s, rad. None = not measured."""

    vehicle_track_id: Identifier
    capture_ts_ns: TimestampNs
    position_m: Point2
    heading_rad: Radians | None = None
    velocity_mps: Point2 | None = None
    speed_mps: float | None = Field(default=None, ge=0.0)
    course_rad: Radians | None = Field(default=None, description="Direction of travel.")
    drift_angle_rad: Radians | None = Field(default=None, description="heading - course.")
    yaw_rate_radps: float | None = None
    acceleration_mps2: Point2 | None = None
    length_m: PosMetres | None = None
    width_m: PosMetres | None = None
    course_progress_m: NonNegMetres | None = None
    position_sigma_m: NonNegMetres
    heading_sigma_rad: NonNegRadians | None = None
    tracking_confidence: Confidence
    source: MeasurementSource
    origin: DataOrigin

    @model_validator(mode="after")
    def _check(self) -> WorldVehicleState:
        if self.velocity_mps is not None and self.speed_mps is not None:
            vx, vy = self.velocity_mps
            if abs((vx * vx + vy * vy) ** 0.5 - self.speed_mps) > 1e-6 * max(1.0, self.speed_mps):
                raise ValueError("speed_mps is inconsistent with velocity_mps")
        if self.drift_angle_rad is not None and (
            self.heading_rad is None or self.course_rad is None
        ):
            raise ValueError("drift angle requires both heading and course")
        return self


class IdentityStatus(StrEnum):
    CONFIRMED = "confirmed"
    UNCERTAIN = "uncertain"


class ReviewInterval(Contract):
    start_ts_ns: TimestampNs
    end_ts_ns: TimestampNs
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _check(self) -> ReviewInterval:
        if self.end_ts_ns < self.start_ts_ns:
            raise ValueError("review interval end before start")
        return self


class VehicleTrack(Contract):
    vehicle_track_id: Identifier
    label: str | None = Field(default=None, max_length=200)
    identity_status: IdentityStatus = IdentityStatus.CONFIRMED
    review_intervals: tuple[ReviewInterval, ...] = ()
    states: tuple[WorldVehicleState, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> VehicleTrack:
        prev: int | None = None
        for s in self.states:
            if s.vehicle_track_id != self.vehicle_track_id:
                raise ValueError("state belongs to a different vehicle track")
            if prev is not None and s.capture_ts_ns <= prev:
                raise ValueError("state timestamps must strictly increase")
            prev = s.capture_ts_ns
        if self.review_intervals and self.identity_status is IdentityStatus.CONFIRMED:
            raise ValueError("a track with open review intervals cannot be CONFIRMED")
        return self


class VehicleFootprint(Contract):
    """Plan-view rectangle of a vehicle in world metres (schema 0.2.0)."""

    center_m: Point2
    heading_rad: Radians
    length_m: PosMetres
    width_m: PosMetres
    corners_m: tuple[Point2, Point2, Point2, Point2] = Field(
        description="front-left, front-right, rear-right, rear-left"
    )
