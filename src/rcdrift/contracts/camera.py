"""Camera and calibration contracts."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

import numpy as np
from pydantic import Field, field_validator, model_validator

from rcdrift.contracts.base import Contract, Identifier, NonNegMetres, Version
from rcdrift.contracts.frame import FrameSourceKind

Matrix3 = tuple[
    tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]
]


class CameraIntrinsics(Contract):
    fx: float = Field(gt=0.0)
    fy: float = Field(gt=0.0)
    cx: float
    cy: float
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    distortion_model: Literal["none", "opencv_radtan"] = "none"
    distortion_coeffs: tuple[float, ...] = ()

    @model_validator(mode="after")
    def _check_distortion(self) -> CameraIntrinsics:
        n = len(self.distortion_coeffs)
        if self.distortion_model == "none" and n != 0:
            raise ValueError("distortion_model 'none' must have no coefficients")
        if self.distortion_model == "opencv_radtan" and n not in (4, 5, 8):
            raise ValueError("opencv_radtan needs 4, 5 or 8 coefficients")
        return self


class CameraProfile(Contract):
    camera_id: Identifier
    display_name: str = Field(min_length=1, max_length=200)
    source_kind: FrameSourceKind
    nominal_fps: float = Field(gt=0.0, le=1000.0)
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    intrinsics: CameraIntrinsics | None = None
    mount_height_m: NonNegMetres | None = Field(
        default=None, description="Approximate lens height above the track surface."
    )


class CalibrationMethod(StrEnum):
    MANUAL_POINTS = "manual_points"
    FIDUCIAL_MARKERS = "fiducial_markers"
    TRACK_DIMENSIONS = "track_dimensions"
    SIMULATOR_EXACT = "simulator_exact"


class CalibrationValidation(StrEnum):
    UNVALIDATED = "unvalidated"
    PASSED = "passed"
    FAILED = "failed"


class CalibrationProfile(Contract):
    """Maps undistorted image pixels to the world ground plane (Z = 0).

    The homography is ONLY valid for points on the ground plane. Points on a car roof
    project with parallax error; height compensation is a separate, later step.
    """

    calibration_id: Identifier
    version: Version = 1
    camera_id: Identifier
    created_at: datetime
    method: CalibrationMethod
    image_to_ground_homography: Matrix3
    intrinsics: CameraIntrinsics | None = None
    correspondence_count: int = Field(ge=0)
    reprojection_rmse_m: NonNegMetres | None = Field(
        default=None, description="RMS ground-plane error on calibration points."
    )
    holdout_rmse_m: NonNegMetres | None = Field(
        default=None, description="RMS ground-plane error on points NOT used to fit."
    )
    validation: CalibrationValidation = CalibrationValidation.UNVALIDATED
    reference_image_sha256: str | None = Field(
        default=None, pattern=r"^[0-9a-f]{64}$",
        description="Hash of the frame used to calibrate; basis for camera-movement checks.",
    )
    notes: str = ""

    @field_validator("image_to_ground_homography")
    @classmethod
    def _check_h(cls, h: Matrix3) -> Matrix3:
        arr = np.asarray(h, dtype=float)
        if not np.all(np.isfinite(arr)):
            raise ValueError("homography must be finite")
        cond = np.linalg.cond(arr)
        if not np.isfinite(cond) or cond > 1e12:
            raise ValueError("homography is singular or ill-conditioned")
        return h

    @model_validator(mode="after")
    def _check_validation(self) -> CalibrationProfile:
        if self.validation is CalibrationValidation.PASSED and self.holdout_rmse_m is None:
            raise ValueError("PASSED calibration requires a measured holdout_rmse_m")
        if self.method is not CalibrationMethod.SIMULATOR_EXACT and self.correspondence_count < 4:
            raise ValueError("a homography needs at least 4 point correspondences")
        return self
