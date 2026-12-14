import math

import numpy as np
import pytest

from rcdrift.contracts import CalibrationProfile
from rcdrift.simulator.camera import (
    PinholeCamera,
    auto_cameras,
    parallax_experiment,
    parallax_ground_error,
)


def test_nadir_projection_known_pixels() -> None:
    cam = PinholeCamera.overhead("c", (0.0, 0.0), 2.0, 1001, 801, 90.0)
    fx = 500.5 / math.tan(math.radians(45))
    assert cam.fx == pytest.approx(fx)
    uv, front, inimg = cam.project(np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float))
    assert uv[0] == pytest.approx((500.0, 400.0))  # principal point at (W-1)/2, (H-1)/2
    assert uv[1] == pytest.approx((500.0 + fx * 0.5, 400.0))  # +X world -> +u
    assert uv[2] == pytest.approx((500.0, 400.0 - fx * 0.5))  # +Y world -> up the image
    assert front.all() and inimg.all()


def test_points_behind_camera_flagged() -> None:
    cam = PinholeCamera.overhead("c", (0.0, 0.0), 2.0)
    uv, front, inimg = cam.project(np.array([[0.0, 0.0, 3.0]]))
    assert not front[0] and not inimg[0] and np.isnan(uv[0, 0])


def test_angled_camera_homography_round_trip() -> None:
    cams = auto_cameras((0.0, 0.0, 10.0, 6.0))
    for cam in cams.values():
        pts = np.array([[1.0, 1.0], [5.0, 3.0], [9.0, 5.5], [2.5, 4.0]])
        uv, _, _ = cam.project(np.column_stack((pts, np.zeros(4))))
        back = cam.pixels_to_ground(uv)
        assert np.max(np.abs(back - pts)) < 1e-9
        h = cam.ground_to_image_homography()
        hom = np.column_stack((pts, np.ones(4))) @ h.T
        assert np.allclose(hom[:, :2] / hom[:, 2:], uv, atol=1e-6)
        CalibrationProfile.model_validate_json(cam.calibration_contract().model_dump_json())


def test_elevated_points_project_differently() -> None:
    cam = auto_cameras((0.0, 0.0, 10.0, 6.0))["angled"]
    g, _, _ = cam.project(np.array([[5.0, 3.0, 0.0]]))
    r, _, _ = cam.project(np.array([[5.0, 3.0, 0.12]]))
    assert np.linalg.norm(g - r) > 1.0  # pixels


@pytest.mark.parametrize(("H", "h", "d"), [(3.0, 0.12, 2.0), (2.5, 0.1, 1.0), (4.0, 0.15, 3.0)])
def test_parallax_matches_analytic(H: float, h: float, d: float) -> None:  # noqa: N803
    r = parallax_experiment(H, h, d)
    assert r["simulated_error_m"] == pytest.approx(d * h / (H - h), abs=1e-9)
    assert r["analytic_error_m"] == pytest.approx(parallax_ground_error(H, h, d))


def test_documented_parallax_example() -> None:
    r = parallax_experiment(3.0, 0.12, 2.0)
    assert r["simulated_error_m"] == pytest.approx(0.0833333, abs=1e-6)


def test_distortion_round_trip() -> None:
    cam = PinholeCamera.look_at("d", (0, -4, 3), (0, 0, 0), (0, 0, 1), 1280, 720, 70,
                                (-0.12, 0.03, 0.001, -0.0005, 0.0))
    pts = np.array([[0.5, 0.5, 0.0], [-1.5, 1.0, 0.0], [1.8, -0.5, 0.0]])
    uv, _, _ = cam.project(pts)
    assert np.max(np.abs(cam.pixels_to_ground(uv) - pts[:, :2])) < 1e-6
    ideal = PinholeCamera.look_at("i", (0, -4, 3), (0, 0, 0), (0, 0, 1), 1280, 720, 70)
    uv0, _, _ = ideal.project(pts)
    assert np.max(np.abs(uv - uv0)) > 0.5
    assert cam.intrinsics_contract().distortion_model == "opencv_radtan"


def test_invalid_camera_inputs() -> None:
    with pytest.raises(ValueError):
        PinholeCamera.look_at("x", (0, 0, 3), (0, 0, 0), (0, 0, 1), 640, 480, 60)  # up || view
    with pytest.raises(ValueError):
        parallax_ground_error(1.0, 2.0, 1.0)
