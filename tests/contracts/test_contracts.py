import math
from datetime import UTC, datetime

import numpy as np
import pytest
from pydantic import ValidationError

from rcdrift.contracts import (
    CalibrationMethod,
    CalibrationProfile,
    CalibrationValidation,
    CameraIntrinsics,
    ClipKind,
    ClippingZone,
    CompetitionResult,
    CourseGate,
    CriterionKind,
    DataOrigin,
    FrameMetadata,
    FramePacket,
    FrameSourceKind,
    GateKind,
    IdentityStatus,
    JudgingMode,
    JudgingSession,
    MeasurementSource,
    PixelFormat,
    ReferenceMethod,
    ReferenceSample,
    ReferenceTrajectory,
    ReplayMetadata,
    ResultEntry,
    ReviewInterval,
    RuleProfile,
    RunEvent,
    RunEventKind,
    ScoreSnapshot,
    ScoringCriterion,
    TrackMap,
    TrackMapStatus,
    VehicleTrack,
    WorldVehicleState,
)

NOW = datetime(2026, 1, 1, tzinfo=UTC)
IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def _meta(**kw: object) -> FrameMetadata:
    base: dict[str, object] = dict(
        source_id="cam-1", source_kind=FrameSourceKind.VIDEO_FILE, origin=DataOrigin.REAL,
        frame_index=0, capture_ts_ns=0, width=4, height=3, pixel_format=PixelFormat.BGR8,
    )
    base.update(kw)
    return FrameMetadata(**base)  # type: ignore[arg-type]


def _state(ts: int, track: str = "car-1", **kw: object) -> WorldVehicleState:
    base: dict[str, object] = dict(
        vehicle_track_id=track, capture_ts_ns=ts, position_m=(0.0, 0.0),
        position_sigma_m=0.01, tracking_confidence=0.8, source=MeasurementSource.OBSERVED,
        origin=DataOrigin.REAL,
    )
    base.update(kw)
    return WorldVehicleState(**base)  # type: ignore[arg-type]


# --- base behaviour ---------------------------------------------------------------

def test_contracts_are_frozen_and_strict() -> None:
    m = _meta()
    with pytest.raises(ValidationError):
        m.frame_index = 5  # type: ignore[misc]
    with pytest.raises(ValidationError):
        _meta(unexpected_field=1)


def test_schema_major_version_checked() -> None:
    assert _meta(schema_version="0.9.3").schema_version == "0.9.3"
    with pytest.raises(ValidationError):
        _meta(schema_version="1.0.0")
    with pytest.raises(ValidationError):
        _meta(schema_version="banana")


def test_non_finite_rejected() -> None:
    with pytest.raises(ValidationError):
        _state(0, position_sigma_m=math.inf)
    with pytest.raises(ValidationError):
        _state(0, position_m=(math.nan, 0.0))


def test_identifier_pattern() -> None:
    with pytest.raises(ValidationError):
        _meta(source_id="has space")
    with pytest.raises(ValidationError):
        _meta(source_id="")


# --- frames -----------------------------------------------------------------------

def test_frame_packet_shape_validation() -> None:
    FramePacket(_meta(), np.zeros((3, 4, 3), dtype=np.uint8))
    FramePacket(_meta(pixel_format=PixelFormat.GRAY8), np.zeros((3, 4), dtype=np.uint8))
    FramePacket(_meta(), None)
    with pytest.raises(ValueError):
        FramePacket(_meta(), np.zeros((4, 3, 3), dtype=np.uint8))
    with pytest.raises(ValueError):
        FramePacket(_meta(), np.zeros((3, 4, 3), dtype=np.float32))  # type: ignore[arg-type]


# --- calibration ------------------------------------------------------------------

def _calib(**kw: object) -> CalibrationProfile:
    base: dict[str, object] = dict(
        calibration_id="cal-1", camera_id="cam-1", created_at=NOW,
        method=CalibrationMethod.MANUAL_POINTS, image_to_ground_homography=IDENTITY,
        correspondence_count=6,
    )
    base.update(kw)
    return CalibrationProfile(**base)  # type: ignore[arg-type]


def test_calibration_rules() -> None:
    assert _calib().validation is CalibrationValidation.UNVALIDATED
    with pytest.raises(ValidationError):  # singular
        _calib(image_to_ground_homography=((1, 2, 3), (2, 4, 6), (0, 0, 1)))
    with pytest.raises(ValidationError):  # too few points
        _calib(correspondence_count=3)
    with pytest.raises(ValidationError):  # PASSED without measured holdout error
        _calib(validation=CalibrationValidation.PASSED)
    ok = _calib(validation=CalibrationValidation.PASSED, holdout_rmse_m=0.012)
    assert CalibrationProfile.model_validate_json(ok.model_dump_json()) == ok


def test_intrinsics_distortion_count() -> None:
    CameraIntrinsics(fx=1000, fy=1000, cx=960, cy=540, image_width=1920, image_height=1080,
                     distortion_model="opencv_radtan", distortion_coeffs=(0.1, -0.05, 0, 0, 0))
    with pytest.raises(ValidationError):
        CameraIntrinsics(fx=1000, fy=1000, cx=960, cy=540, image_width=1920,
                         image_height=1080, distortion_model="opencv_radtan",
                         distortion_coeffs=(0.1,))


# --- track ------------------------------------------------------------------------

def _zone(confirmed: bool) -> ClippingZone:
    return ClippingZone(zone_id="oz-1", kind=ClipKind.OUTSIDE_ZONE,
                        polygon=((0, 0), (1, 0), (1, 1)), confirmed_by_operator=confirmed)


def test_track_map_approval_requires_operator_confirmation() -> None:
    draft = TrackMap(track_id="t1", name="Test", clipping_zones=(_zone(False),))
    assert draft.status is TrackMapStatus.DRAFT
    with pytest.raises(ValidationError, match="direction"):
        TrackMap(track_id="t1", name="Test", status=TrackMapStatus.APPROVED)
    with pytest.raises(ValidationError, match="clipping"):
        TrackMap(track_id="t1", name="Test", clipping_zones=(_zone(False),),
                 course_direction="clockwise", direction_confirmed=True,
                 status=TrackMapStatus.APPROVED)
    ok = TrackMap(track_id="t1", name="Test", clipping_zones=(_zone(True),),
                  gates=(CourseGate(gate_id="g1", kind=GateKind.START, p1=(0, 0), p2=(0, 1),
                                    confirmed_by_operator=True),),
                  course_direction="clockwise", direction_confirmed=True,
                  status=TrackMapStatus.APPROVED)
    assert TrackMap.model_validate_json(ok.model_dump_json()) == ok


def test_track_map_duplicate_ids() -> None:
    with pytest.raises(ValidationError, match="duplicate"):
        TrackMap(track_id="t1", name="Test", clipping_zones=(_zone(False), _zone(False)))


# --- vehicle ----------------------------------------------------------------------

def test_world_state_consistency() -> None:
    _state(0, velocity_mps=(3.0, 4.0), speed_mps=5.0)
    with pytest.raises(ValidationError, match="inconsistent"):
        _state(0, velocity_mps=(3.0, 4.0), speed_mps=4.0)
    with pytest.raises(ValidationError, match="drift angle"):
        _state(0, heading_rad=0.1, drift_angle_rad=0.1)
    with pytest.raises(ValidationError):  # heading must be wrapped
        _state(0, heading_rad=math.pi)


def test_vehicle_track_ordering_and_identity() -> None:
    VehicleTrack(vehicle_track_id="car-1", states=(_state(0), _state(10)))
    with pytest.raises(ValidationError, match="increase"):
        VehicleTrack(vehicle_track_id="car-1", states=(_state(10), _state(10)))
    with pytest.raises(ValidationError, match="different"):
        VehicleTrack(vehicle_track_id="car-1", states=(_state(0, track="car-2"),))
    iv = ReviewInterval(start_ts_ns=0, end_ts_ns=5, reason="cars overlapped")
    with pytest.raises(ValidationError, match="CONFIRMED"):
        VehicleTrack(vehicle_track_id="car-1", review_intervals=(iv,))
    VehicleTrack(vehicle_track_id="car-1", review_intervals=(iv,),
                 identity_status=IdentityStatus.UNCERTAIN)


# --- reference --------------------------------------------------------------------

def _sample(p: float) -> ReferenceSample:
    return ReferenceSample(progress_m=p, position_m=(p, 0.0), heading_rad=0.0,
                           drift_angle_min_rad=0.5, drift_angle_max_rad=0.9,
                           corridor_half_width_m=0.15)


def test_reference_trajectory_rules() -> None:
    ReferenceTrajectory(reference_id="r1", track_id="t1", track_version=1,
                        method=ReferenceMethod.GEOMETRIC, samples=(_sample(0), _sample(1)))
    with pytest.raises(ValidationError, match="increase"):
        ReferenceTrajectory(reference_id="r1", track_id="t1", track_version=1,
                            method=ReferenceMethod.GEOMETRIC,
                            samples=(_sample(1), _sample(1)))
    with pytest.raises(ValidationError, match="approved"):
        ReferenceTrajectory(reference_id="r1", track_id="t1", track_version=1,
                            method=ReferenceMethod.GEOMETRIC,
                            samples=(_sample(0), _sample(1)), locked=True)
    with pytest.raises(ValidationError, match="expert"):
        ReferenceTrajectory(reference_id="r1", track_id="t1", track_version=1,
                            method=ReferenceMethod.EXPERT, samples=(_sample(0), _sample(1)))
    with pytest.raises(ValidationError):
        ReferenceSample(progress_m=0, position_m=(0, 0), heading_rad=0,
                        drift_angle_min_rad=0.9, drift_angle_max_rad=0.5,
                        corridor_half_width_m=0.1)


# --- scoring ----------------------------------------------------------------------

def test_rule_profile_example_and_style_review() -> None:
    profile = RuleProfile(
        profile_id="example-40-40-20", name="Illustrative 40/40/20",
        mode=JudgingMode.SOLO_QUALIFYING, is_illustrative_example=True,
        criteria=(
            ScoringCriterion(criterion_id="line", kind=CriterionKind.LINE, max_points=40),
            ScoringCriterion(criterion_id="angle", kind=CriterionKind.ANGLE, max_points=40),
            ScoringCriterion(criterion_id="style", kind=CriterionKind.STYLE, max_points=20,
                             requires_human_review=True),
        ),
    )
    assert profile.max_total_points == 100.0
    with pytest.raises(ValidationError, match="human review"):
        ScoringCriterion(criterion_id="style", kind=CriterionKind.STYLE, max_points=20)


def test_score_snapshot_missing_measurement_is_not_scored() -> None:
    snap = ScoreSnapshot(session_id="s1", run_id="r1", vehicle_track_id="car-1",
                         rule_profile_id="p1", rule_profile_version=1, as_of_ts_ns=0,
                         criterion_scores={"line": 31.5, "angle": None},
                         measurement_coverage=0.6, origin=DataOrigin.SYNTHETIC)
    assert snap.total_points is None  # neither full marks nor zero
    full = snap.model_copy(update={"criterion_scores": {"line": 31.5, "angle": 28.0}})
    assert full.total_points == pytest.approx(59.5)


def test_run_event_traceability() -> None:
    RunEvent(event_id="e1", session_id="s1", run_id="r1", kind=RunEventKind.CLIP_MISS,
             capture_ts_ns=5, criterion_id="line", points_delta=-2.0,
             rule_reference="example/line/clip-miss", measurements={"min_gap_m": 0.21},
             confidence=0.9, origin=DataOrigin.SYNTHETIC)
    with pytest.raises(ValidationError, match="criterion"):
        RunEvent(event_id="e1", session_id="s1", run_id="r1", kind=RunEventKind.DEDUCTION,
                 capture_ts_ns=5, points_delta=-2.0, rule_reference="x", confidence=0.9,
                 origin=DataOrigin.SYNTHETIC)
    with pytest.raises(ValidationError):  # deductions cannot be positive
        RunEvent(event_id="e1", session_id="s1", run_id="r1", kind=RunEventKind.DEDUCTION,
                 capture_ts_ns=5, criterion_id="line", points_delta=1.0, rule_reference="x",
                 confidence=0.9, origin=DataOrigin.SYNTHETIC)


def test_session_and_results() -> None:
    JudgingSession(session_id="s1", created_at=NOW, mode=JudgingMode.TANDEM,
                   origin=DataOrigin.SYNTHETIC, track_id="t1", track_version=1,
                   calibration_id="cal-1", rule_profile_id="p1", rule_profile_version=1,
                   software_version="0.1.0")
    with pytest.raises(ValidationError):
        JudgingSession(session_id="s1", created_at=NOW, mode=JudgingMode.TANDEM,
                       origin=DataOrigin.SYNTHETIC, track_id="t1", track_version=1,
                       calibration_id="cal-1", reference_id="r1", rule_profile_id="p1",
                       rule_profile_version=1, software_version="0.1.0")
    entries = (ResultEntry(driver_id="d1", total_points=80, rank=1),
               ResultEntry(driver_id="d2", total_points=None, needs_review=True))
    CompetitionResult(session_id="s1", entries=entries, origin=DataOrigin.REAL)
    with pytest.raises(ValidationError):
        CompetitionResult(session_id="s1", entries=entries, provisional=False,
                          reviewed_by="Chief judge", origin=DataOrigin.REAL)


def test_replay_paths_are_relative() -> None:
    ok = ReplayMetadata(replay_id="rp1", session_id="s1", run_id="r1", source_ids=("cam-1",),
                        video_relpath="s1/r1/cam-1.mp4", start_ts_ns=0, end_ts_ns=10,
                        frame_count=1, origin=DataOrigin.REAL)
    assert ok.video_relpath.startswith("s1")
    for bad in ("/etc/passwd", "C:\\x.mp4", "a/../../b.mp4", "\\\\server\\x"):
        with pytest.raises(ValidationError):
            ReplayMetadata(replay_id="rp1", session_id="s1", run_id="r1",
                           source_ids=("cam-1",), video_relpath=bad, start_ts_ns=0,
                           end_ts_ns=10, frame_count=1, origin=DataOrigin.REAL)


def test_schema_0_1_frame_metadata_still_loads() -> None:
    """0.2.0 is additive: a 0.1.0 FrameMetadata without time_domain still validates."""
    from rcdrift.contracts import FrameMetadata, TimeDomain

    fm = FrameMetadata.model_validate({
        "schema_version": "0.1.0", "source_id": "cam-1", "source_kind": "video_file",
        "origin": "real", "frame_index": 3, "capture_ts_ns": 1000, "width": 640,
        "height": 480, "pixel_format": "bgr8"})
    assert fm.time_domain == TimeDomain.CAPTURE_MONOTONIC
