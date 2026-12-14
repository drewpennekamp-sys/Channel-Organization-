"""Judging configuration, events and results.

Scores are always derived from RunEvents and measurements; a missing measurement is
recorded as None, never as full marks or zero.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import Field, model_validator

from rcdrift.contracts.base import (
    Confidence,
    Contract,
    DataOrigin,
    Identifier,
    NonNegMetres,
    Point2,
    ReviewStatus,
    TimestampNs,
    Version,
    unique_ids,
)


class JudgingMode(StrEnum):
    PRACTICE = "practice"
    SOLO_QUALIFYING = "solo_qualifying"
    TANDEM = "tandem"


class CriterionKind(StrEnum):
    LINE = "line"
    ANGLE = "angle"
    CLIPPING = "clipping"
    INITIATION = "initiation"
    TRANSITION = "transition"
    PROXIMITY = "proximity"
    STYLE = "style"
    OTHER = "other"


class ScoringCriterion(Contract):
    criterion_id: Identifier
    kind: CriterionKind
    max_points: float = Field(gt=0.0)
    requires_human_review: bool = False
    description: str = Field(default="", max_length=1000)

    @model_validator(mode="after")
    def _check(self) -> ScoringCriterion:
        if self.kind is CriterionKind.STYLE and not self.requires_human_review:
            raise ValueError("STYLE criteria must require human review until validated")
        return self


class RuleProfile(Contract):
    profile_id: Identifier
    version: Version = 1
    name: str = Field(min_length=1, max_length=200)
    mode: JudgingMode
    criteria: tuple[ScoringCriterion, ...] = Field(min_length=1)
    is_illustrative_example: bool = Field(
        default=False, description="True for sample profiles that are not approved rules."
    )

    @model_validator(mode="after")
    def _check(self) -> RuleProfile:
        unique_ids([c.criterion_id for c in self.criteria], "criterion")
        return self

    @property
    def max_total_points(self) -> float:
        return sum(c.max_points for c in self.criteria)


class RunEventKind(StrEnum):
    DEDUCTION = "deduction"
    CLIP_HIT = "clip_hit"
    CLIP_MISS = "clip_miss"
    SPINOUT = "spinout"
    STRAIGHTENING = "straightening"
    OFF_TRACK = "off_track"
    CONTACT_SUSPECTED = "contact_suspected"
    IDENTITY_UNCERTAIN = "identity_uncertain"
    MEASUREMENT_GAP = "measurement_gap"


class RunEvent(Contract):
    """An explainable judging event: when, where, what was measured, which rule."""

    event_id: Identifier
    session_id: Identifier
    run_id: Identifier
    kind: RunEventKind
    capture_ts_ns: TimestampNs
    vehicle_track_id: Identifier | None = None
    course_progress_m: NonNegMetres | None = None
    position_m: Point2 | None = None
    criterion_id: Identifier | None = None
    points_delta: float | None = Field(default=None, le=0.0)
    rule_reference: str = Field(min_length=1, max_length=200)
    measurements: dict[str, float] = Field(default_factory=dict)
    confidence: Confidence
    review: ReviewStatus = ReviewStatus.NOT_REQUIRED
    origin: DataOrigin

    @model_validator(mode="after")
    def _check(self) -> RunEvent:
        if self.points_delta is not None and self.criterion_id is None:
            raise ValueError("a points deduction must name its criterion")
        return self


class ScoreSnapshot(Contract):
    session_id: Identifier
    run_id: Identifier
    vehicle_track_id: Identifier
    rule_profile_id: Identifier
    rule_profile_version: Version
    as_of_ts_ns: TimestampNs
    criterion_scores: dict[str, float | None] = Field(
        description="criterion_id -> points; None means not measurable/not yet scored."
    )
    measurement_coverage: Confidence = Field(
        description="Fraction of the run with valid measurements, in [0, 1]."
    )
    provisional: bool = True
    origin: DataOrigin

    @property
    def total_points(self) -> float | None:
        """Sum of criteria, or None if any criterion is unscored."""
        vals = list(self.criterion_scores.values())
        if any(v is None for v in vals):
            return None
        return float(sum(v for v in vals if v is not None))


class SessionStatus(StrEnum):
    SETUP = "setup"
    LIVE = "live"
    UNDER_REVIEW = "under_review"
    FINAL = "final"


class JudgingSession(Contract):
    """Pins every versioned input so results are reproducible."""

    session_id: Identifier
    created_at: datetime
    mode: JudgingMode
    origin: DataOrigin
    track_id: Identifier
    track_version: Version
    calibration_id: Identifier
    reference_id: Identifier | None = None
    reference_version: Version | None = None
    rule_profile_id: Identifier
    rule_profile_version: Version
    software_version: str = Field(min_length=1, max_length=64)
    model_versions: dict[str, str] = Field(default_factory=dict)
    status: SessionStatus = SessionStatus.SETUP

    @model_validator(mode="after")
    def _check(self) -> JudgingSession:
        if (self.reference_id is None) != (self.reference_version is None):
            raise ValueError("reference id and version must be set together")
        return self


class ResultEntry(Contract):
    driver_id: Identifier
    total_points: float | None
    rank: int | None = Field(default=None, ge=1)
    needs_review: bool = False


class CompetitionResult(Contract):
    session_id: Identifier
    entries: tuple[ResultEntry, ...]
    provisional: bool = True
    reviewed_by: str | None = Field(default=None, max_length=200)
    origin: DataOrigin

    @model_validator(mode="after")
    def _check(self) -> CompetitionResult:
        unique_ids([e.driver_id for e in self.entries], "driver")
        if not self.provisional:
            if not self.reviewed_by:
                raise ValueError("final results must record a reviewer")
            if any(e.needs_review for e in self.entries):
                raise ValueError("final results cannot contain entries needing review")
        return self
