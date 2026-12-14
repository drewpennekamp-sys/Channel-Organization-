"""Same inputs must give bit-identical outputs (reproducibility requirement)."""

import math

from rcdrift.core.geometry import Vec2, project_point_to_polyline
from rcdrift.core.kinematics import drift_angle, velocities_from_samples


def _pipeline() -> list[float]:
    ts = [i * 16_666_667 + (5_000_000 if i == 7 else 0) for i in range(20)]
    ps = [Vec2(math.cos(t / 1e9), math.sin(2 * t / 1e9)) for t in ts]
    vs = velocities_from_samples(ps, ts)
    path = [Vec2(0, 0), Vec2(1, 0), Vec2(1, 1), Vec2(0, 1)]
    out: list[float] = []
    for p, v in zip(ps, vs, strict=True):
        a = drift_angle(0.3, v)
        out.append(a if a is not None else float("nan"))
        out.append(project_point_to_polyline(p, path).arc_length)
    return out


def test_bitwise_repeatable() -> None:
    a, b = _pipeline(), _pipeline()
    assert [x.hex() for x in a] == [x.hex() for x in b]
