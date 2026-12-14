"""``rcdrift simulate`` command."""

from __future__ import annotations

import argparse
import math
import sys
from collections.abc import Callable
from pathlib import Path

from rcdrift.simulator.camera import parallax_experiment
from rcdrift.simulator.scenarios import SCENARIOS, ScenarioError
from rcdrift.simulator.tracks import TRACK_LIBRARY, TrackValidationError


def add_parser(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    p = sub.add_parser(
        "simulate", help="run the synthetic drift simulator (synthetic data only)",
        description="Generate synthetic RC drift runs with exact ground truth and "
                    "separately corrupted observations. Output is SYNTHETIC.")
    p.add_argument("--scenario", default=None, help="scenario id (see --list-scenarios); "
                   "default solo_reference")
    p.add_argument("--track", default=None, help="track id (see --list-tracks); default: "
                   "the scenario's default track")
    p.add_argument("--seed", type=int, default=0, help="non-negative random seed (default 0)")
    p.add_argument("--fps", type=float, default=60.0, help="output frame rate (default 60)")
    p.add_argument("--duration", type=float, default=None,
                   help="seconds (default: the scenario's natural length)")
    p.add_argument("--export", type=Path, default=None, metavar="DIR",
                   help="write the run to DIR/<simulation_id>/")
    p.add_argument("--render", action="store_true",
                   help="write PNG/GIF visualisations (needs matplotlib; uses --export DIR "
                        "or ./sim_output)")
    p.add_argument("--no-gif", action="store_true", help="with --render: skip the GIF")
    p.add_argument("--list-scenarios", action="store_true", help="list scenarios and exit")
    p.add_argument("--list-tracks", action="store_true", help="list tracks and exit")
    p.add_argument("--parallax", action="store_true",
                   help="run the camera-height parallax experiment and exit")


def run(args: argparse.Namespace, out: Callable[[str], None] = print) -> int:
    if args.list_scenarios:
        for s in SCENARIOS.values():
            out(f"{s.scenario_id:30s} {s.kind:6s} {s.description}")
            out(f"{'':30s} {'':6s} expected: {s.expected} (default track: {s.default_track})")
        return 0
    if args.list_tracks:
        from rcdrift.simulator.tracks import get_track

        for tid, spec in TRACK_LIBRARY.items():
            t = get_track(tid)
            out(f"{tid:16s} {'closed' if spec.closed else 'open  '} "
                f"{t.geometry.length:6.2f} m  {spec.description}")
        out(f"{'procedural':16s} closed   (seeded)  random valid closed course; use --seed")
        return 0
    if args.parallax:
        r = parallax_experiment()
        out("Parallax experiment (synthetic nadir camera):")
        for key, val in r.items():
            out(f"  {key:24s} {val:.6f}")
        return 0
    from rcdrift.simulator.run import SimulationConfig, SimulationError, simulate

    scenario = args.scenario or "solo_reference"
    if scenario not in SCENARIOS:
        out(f"error: unknown scenario {scenario!r}. Use --list-scenarios.")
        return 2
    if args.track is not None and args.track not in (*TRACK_LIBRARY, "procedural"):
        out(f"error: unknown track {args.track!r}. Use --list-tracks.")
        return 2
    if args.seed < 0:
        out("error: --seed must be >= 0")
        return 2
    if not math.isfinite(args.fps) or args.fps <= 0:
        out("error: --fps must be a positive number")
        return 2
    try:
        res = simulate(SimulationConfig(scenario, args.track, args.seed, args.fps,
                                        args.duration))
    except (SimulationError, ScenarioError, TrackValidationError) as e:
        out(f"error: {e}")
        return 2
    out(f"SYNTHETIC simulation {res.simulation_id}")
    out(f"  track {res.track.track_id} ({res.track.geometry.length:.2f} m), "
        f"{len(res.frames)} frames at {args.fps:g} fps, "
        f"{res.frames[-1].sim_time_ns / 1e9:.2f} s")
    for v in res.plan.vehicles:
        states = [vv for f in res.frames for vv in f.vehicles if vv.vehicle_id == v.vehicle_id]
        drifts = [abs(s.state.drift_angle_rad) for s in states
                  if s.state.drift_angle_rad is not None and s.state.course_progress_m
                  is not None and not s.moving_backward]
        off = sum(1 for s in states if not s.inside_track)
        zones = sorted({z for s in states for z in s.zones_occupied})
        peak = f"{math.degrees(max(drifts)):.1f}°" if drifts else "n/a"
        out(f"  {v.vehicle_id} ({v.role}): max speed "
            f"{max(s.state.speed_mps or 0.0 for s in states):.2f} m/s, peak |drift| {peak}, "
            f"off-track frames {off}, zones entered {zones or 'none'}")
    if res.frames[0].pairs:
        d = min(f.pairs[0].footprint_distance_m for f in res.frames)
        out(f"  minimum footprint separation {d * 100:.1f} cm")
    out(f"  {len(res.events)} ground-truth events; {len(res.observations)} observation "
        f"frames ({', '.join(res.corruption_config.techniques())})")
    out_dir = args.export
    if out_dir is not None or args.render:
        from rcdrift.simulator.export import write_run

        root = write_run(res, out_dir or Path("sim_output"))
        out(f"  exported to {root}")
        if args.render:
            from rcdrift.simulator.render import RenderUnavailableError, render_all

            try:
                paths = render_all(res, root / "render", gif=not args.no_gif)
            except RenderUnavailableError as e:
                out(f"error: {e}")
                return 3
            for p in paths:
                out(f"  rendered {p}")
    return 0


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - convenience
    parser = argparse.ArgumentParser(prog="rcdrift-simulate")
    sub = parser.add_subparsers(dest="command", required=True)
    add_parser(sub)
    return run(parser.parse_args(["simulate", *(argv or sys.argv[1:])]))
