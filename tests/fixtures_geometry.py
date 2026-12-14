"""Hand-built course fixtures (no simulator dependency)."""

import math

import numpy as np

from rcdrift.core.course import Course

HAIRPIN_STRAIGHT = 4.0
HAIRPIN_R = 0.9


def hairpin_course(half_width: float = 0.6, step: float = 0.05) -> Course:
    """Straight along +X (y=0, x 0..4), CCW semicircle radius 0.9 centred (4, 0.9),
    straight back along -X at y=1.8. Arc length of the semicircle = 0.9*pi."""
    pts = [(x, 0.0) for x in np.arange(0.0, HAIRPIN_STRAIGHT, step)]
    n_arc = math.ceil(math.pi * HAIRPIN_R / step)
    for j in range(n_arc):
        a = -math.pi / 2 + math.pi * j / n_arc
        pts.append((HAIRPIN_STRAIGHT + HAIRPIN_R * math.cos(a),
                    HAIRPIN_R + HAIRPIN_R * math.sin(a)))
    pts += [(x, 2 * HAIRPIN_R) for x in np.arange(HAIRPIN_STRAIGHT, -1e-9, -step)]
    return Course(np.array(pts), False, half_width, half_width)


def circle_course(radius: float = 2.0, n: int = 400, half_width: float = 0.5) -> Course:
    """CCW circle starting at (R, 0)."""
    a = 2 * math.pi * np.arange(n) / n
    return Course(np.column_stack((radius * np.cos(a), radius * np.sin(a))), True,
                  half_width, half_width)


def straight_course(length: float = 10.0, step: float = 0.1, half_width: float = 0.6
                    ) -> Course:
    xs = np.arange(0.0, length + 1e-9, step)
    return Course(np.column_stack((xs, np.zeros_like(xs))), False, half_width, half_width)


def polyline_from_primitives(prims: list[tuple[float, ...]], step: float = 0.05
                             ) -> np.ndarray:
    """('S', length) or ('A', radius, sweep_deg) primitives from (0,0) heading +X."""
    x, y, th = 0.0, 0.0, 0.0
    pts = [(x, y)]
    for p in prims:
        if p[0] == "S":
            n = max(1, math.ceil(p[1] / step))
            for _ in range(n):
                x += p[1] / n * math.cos(th)
                y += p[1] / n * math.sin(th)
                pts.append((x, y))
        else:
            r, sweep = p[1], math.radians(p[2])
            n = max(1, math.ceil(r * abs(sweep) / step))
            k = math.copysign(1 / r, sweep)
            for _ in range(n):
                th2 = th + sweep / n
                x += (math.sin(th2) - math.sin(th)) / k
                y -= (math.cos(th2) - math.cos(th)) / k
                th = th2
                pts.append((x, y))
    return np.array(pts)
