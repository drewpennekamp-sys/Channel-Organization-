"""Unit conversions.

The engine works in SI units internally (metres, seconds, radians). Convert only at
presentation or input boundaries, never inside measurement or scoring code.
"""

from __future__ import annotations

import math

NS_PER_S = 1_000_000_000
CM_PER_M = 100.0
MM_PER_M = 1000.0
KMH_PER_MPS = 3.6


def m_to_cm(metres: float) -> float:
    return metres * CM_PER_M


def cm_to_m(centimetres: float) -> float:
    return centimetres / CM_PER_M


def m_to_mm(metres: float) -> float:
    return metres * MM_PER_M


def mm_to_m(millimetres: float) -> float:
    return millimetres / MM_PER_M


def rad_to_deg(radians: float) -> float:
    return math.degrees(radians)


def deg_to_rad(degrees: float) -> float:
    return math.radians(degrees)


def mps_to_kmh(metres_per_second: float) -> float:
    return metres_per_second * KMH_PER_MPS


def kmh_to_mps(kilometres_per_hour: float) -> float:
    return kilometres_per_hour / KMH_PER_MPS


def ns_to_s(nanoseconds: int) -> float:
    """Convert an integer nanosecond duration to float seconds."""
    return nanoseconds / NS_PER_S


def s_to_ns(seconds: float) -> int:
    """Convert seconds to integer nanoseconds, rounding to the nearest nanosecond."""
    return round(seconds * NS_PER_S)
