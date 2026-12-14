"""Prescribed-trajectory kinematic vehicle.

PRESCRIBED inputs (chosen by the scenario):
  s(t)   progress along the centreline (with exact ds/dt, d2s/dt2)
  n(s)   lateral offset of the footprint centre from the centreline (+ = left)
  beta(s) sideslip: heading minus the forward tangent of the driven line

DERIVED exactly from those (no numerical differentiation):
  position P = c(s) + n(s) N(s)
  P'  = (1 - kappa n) T + n' N
  P'' = (-kappa' n - 2 kappa n') T + ((1 - kappa n) kappa + n'') N
  velocity  = P'(s) * ds/dt,  acceleration = P''(s) (ds/dt)^2 + P'(s) d2s/dt2
  heading = angle(P'(s)) + beta(s);  yaw rate = (d angle(P')/ds + beta'(s)) * ds/dt
  course = angle(velocity) (undefined at zero speed); drift angle = heading - course

This is NOT a dynamics model: no tyre forces, mass or friction are simulated, and a
"spin" is a prescribed heading rotation. Use it to test measurement/scoring logic only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from rcdrift.core.angles import normalize_angle
from rcdrift.core.footprint import VehicleGeometry
from rcdrift.core.geometry import Vec2
from rcdrift.simulator.profiles import ProgressProfile, SmoothProfile
from rcdrift.simulator.tracks import TrackGeometry


@dataclass(frozen=True, slots=True)
class Appearance:
    """Synthetic appearance used only to generate observation signatures."""

    color_rgb: tuple[float, float, float]  # each in [0, 1]
    livery_id: str


@dataclass(frozen=True)
class VehicleSpec:
    vehicle_id: str
    label: str
    role: str  # "solo" | "lead" | "chase"
    geometry: VehicleGeometry
    appearance: Appearance
    progress: ProgressProfile
    line: SmoothProfile
    slip: SmoothProfile
    notes: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class KinematicSample:
    t_s: float
    s: float  # unwrapped progress parameter
    rate: float  # ds/dt
    rate_dot: float
    line_offset: float
    slip: float
    position: Vec2
    velocity: Vec2
    acceleration: Vec2
    line_heading: float  # angle of P'(s) (forward along the driven line)
    heading: float
    yaw_rate: float
    one_minus_kn: float  # metric factor; must stay > 0 for a valid offset line
    slip_rate: float = 0.0  # d(beta)/dt = beta'(s) * ds/dt

    @property
    def speed(self) -> float:
        return self.velocity.magnitude()


def evaluate(spec: VehicleSpec, track: TrackGeometry, t_s: float) -> KinematicSample:
    s, u, ud = spec.progress.eval(t_s)
    f = track.frame(s)
    T, N, k, dk = f.tangent, f.normal, f.kappa, f.dkappa  # noqa: N806
    n, n1, n2 = spec.line.eval(s)
    b, b1, _ = spec.slip.eval(s)
    a = 1.0 - k * n
    dp = T * a + N * n1  # dP/ds
    ddp = T * (-dk * n - 2.0 * k * n1) + N * (a * k + n2)  # d2P/ds2
    pos = Vec2(f.x, f.y) + N * n
    vel = dp * u
    acc = ddp * (u * u) + dp * ud
    line_heading = math.atan2(dp.y, dp.x)
    dtheta_ds = dp.cross(ddp) / dp.dot(dp)
    heading = normalize_angle(line_heading + b)
    yaw = (dtheta_ds + b1) * u
    return KinematicSample(t_s, s, u, ud, n, b, pos, vel, acc, normalize_angle(line_heading),
                           heading, yaw, a, b1 * u)
