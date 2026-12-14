"""Observed (possibly noisy/incomplete) vehicle measurements.

This is what a perception stage - or the simulator's corruption layer - hands to
measurement and scoring. It never contains privileged ground truth: identity is the
*observed* label, which can be wrong, and missing data stays missing.
"""

from __future__ import annotations

from pydantic import Field, model_validator

from rcdrift.contracts.base import (
    Confidence,
    Contract,
    DataOrigin,
    Identifier,
    NonNegMetres,
    NonNegRadians,
    Point2,
    PosMetres,
    Radians,
    TimeDomain,
    TimestampNs,
    unique_ids,
)


class VehicleObservation(Contract):
    observation_id: Identifier
    observed_label: Identifier = Field(
        description="Identity as assigned by the observer; may be wrong or swapped."
    )
    identity_confidence: Confidence
    position_m: Point2 | None = None
    position_sigma_m: NonNegMetres | None = None
    heading_rad: Radians | None = None
    heading_sigma_rad: NonNegRadians | None = None
    heading_ambiguous_180: bool = False
    length_m: PosMetres | None = None
    width_m: PosMetres | None = None
    appearance_signature: tuple[float, ...] = Field(
        default=(), description="Appearance descriptor for re-identification (unitless)."
    )
    confidence: Confidence

    @model_validator(mode="after")
    def _check(self) -> VehicleObservation:
        if self.position_m is None and self.heading_rad is None:
            raise ValueError("an observation must carry a position or a heading")
        if self.position_m is not None and self.position_sigma_m is None:
            raise ValueError("an observed position needs a position_sigma_m")
        return self


class ObservationFrame(Contract):
    """All vehicle observations for one frame of one source.

    A vehicle that was not observed is simply absent (never a fabricated placeholder).
    """

    source_id: Identifier
    frame_index: int = Field(ge=0)
    capture_ts_ns: TimestampNs
    time_domain: TimeDomain
    observations: tuple[VehicleObservation, ...] = ()
    dropped_before: int = Field(default=0, ge=0)
    origin: DataOrigin

    @model_validator(mode="after")
    def _check(self) -> ObservationFrame:
        unique_ids([o.observation_id for o in self.observations], "observation")
        return self
