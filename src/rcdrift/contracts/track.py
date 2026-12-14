"""Track map contracts. Coordinates are world metres (see docs/coordinate-system.md)."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field, model_validator

from rcdrift.contracts.base import (
    Contract,
    DataOrigin,
    Identifier,
    NonNegMetres,
    Point2,
    PosMetres,
    Version,
    unique_ids,
)


class BoundaryKind(StrEnum):
    INNER = "inner"
    OUTER = "outer"
    WALL = "wall"


class TrackBoundary(Contract):
    boundary_id: Identifier
    kind: BoundaryKind
    points: tuple[Point2, ...] = Field(min_length=2)
    closed: bool = False

    @model_validator(mode="after")
    def _check(self) -> TrackBoundary:
        if self.closed and len(self.points) < 3:
            raise ValueError("a closed boundary needs at least 3 points")
        return self


class ClipKind(StrEnum):
    OUTSIDE_ZONE = "outside_zone"
    INSIDE_CLIP = "inside_clip"


class ClippingZone(Contract):
    """A judged zone. ``polygon`` is the area the specified vehicle part must reach."""

    zone_id: Identifier
    kind: ClipKind
    polygon: tuple[Point2, ...] = Field(min_length=3)
    target_part: Literal["front", "rear", "any"] = "rear"
    course_progress_start_m: NonNegMetres | None = None
    course_progress_end_m: NonNegMetres | None = None
    confirmed_by_operator: bool = False

    @model_validator(mode="after")
    def _check(self) -> ClippingZone:
        s, e = self.course_progress_start_m, self.course_progress_end_m
        if (s is None) != (e is None):
            raise ValueError("progress start/end must both be set or both be None")
        if s is not None and e is not None and e < s:
            raise ValueError("course_progress_end_m must be >= start")
        return self


class GateKind(StrEnum):
    START = "start"
    FINISH = "finish"
    INITIATION = "initiation"
    TRANSITION = "transition"


class CourseGate(Contract):
    """A line segment the car crosses, e.g. the initiation line."""

    gate_id: Identifier
    kind: GateKind
    p1: Point2
    p2: Point2
    confirmed_by_operator: bool = False

    @model_validator(mode="after")
    def _check(self) -> CourseGate:
        if self.p1 == self.p2:
            raise ValueError("gate endpoints must differ")
        return self


class TrackMapStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"


class TrackMap(Contract):
    track_id: Identifier
    version: Version = 1
    name: str = Field(min_length=1, max_length=200)
    calibration_id: Identifier | None = None
    boundaries: tuple[TrackBoundary, ...] = ()
    clipping_zones: tuple[ClippingZone, ...] = ()
    gates: tuple[CourseGate, ...] = ()
    centerline: tuple[Point2, ...] | None = Field(default=None, min_length=2)
    centerline_closed: bool = Field(
        default=False, description="True if the route loops (last point joins the first)."
    )
    centerline_width_left_m: tuple[PosMetres, ...] | None = Field(
        default=None, description="Per-centerline-point distance to the left edge (0.2.0)."
    )
    centerline_width_right_m: tuple[PosMetres, ...] | None = Field(
        default=None, description="Per-centerline-point distance to the right edge (0.2.0)."
    )
    nominal_width_m: PosMetres | None = None
    origin: DataOrigin | None = Field(default=None, description="None = not recorded (0.1.0).")
    course_direction: Literal["clockwise", "counterclockwise", "unspecified"] = "unspecified"
    direction_confirmed: bool = False
    status: TrackMapStatus = TrackMapStatus.DRAFT

    @model_validator(mode="after")
    def _check(self) -> TrackMap:
        unique_ids([b.boundary_id for b in self.boundaries], "boundary")
        for widths in (self.centerline_width_left_m, self.centerline_width_right_m):
            if widths is not None and (
                self.centerline is None or len(widths) != len(self.centerline)
            ):
                raise ValueError("per-point widths must match the centerline length")
        unique_ids([z.zone_id for z in self.clipping_zones], "clipping zone")
        unique_ids([g.gate_id for g in self.gates], "gate")
        if self.status is TrackMapStatus.APPROVED:
            problems = []
            if self.course_direction == "unspecified" or not self.direction_confirmed:
                problems.append("course direction not confirmed")
            if any(not z.confirmed_by_operator for z in self.clipping_zones):
                problems.append("unconfirmed clipping zones")
            if any(not g.confirmed_by_operator for g in self.gates):
                problems.append("unconfirmed gates")
            if problems:
                raise ValueError("cannot approve track map: " + ", ".join(problems))
        return self
