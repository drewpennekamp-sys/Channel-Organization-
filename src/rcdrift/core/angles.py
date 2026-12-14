"""Angle utilities.

Convention (see docs/coordinate-system.md): angles are radians, measured
counter-clockwise from the world +X axis, normalised to the half-open interval
[-pi, pi).
"""

from __future__ import annotations

import math
from collections.abc import Iterable

TWO_PI = 2.0 * math.pi


def normalize_angle(angle: float) -> float:
    """Wrap ``angle`` (radians) into [-pi, pi).

    Raises ValueError for non-finite input rather than propagating NaN silently.
    """
    if not math.isfinite(angle):
        raise ValueError(f"angle must be finite, got {angle!r}")
    wrapped = math.fmod(angle + math.pi, TWO_PI)
    if wrapped < 0.0:
        wrapped += TWO_PI
    result = wrapped - math.pi
    # Floating-point rounding can land exactly on +pi; fold it back to -pi.
    if result >= math.pi:
        result -= TWO_PI
    return result


def signed_angle_difference(target: float, source: float) -> float:
    """Smallest signed rotation that takes ``source`` to ``target``, in [-pi, pi).

    Positive means ``target`` is counter-clockwise of ``source``.
    """
    return normalize_angle(target - source)


def absolute_angle_difference(a: float, b: float) -> float:
    """Unsigned smallest angle between two directions, in [0, pi]."""
    return abs(signed_angle_difference(a, b))


def circular_mean(angles: Iterable[float], weights: Iterable[float] | None = None) -> float:
    """Weighted circular mean of angles in radians, returned in [-pi, pi).

    Raises ValueError if the input is empty or the resultant vector has ~zero length
    (directions cancel out, so the mean is undefined).
    """
    angle_list = list(angles)
    weight_list = [1.0] * len(angle_list) if weights is None else list(weights)
    if not angle_list:
        raise ValueError("circular_mean requires at least one angle")
    if len(weight_list) != len(angle_list):
        raise ValueError("weights must match angles in length")
    if any(w < 0.0 for w in weight_list):
        raise ValueError("weights must be non-negative")
    s = sum(w * math.sin(a) for a, w in zip(angle_list, weight_list, strict=True))
    c = sum(w * math.cos(a) for a, w in zip(angle_list, weight_list, strict=True))
    total = sum(weight_list)
    if total <= 0.0 or math.hypot(s, c) <= 1e-12 * total:
        raise ValueError("circular mean is undefined: directions cancel out")
    return normalize_angle(math.atan2(s, c))


def heading_from_vector(dx: float, dy: float) -> float:
    """Direction of the vector (dx, dy) in [-pi, pi). Raises for the zero vector."""
    if dx == 0.0 and dy == 0.0:
        raise ValueError("direction of a zero-length vector is undefined")
    return normalize_angle(math.atan2(dy, dx))
