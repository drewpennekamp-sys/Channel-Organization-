"""Timestamp-based kinematics.

All functions take explicit timestamps; nothing assumes a constant frame interval.
Timestamps are integer nanoseconds from a monotonic clock (see docs/coordinate-system.md).
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from rcdrift.core.angles import normalize_angle, signed_angle_difference
from rcdrift.core.geometry import Vec2
from rcdrift.core.units import ns_to_s

#: Below this speed (m/s) the direction of travel - and therefore drift angle - is
#: treated as undefined. Value is provisional; it must be tuned against real noise.
DEFAULT_MIN_SPEED_FOR_DIRECTION_MPS = 0.15


def _dt_seconds(t0_ns: int, t1_ns: int) -> float:
    dt = ns_to_s(t1_ns - t0_ns)
    if dt <= 0.0:
        raise ValueError(f"timestamps must strictly increase (t0={t0_ns}, t1={t1_ns})")
    return dt


def finite_difference_velocity(p0: Vec2, t0_ns: int, p1: Vec2, t1_ns: int) -> Vec2:
    """Backward/forward difference velocity between two timestamped positions (m/s)."""
    dt = _dt_seconds(t0_ns, t1_ns)
    return Vec2((p1.x - p0.x) / dt, (p1.y - p0.y) / dt)


def central_difference_velocity(
    p_prev: Vec2, t_prev_ns: int, p: Vec2, t_ns: int, p_next: Vec2, t_next_ns: int
) -> Vec2:
    """Second-order velocity estimate at the middle sample for NON-uniform spacing.

    Exact for positions that are quadratic in time, regardless of spacing.
    """
    h1 = _dt_seconds(t_prev_ns, t_ns)
    h2 = _dt_seconds(t_ns, t_next_ns)
    w_prev = -h2 / (h1 * (h1 + h2))
    w_mid = (h2 - h1) / (h1 * h2)
    w_next = h1 / (h2 * (h1 + h2))
    return Vec2(
        w_prev * p_prev.x + w_mid * p.x + w_next * p_next.x,
        w_prev * p_prev.y + w_mid * p.y + w_next * p_next.y,
    )


def velocities_from_samples(
    positions: Sequence[Vec2], timestamps_ns: Sequence[int]
) -> list[Vec2]:
    """Velocity at every sample: central differences inside, one-sided at the ends.

    No smoothing is applied; filtering is a separate, explicit step.
    """
    n = len(positions)
    if n != len(timestamps_ns):
        raise ValueError("positions and timestamps must have equal length")
    if n < 2:
        raise ValueError("need at least two samples")
    out: list[Vec2] = []
    for i in range(n):
        if i == 0:
            out.append(finite_difference_velocity(positions[0], timestamps_ns[0],
                                                  positions[1], timestamps_ns[1]))
        elif i == n - 1:
            out.append(finite_difference_velocity(positions[-2], timestamps_ns[-2],
                                                  positions[-1], timestamps_ns[-1]))
        else:
            out.append(central_difference_velocity(
                positions[i - 1], timestamps_ns[i - 1],
                positions[i], timestamps_ns[i],
                positions[i + 1], timestamps_ns[i + 1],
            ))
    return out


def angular_velocity(heading0: float, t0_ns: int, heading1: float, t1_ns: int) -> float:
    """Yaw rate (rad/s) using the shortest wrapped rotation between two headings.

    Assumes the true rotation between samples is less than pi; at very low frame rates
    with fast spins this is ambiguous and the caller must flag it.
    """
    dt = _dt_seconds(t0_ns, t1_ns)
    return signed_angle_difference(heading1, heading0) / dt


def direction_of_travel(
    velocity: Vec2, min_speed_mps: float = DEFAULT_MIN_SPEED_FOR_DIRECTION_MPS
) -> float | None:
    """Course angle of the velocity vector, or None when too slow to be meaningful."""
    if min_speed_mps < 0.0:
        raise ValueError("min_speed_mps must be non-negative")
    speed = velocity.magnitude()
    if speed < min_speed_mps or speed == 0.0:
        return None
    return normalize_angle(math.atan2(velocity.y, velocity.x))


def drift_angle(
    heading: float,
    velocity: Vec2,
    min_speed_mps: float = DEFAULT_MIN_SPEED_FOR_DIRECTION_MPS,
) -> float | None:
    """Signed drift angle = heading - direction of travel, wrapped to [-pi, pi).

    Positive: the body points counter-clockwise of where the car is travelling (as
    in a left-hand / counter-clockwise corner). Returns None below ``min_speed_mps``
    instead of a meaningless angle.
    """
    course = direction_of_travel(velocity, min_speed_mps)
    if course is None:
        return None
    return signed_angle_difference(heading, course)
