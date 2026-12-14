"""Command-line entry point.

``rcdrift smoke`` runs real calculations from the core package and prints the results
next to independently derived expected values. It exits non-zero on any mismatch.
"""

from __future__ import annotations

import argparse
import math
import platform
import sys
from collections.abc import Callable, Sequence

import numpy as np
import pydantic

import rcdrift
from rcdrift.contracts import DataOrigin, MeasurementSource, WorldVehicleState
from rcdrift.core.angles import normalize_angle, signed_angle_difference
from rcdrift.core.geometry import (
    Vec2,
    euclidean_distance,
    oriented_rectangle_corners,
    project_point_to_polyline,
)
from rcdrift.core.kinematics import drift_angle, velocities_from_samples
from rcdrift.core.polygon import convex_polygon_separation
from rcdrift.core.units import mps_to_kmh, rad_to_deg

Check = tuple[str, Callable[[], float], float]


def _checks() -> list[Check]:
    def velocity_x() -> float:
        # x = 2 t^2 sampled at uneven times 0.0, 0.03, 0.07 s -> v(0.03) = 4 * 0.03
        ts = [0, 30_000_000, 70_000_000]
        ps = [Vec2(2 * (t / 1e9) ** 2, 0.0) for t in ts]
        return velocities_from_samples(ps, ts)[1].x

    def drift_deg() -> float:
        # car travels +X while its nose points 30 deg CCW
        a = drift_angle(math.radians(30.0), Vec2(2.0, 0.0))
        assert a is not None
        return rad_to_deg(a)

    def state_roundtrip_speed() -> float:
        s = WorldVehicleState(
            vehicle_track_id="car-1", capture_ts_ns=0, position_m=(1.0, 2.0),
            velocity_mps=(3.0, 4.0), speed_mps=5.0, position_sigma_m=0.02,
            tracking_confidence=0.9, source=MeasurementSource.SIMULATOR_GROUND_TRUTH,
            origin=DataOrigin.SYNTHETIC,
        )
        again = WorldVehicleState.model_validate_json(s.model_dump_json())
        assert again.speed_mps is not None
        return again.speed_mps

    def footprint_gap() -> float:
        a = oriented_rectangle_corners(Vec2(0.0, 0.0), 0.0, 0.44, 0.19)
        b = oriented_rectangle_corners(Vec2(0.72, 0.0), math.pi / 2, 0.44, 0.19)
        return convex_polygon_separation(a, b).distance

    def parallax() -> float:
        from rcdrift.simulator.camera import parallax_experiment

        return float(parallax_experiment(3.0, 0.12, 2.0)["simulated_error_m"])

    return [
        ("distance (0,0)->(3,4) m", lambda: euclidean_distance(Vec2(0, 0), Vec2(3, 4)), 5.0),
        ("normalize 3*pi -> rad", lambda: normalize_angle(3 * math.pi), -math.pi),
        ("signed diff 170deg - (-170deg)",
         lambda: rad_to_deg(signed_angle_difference(math.radians(170), math.radians(-170))),
         -20.0),
        ("non-uniform velocity x m/s", velocity_x, 0.12),
        ("drift angle deg", drift_deg, 30.0),
        ("10 m/s in km/h", lambda: mps_to_kmh(10.0), 36.0),
        ("progress along L-path m",
         lambda: project_point_to_polyline(
             Vec2(2.0, 1.5), [Vec2(0, 0), Vec2(2, 0), Vec2(2, 3)]).arc_length,
         3.5),
        ("contract JSON round-trip speed m/s", state_roundtrip_speed, 5.0),
        # 0.44 x 0.19 m cars; the second is rotated 90 deg so its x-extent is
        # [0.72 - 0.095, 0.72 + 0.095]; the first spans [-0.22, 0.22] -> gap 0.405 m
        ("footprint gap, rotated cars m", footprint_gap, 0.405),
        # parallax: d*h/(H-h) = 2 * 0.12 / 2.88
        ("roof parallax H=3,h=0.12,d=2 m", parallax, 2 * 0.12 / 2.88),
    ]


def run_smoke(out: Callable[[str], None] = print) -> int:
    out(f"rcdrift {rcdrift.__version__} | Python {platform.python_version()} | "
        f"numpy {np.__version__} | pydantic {pydantic.VERSION} | {platform.system()}")
    out("All values below are computed now; expected values are derived by hand.")
    failures = 0
    for name, fn, expected in _checks():
        try:
            got = fn()
            ok = math.isclose(got, expected, rel_tol=1e-9, abs_tol=1e-9)
        except Exception as exc:  # report, never hide
            got, ok = float("nan"), False
            name = f"{name} [raised {type(exc).__name__}: {exc}]"
        failures += not ok
        out(f"  {'PASS' if ok else 'FAIL'}  {name:<40} got={got:.9g} expected={expected:.9g}")
    out(f"smoke: {'OK' if failures == 0 else f'{failures} FAILED'}")
    return 0 if failures == 0 else 1


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rcdrift", description="RC drift judging engine")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("smoke", help="run a self-check of the core math and contracts")
    sub.add_parser("version", help="print the package version")
    from rcdrift.simulator.cli import add_parser as add_simulate

    add_simulate(sub)
    args = parser.parse_args(argv)
    if args.command == "version":
        print(rcdrift.__version__)
        return 0
    if args.command == "simulate":
        from rcdrift.simulator.cli import run as run_simulate

        return run_simulate(args)
    return run_smoke()


if __name__ == "__main__":
    sys.exit(main())
