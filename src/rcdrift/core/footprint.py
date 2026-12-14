"""Vehicle plan-view geometry: configurable dimensions and named world-space points.

Body frame (see docs/coordinate-system.md): origin at the footprint centre, +x forward,
+y left. A configurable *reference point* is the point whose world position a pose
refers to (e.g. a tracker may report the rear-axle centre).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

from rcdrift.core.geometry import Vec2, oriented_rectangle_corners

_LENGTH_TOL = 1e-9


class ReferencePoint(Enum):
    FOOTPRINT_CENTER = "footprint_center"
    REAR_AXLE_CENTER = "rear_axle_center"
    FRONT_AXLE_CENTER = "front_axle_center"
    WHEELBASE_CENTER = "wheelbase_center"


@dataclass(frozen=True, slots=True)
class VehicleGeometry:
    """Rectangular plan-view vehicle. All lengths in metres.

    ``length = front_overhang + wheelbase + rear_overhang`` must hold exactly (1e-9 m).
    ``axle_track`` is the lateral distance between left and right tyre centres.
    """

    length_m: float
    width_m: float
    wheelbase_m: float
    front_overhang_m: float
    rear_overhang_m: float
    axle_track_m: float
    reference_point: ReferencePoint = ReferencePoint.FOOTPRINT_CENTER

    def __post_init__(self) -> None:
        vals = (self.length_m, self.width_m, self.wheelbase_m, self.front_overhang_m,
                self.rear_overhang_m, self.axle_track_m)
        if not all(math.isfinite(v) for v in vals):
            raise ValueError("vehicle dimensions must be finite")
        if self.length_m <= 0 or self.width_m <= 0 or self.wheelbase_m <= 0:
            raise ValueError("length, width and wheelbase must be positive")
        if self.front_overhang_m < 0 or self.rear_overhang_m < 0:
            raise ValueError("overhangs must be non-negative")
        if not 0 < self.axle_track_m <= self.width_m:
            raise ValueError("axle track must be positive and no wider than the body")
        total = self.front_overhang_m + self.wheelbase_m + self.rear_overhang_m
        if abs(total - self.length_m) > _LENGTH_TOL:
            raise ValueError(
                f"front overhang + wheelbase + rear overhang = {total} != length {self.length_m}"
            )

    @staticmethod
    def rc_drift_1_10(reference_point: ReferencePoint = ReferencePoint.FOOTPRINT_CENTER
                      ) -> VehicleGeometry:
        """Typical 1/10-scale RWD drift car (illustrative defaults, not a standard)."""
        return VehicleGeometry(
            length_m=0.44, width_m=0.19, wheelbase_m=0.257, front_overhang_m=0.095,
            rear_overhang_m=0.088, axle_track_m=0.17, reference_point=reference_point,
        )

    def scaled(self, length_scale: float, width_scale: float) -> VehicleGeometry:
        """Proportionally scaled copy (used to simulate dimension-estimate errors)."""
        return VehicleGeometry(
            length_m=self.length_m * length_scale,
            width_m=self.width_m * width_scale,
            wheelbase_m=self.wheelbase_m * length_scale,
            front_overhang_m=self.front_overhang_m * length_scale,
            rear_overhang_m=self.length_m * length_scale
            - self.wheelbase_m * length_scale - self.front_overhang_m * length_scale,
            axle_track_m=self.axle_track_m * width_scale,
            reference_point=self.reference_point,
        )

    # --- body-frame points -------------------------------------------------------
    @property
    def front_axle_x(self) -> float:
        return self.length_m / 2.0 - self.front_overhang_m

    @property
    def rear_axle_x(self) -> float:
        return -self.length_m / 2.0 + self.rear_overhang_m

    def reference_offset(self) -> Vec2:
        """Body-frame position of the reference point relative to the footprint centre."""
        rp = self.reference_point
        if rp is ReferencePoint.FOOTPRINT_CENTER:
            return Vec2(0.0, 0.0)
        if rp is ReferencePoint.REAR_AXLE_CENTER:
            return Vec2(self.rear_axle_x, 0.0)
        if rp is ReferencePoint.FRONT_AXLE_CENTER:
            return Vec2(self.front_axle_x, 0.0)
        return Vec2((self.front_axle_x + self.rear_axle_x) / 2.0, 0.0)

    def body_points(self) -> dict[str, Vec2]:
        half_l, half_t = self.length_m / 2.0, self.axle_track_m / 2.0
        fa, ra = self.front_axle_x, self.rear_axle_x
        return {
            "center": Vec2(0.0, 0.0),
            "front_bumper": Vec2(half_l, 0.0),
            "rear_bumper": Vec2(-half_l, 0.0),
            "front_axle": Vec2(fa, 0.0),
            "rear_axle": Vec2(ra, 0.0),
            "tire_front_left": Vec2(fa, half_t),
            "tire_front_right": Vec2(fa, -half_t),
            "tire_rear_left": Vec2(ra, half_t),
            "tire_rear_right": Vec2(ra, -half_t),
        }


@dataclass(frozen=True, slots=True)
class FootprintPose:
    """World-space footprint of one vehicle at one instant."""

    center: Vec2
    heading: float
    corners: tuple[Vec2, Vec2, Vec2, Vec2]  # FL, FR, RR, RL
    points: dict[str, Vec2]


def footprint_from_reference(
    geometry: VehicleGeometry, reference_position: Vec2, heading: float
) -> FootprintPose:
    """Place the vehicle so its reference point is at ``reference_position``."""
    center = reference_position - geometry.reference_offset().rotated(heading)
    corners = oriented_rectangle_corners(center, heading, geometry.length_m, geometry.width_m)
    points = {k: center + v.rotated(heading) for k, v in geometry.body_points().items()}
    return FootprintPose(center=center, heading=heading, corners=corners, points=points)
