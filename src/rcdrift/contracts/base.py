"""Shared base types for all data contracts.

Every contract is an immutable, strictly-validated pydantic model that serialises to
JSON. Each carries ``schema_version``; loading a payload whose major version differs
from ``CONTRACT_SCHEMA_VERSION`` is rejected.
"""

from __future__ import annotations

import math
from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

CONTRACT_SCHEMA_VERSION = "0.2.0"
_MAJOR = CONTRACT_SCHEMA_VERSION.split(".")[0]


class Contract(BaseModel):
    model_config = ConfigDict(
        frozen=True,
        extra="forbid",
        allow_inf_nan=False,
        validate_default=True,
        str_strip_whitespace=True,
    )

    schema_version: str = CONTRACT_SCHEMA_VERSION

    @field_validator("schema_version")
    @classmethod
    def _check_major(cls, v: str) -> str:
        parts = v.split(".")
        if len(parts) != 3 or not all(p.isdigit() for p in parts):
            raise ValueError(f"schema_version must be MAJOR.MINOR.PATCH, got {v!r}")
        if parts[0] != _MAJOR:
            raise ValueError(
                f"incompatible schema major version {v!r}; this build reads {_MAJOR}.x.x"
            )
        return v


def _finite(v: float) -> float:
    if not math.isfinite(v):
        raise ValueError("value must be finite")
    return v


# --- Scalar aliases (documentation + validation) ---------------------------------
Identifier = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$")]
Confidence = Annotated[float, Field(ge=0.0, le=1.0)]
"""Detector/tracker score in [0, 1]. NOT a calibrated probability unless documented."""
TimestampNs = Annotated[int, Field(ge=0)]
"""Monotonic capture clock, integer nanoseconds."""
Metres = Annotated[float, AfterValidator(_finite)]
NonNegMetres = Annotated[float, Field(ge=0.0)]
PosMetres = Annotated[float, Field(gt=0.0)]
Radians = Annotated[float, Field(ge=-math.pi, lt=math.pi)]
"""Angle wrapped to [-pi, pi). Use rcdrift.core.angles.normalize_angle before storing."""
NonNegRadians = Annotated[float, Field(ge=0.0)]
Point2 = tuple[float, float]
"""(x, y) in metres in the world ground plane unless the field name ends in ``_px``."""
Version = Annotated[int, Field(ge=1)]


class DataOrigin(StrEnum):
    """Where data came from. Synthetic results must never be reported as real."""

    REAL = "real"
    SYNTHETIC = "synthetic"


class MeasurementSource(StrEnum):
    """How a value was obtained. Only OBSERVED is a direct measurement."""

    OBSERVED = "observed"
    PREDICTED = "predicted"
    INTERPOLATED = "interpolated"
    MANUAL = "manual"
    SIMULATOR_GROUND_TRUTH = "simulator_ground_truth"


class TimeDomain(StrEnum):
    """Which clock a timestamp belongs to. Never difference timestamps across domains.

    - SIMULATION: integer ns since the start of a simulated scenario (exact, synthetic).
    - MEDIA: presentation time inside one recorded file (per file, starts near 0).
    - CAPTURE_MONOTONIC: a live machine's monotonic clock; its epoch is arbitrary and is
      only meaningful within one capture session on one machine.
    """

    SIMULATION = "simulation"
    MEDIA = "media"
    CAPTURE_MONOTONIC = "capture_monotonic"


class ReviewStatus(StrEnum):
    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    CONFIRMED = "confirmed"
    OVERRIDDEN = "overridden"


def unique_ids(ids: list[str], what: str) -> None:
    seen: set[str] = set()
    for i in ids:
        if i in seen:
            raise ValueError(f"duplicate {what} id {i!r}")
        seen.add(i)
