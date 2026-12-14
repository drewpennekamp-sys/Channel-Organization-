"""Versioned, typed data contracts exchanged between engine components.

See docs/data-contracts.md for semantics, units and lifecycles.
"""

from rcdrift.contracts.base import (
    CONTRACT_SCHEMA_VERSION,
    Contract,
    DataOrigin,
    MeasurementSource,
    ReviewStatus,
    TimeDomain,
)
from rcdrift.contracts.camera import (
    CalibrationMethod,
    CalibrationProfile,
    CalibrationValidation,
    CameraIntrinsics,
    CameraProfile,
)
from rcdrift.contracts.course import CourseProgressEstimate, ProgressStatus
from rcdrift.contracts.events import MeasurementEvent, MeasurementEventKind
from rcdrift.contracts.frame import FrameMetadata, FramePacket, FrameSourceKind, PixelFormat
from rcdrift.contracts.observation import ObservationFrame, VehicleObservation
from rcdrift.contracts.reference import ReferenceMethod, ReferenceSample, ReferenceTrajectory
from rcdrift.contracts.replay import ReplayMetadata
from rcdrift.contracts.scoring import (
    CompetitionResult,
    CriterionKind,
    JudgingMode,
    JudgingSession,
    ResultEntry,
    RuleProfile,
    RunEvent,
    RunEventKind,
    ScoreSnapshot,
    ScoringCriterion,
    SessionStatus,
)
from rcdrift.contracts.track import (
    BoundaryKind,
    ClipKind,
    ClippingZone,
    CourseGate,
    GateKind,
    TrackBoundary,
    TrackMap,
    TrackMapStatus,
)
from rcdrift.contracts.vehicle import (
    IdentityStatus,
    Keypoint,
    OrientedBoxPx,
    ReviewInterval,
    VehicleDetection,
    VehicleFootprint,
    VehiclePose,
    VehicleTrack,
    WorldVehicleState,
)

__all__ = [
    "CONTRACT_SCHEMA_VERSION",
    "BoundaryKind",
    "CalibrationMethod",
    "CalibrationProfile",
    "CalibrationValidation",
    "CameraIntrinsics",
    "CameraProfile",
    "ClipKind",
    "ClippingZone",
    "CompetitionResult",
    "Contract",
    "CourseGate",
    "CourseProgressEstimate",
    "CriterionKind",
    "DataOrigin",
    "FrameMetadata",
    "FramePacket",
    "FrameSourceKind",
    "GateKind",
    "IdentityStatus",
    "JudgingMode",
    "JudgingSession",
    "Keypoint",
    "MeasurementEvent",
    "MeasurementEventKind",
    "MeasurementSource",
    "ObservationFrame",
    "OrientedBoxPx",
    "PixelFormat",
    "ProgressStatus",
    "ReferenceMethod",
    "ReferenceSample",
    "ReferenceTrajectory",
    "ReplayMetadata",
    "ResultEntry",
    "ReviewInterval",
    "ReviewStatus",
    "RuleProfile",
    "RunEvent",
    "RunEventKind",
    "ScoreSnapshot",
    "ScoringCriterion",
    "SessionStatus",
    "TimeDomain",
    "TrackBoundary",
    "TrackMap",
    "TrackMapStatus",
    "VehicleDetection",
    "VehicleFootprint",
    "VehicleObservation",
    "VehiclePose",
    "VehicleTrack",
    "WorldVehicleState",
]
