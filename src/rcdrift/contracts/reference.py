"""Reference ("ideal") drift trajectory contracts."""

from __future__ import annotations

from enum import StrEnum
from itertools import pairwise

from pydantic import Field, model_validator

from rcdrift.contracts.base import (
    Contract,
    Identifier,
    NonNegMetres,
    Point2,
    PosMetres,
    Radians,
    Version,
)


class ReferenceMethod(StrEnum):
    GEOMETRIC = "geometric"
    EXPERT = "expert"
    HYBRID = "hybrid"
    MANUAL = "manual"


class ReferenceSample(Contract):
    progress_m: NonNegMetres
    position_m: Point2
    heading_rad: Radians
    drift_angle_min_rad: Radians | None = None
    drift_angle_max_rad: Radians | None = None
    speed_min_mps: float | None = Field(default=None, ge=0.0)
    speed_max_mps: float | None = Field(default=None, ge=0.0)
    corridor_half_width_m: PosMetres

    @model_validator(mode="after")
    def _check(self) -> ReferenceSample:
        lo, hi = self.drift_angle_min_rad, self.drift_angle_max_rad
        if (lo is None) != (hi is None):
            raise ValueError("drift angle min/max must both be set or both be None")
        if lo is not None and hi is not None and lo > hi:
            raise ValueError("drift_angle_min_rad must be <= drift_angle_max_rad")
        smin, smax = self.speed_min_mps, self.speed_max_mps
        if smin is not None and smax is not None and smin > smax:
            raise ValueError("speed_min_mps must be <= speed_max_mps")
        return self


class ReferenceTrajectory(Contract):
    reference_id: Identifier
    version: Version = 1
    track_id: Identifier
    track_version: Version
    method: ReferenceMethod
    samples: tuple[ReferenceSample, ...] = Field(min_length=2)
    expert_run_ids: tuple[Identifier, ...] = ()
    approved_by: str | None = Field(default=None, max_length=200)
    locked: bool = False

    @model_validator(mode="after")
    def _check(self) -> ReferenceTrajectory:
        prog = [s.progress_m for s in self.samples]
        if any(b <= a for a, b in pairwise(prog)):
            raise ValueError("sample progress_m must strictly increase")
        if self.locked and not self.approved_by:
            raise ValueError("a locked reference must record who approved it")
        needs_runs = self.method in (ReferenceMethod.EXPERT, ReferenceMethod.HYBRID)
        if needs_runs and not self.expert_run_ids:
            raise ValueError(f"{self.method.value} reference must list its expert runs")
        return self
