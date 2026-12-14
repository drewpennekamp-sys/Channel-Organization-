"""Synthetic pinhole camera for projection fixtures (Phase 3 preparation).

Camera frame follows OpenCV: x right, y down, z forward. World frame: X, Y on the
track plane, Z up. Pixel (0, 0) is the centre of the top-left pixel.

This is NOT the production calibration engine. It generates exact projections, the exact
ground-plane homography and noisy correspondences to test that engine later.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
import numpy.typing as npt

from rcdrift.contracts import (
    CalibrationMethod,
    CalibrationProfile,
    CameraIntrinsics,
    CameraProfile,
    FrameSourceKind,
)

FloatArray = npt.NDArray[np.float64]
SYNTHETIC_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)  # fixed for byte-reproducible exports


@dataclass(frozen=True)
class PinholeCamera:
    camera_id: str
    width: int
    height: int
    fx: float
    fy: float
    cx: float
    cy: float
    position: tuple[float, float, float]  # world metres
    rotation: tuple[tuple[float, float, float], ...]  # rows = camera axes in world coords
    distortion: tuple[float, float, float, float, float] = (0.0, 0.0, 0.0, 0.0, 0.0)

    def __post_init__(self) -> None:
        r = self.R
        if not np.allclose(r @ r.T, np.eye(3), atol=1e-9) or not np.isclose(
                np.linalg.det(r), 1.0, atol=1e-9):
            raise ValueError("rotation must be a proper orthonormal matrix")
        if self.width <= 0 or self.height <= 0 or self.fx <= 0 or self.fy <= 0:
            raise ValueError("image size and focal lengths must be positive")

    @property
    def R(self) -> FloatArray:  # noqa: N802
        return np.array(self.rotation, dtype=np.float64)

    @property
    def C(self) -> FloatArray:  # noqa: N802
        return np.array(self.position, dtype=np.float64)

    @property
    def K(self) -> FloatArray:  # noqa: N802
        return np.array([[self.fx, 0.0, self.cx], [0.0, self.fy, self.cy], [0.0, 0.0, 1.0]])

    # --- construction ----------------------------------------------------------------
    @staticmethod
    def look_at(camera_id: str, position: tuple[float, float, float],
                target: tuple[float, float, float], image_up_world: tuple[float, float, float],
                width: int, height: int, hfov_deg: float,
                distortion: tuple[float, float, float, float, float] = (0, 0, 0, 0, 0)
                ) -> PinholeCamera:
        """Camera at ``position`` looking at ``target``; ``image_up_world`` points to the
        top of the image (it must not be parallel to the viewing direction)."""
        if not 1.0 < hfov_deg < 179.0:
            raise ValueError("hfov_deg must be in (1, 179)")
        c = np.array(position, dtype=float)
        z = np.array(target, dtype=float) - c
        z /= np.linalg.norm(z)
        up = np.array(image_up_world, dtype=float)
        y = -(up - up.dot(z) * z)
        ny = np.linalg.norm(y)
        if ny < 1e-9:
            raise ValueError("image_up_world is parallel to the viewing direction")
        y /= ny
        x = np.cross(y, z)
        fx = (width / 2.0) / math.tan(math.radians(hfov_deg) / 2.0)
        rot = tuple(tuple(float(v) for v in row) for row in (x, y, z))
        return PinholeCamera(camera_id, width, height, fx, fx, (width - 1) / 2.0,
                             (height - 1) / 2.0, (float(c[0]), float(c[1]), float(c[2])),
                             rot, tuple(float(d) for d in distortion))  # type: ignore[arg-type]

    @staticmethod
    def overhead(camera_id: str, center_xy: tuple[float, float], height_m: float,
                 width: int = 1920, height: int = 1080, hfov_deg: float = 90.0
                 ) -> PinholeCamera:
        return PinholeCamera.look_at(camera_id, (center_xy[0], center_xy[1], height_m),
                                     (center_xy[0], center_xy[1], 0.0), (0.0, 1.0, 0.0),
                                     width, height, hfov_deg)

    # --- projection --------------------------------------------------------------------
    def to_camera(self, points_world: FloatArray) -> FloatArray:
        pts = np.atleast_2d(np.asarray(points_world, dtype=np.float64))
        result: FloatArray = (pts - self.C) @ self.R.T
        return result

    def _distort(self, x: FloatArray, y: FloatArray) -> tuple[FloatArray, FloatArray]:
        k1, k2, p1, p2, k3 = self.distortion
        r2 = x * x + y * y
        radial = 1 + k1 * r2 + k2 * r2 * r2 + k3 * r2 ** 3
        xd = x * radial + 2 * p1 * x * y + p2 * (r2 + 2 * x * x)
        yd = y * radial + p1 * (r2 + 2 * y * y) + 2 * p2 * x * y
        return xd, yd

    def project(self, points_world: FloatArray) -> tuple[FloatArray, npt.NDArray[np.bool_],
                                                         npt.NDArray[np.bool_]]:
        """Pixels (N,2), in_front mask, in_image mask. Points behind the camera -> NaN."""
        pc = self.to_camera(points_world)
        in_front = pc[:, 2] > 1e-9
        z = np.where(in_front, pc[:, 2], np.nan)
        x, y = pc[:, 0] / z, pc[:, 1] / z
        xd, yd = self._distort(x, y)
        uv = np.column_stack((self.fx * xd + self.cx, self.fy * yd + self.cy))
        in_image = in_front & (uv[:, 0] >= -0.5) & (uv[:, 0] <= self.width - 0.5) & (
            uv[:, 1] >= -0.5) & (uv[:, 1] <= self.height - 0.5)
        return uv, in_front, in_image

    def undistort_pixels(self, uv: FloatArray, iterations: int = 20) -> FloatArray:
        """Invert the distortion model by fixed-point iteration (normalised coords)."""
        uv = np.atleast_2d(np.asarray(uv, dtype=np.float64))
        xd = (uv[:, 0] - self.cx) / self.fx
        yd = (uv[:, 1] - self.cy) / self.fy
        if not any(self.distortion):
            return uv.copy()
        x, y = xd.copy(), yd.copy()
        for _ in range(iterations):
            dx, dy = self._distort(x, y)
            x, y = x - (dx - xd), y - (dy - yd)
        return np.column_stack((self.fx * x + self.cx, self.fy * y + self.cy))

    def ground_to_image_homography(self) -> FloatArray:
        r = self.R
        t = -r @ self.C
        h = self.K @ np.column_stack((r[:, 0], r[:, 1], t))
        result: FloatArray = h / h[2, 2]
        return result

    def image_to_ground_homography(self) -> FloatArray:
        h = np.linalg.inv(self.ground_to_image_homography())
        result: FloatArray = h / h[2, 2]
        return result

    def pixels_to_ground(self, uv: FloatArray) -> FloatArray:
        """Back-project (undistorted first) pixels onto the Z=0 plane."""
        und = self.undistort_pixels(uv)
        hom = np.column_stack((und, np.ones(len(und)))) @ self.image_to_ground_homography().T
        result: FloatArray = hom[:, :2] / hom[:, 2:3]
        return result

    # --- contracts -----------------------------------------------------------------------
    def intrinsics_contract(self) -> CameraIntrinsics:
        has_d = any(self.distortion)
        return CameraIntrinsics(fx=self.fx, fy=self.fy, cx=self.cx, cy=self.cy,
                                image_width=self.width, image_height=self.height,
                                distortion_model="opencv_radtan" if has_d else "none",
                                distortion_coeffs=self.distortion if has_d else ())

    def profile_contract(self, fps: float) -> CameraProfile:
        return CameraProfile(camera_id=self.camera_id, display_name=f"Synthetic {self.camera_id}",
                             source_kind=FrameSourceKind.SIMULATOR, nominal_fps=fps,
                             width=self.width, height=self.height,
                             intrinsics=self.intrinsics_contract(), mount_height_m=self.position[2])

    def calibration_contract(self) -> CalibrationProfile:
        h = self.image_to_ground_homography()
        return CalibrationProfile(
            calibration_id=f"{self.camera_id}-exact", camera_id=self.camera_id,
            created_at=SYNTHETIC_EPOCH, method=CalibrationMethod.SIMULATOR_EXACT,
            image_to_ground_homography=tuple(tuple(float(v) for v in row) for row in h),
            intrinsics=self.intrinsics_contract(), correspondence_count=0,
            notes="Synthetic exact homography from the simulator; created_at is a fixed "
                  "placeholder so exports are reproducible.",
        )


def auto_cameras(bbox: tuple[float, float, float, float], width: int = 1920,
                 height: int = 1080) -> dict[str, PinholeCamera]:
    """An overhead and an elevated angled camera that frame the given world bbox."""
    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hfov = 90.0
    vfov = 2 * math.degrees(math.atan(math.tan(math.radians(hfov) / 2) * height / width))
    half_w, half_h = (x1 - x0) / 2 * 1.1, (y1 - y0) / 2 * 1.1
    h_needed = max(half_w / math.tan(math.radians(hfov / 2)),
                   half_h / math.tan(math.radians(vfov / 2)))
    overhead = PinholeCamera.overhead("overhead", (cx, cy), max(2.5, h_needed), width, height,
                                      hfov)
    dist = max(half_w, half_h)
    angled = PinholeCamera.look_at("angled", (cx, y0 - dist, max(3.0, 0.9 * dist)),
                                   (cx, cy, 0.0), (0.0, 0.0, 1.0), width, height, 60.0)
    return {"overhead": overhead, "angled": angled}


def parallax_ground_error(camera_height_m: float, feature_height_m: float,
                          horizontal_distance_m: float) -> float:
    """Analytic horizontal error of treating an elevated point as a ground point."""
    if not 0 <= feature_height_m < camera_height_m:
        raise ValueError("feature must be below the camera")
    return horizontal_distance_m * feature_height_m / (camera_height_m - feature_height_m)


def parallax_experiment(camera_height_m: float = 3.0, feature_height_m: float = 0.12,
                        horizontal_distance_m: float = 2.0) -> dict[str, float]:
    """Project an elevated point with a nadir camera and back-project it to the ground."""
    cam = PinholeCamera.look_at("parallax", (0.0, 0.0, camera_height_m), (0.0, 0.0, 0.0),
                                (0.0, 1.0, 0.0), 4000, 4000, 120.0)
    true_xy = np.array([horizontal_distance_m, 0.0])
    uv, _, _ = cam.project(np.array([[true_xy[0], true_xy[1], feature_height_m]]))
    ground = cam.pixels_to_ground(uv)[0]
    return {
        "camera_height_m": camera_height_m,
        "feature_height_m": feature_height_m,
        "horizontal_distance_m": horizontal_distance_m,
        "projected_ground_x_m": float(ground[0]),
        "simulated_error_m": float(np.linalg.norm(ground - true_xy)),
        "analytic_error_m": parallax_ground_error(camera_height_m, feature_height_m,
                                                  horizontal_distance_m),
    }


def calibration_fixture(camera: PinholeCamera, ground_points: FloatArray,
                        rng: np.random.Generator, pixel_noise_px: float = 0.5
                        ) -> dict[str, object]:
    """Ground-control correspondences (exact and noisy) for future calibration tests."""
    uv, _, in_img = camera.project(np.column_stack((ground_points, np.zeros(len(ground_points)))))
    keep = in_img
    uv_k = uv[keep]
    noise = rng.normal(0.0, pixel_noise_px, size=uv_k.shape)
    return {
        "camera_id": camera.camera_id,
        "origin": "synthetic",
        "pixel_noise_sigma_px": pixel_noise_px,
        "ground_points_m": ground_points[keep].tolist(),
        "pixels_exact": uv_k.tolist(),
        "pixels_noisy": (uv_k + noise).tolist(),
        "exact_image_to_ground_homography": camera.image_to_ground_homography().tolist(),
    }
