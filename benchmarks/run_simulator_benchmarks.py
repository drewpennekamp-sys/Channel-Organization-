"""Simulator performance benchmarks. Prints JSON; every number is measured when run.

Usage:  python benchmarks/run_simulator_benchmarks.py [--repeat N] [--out FILE]

Results depend on the machine; record them together with the printed environment.
They measure the synthetic simulator only and say nothing about real-world accuracy.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import tempfile
import time
import tracemalloc
from collections.abc import Callable
from pathlib import Path

import numpy as np

import rcdrift
from rcdrift.core.footprint import VehicleGeometry, footprint_from_reference
from rcdrift.core.geometry import Vec2
from rcdrift.core.polygon import convex_polygon_separation
from rcdrift.engine.measurement.progress import ProgressTracker
from rcdrift.simulator import SIMULATOR_VERSION
from rcdrift.simulator.export import render_files, write_run
from rcdrift.simulator.run import SimulationConfig, simulate
from rcdrift.simulator.tracks import get_track


def _time(fn: Callable[[], object], repeat: int) -> list[float]:
    out = []
    for _ in range(repeat):
        t0 = time.perf_counter()
        fn()
        out.append(time.perf_counter() - t0)
    return out


def _env() -> dict[str, object]:
    mem_gib = None
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    mem_gib = round(int(line.split()[1]) / 1024 / 1024, 1)
    except OSError:
        pass
    return {"python": platform.python_version(), "platform": platform.platform(),
            "machine": platform.machine(), "processor": platform.processor() or None,
            "cpu_count": os.cpu_count(), "memory_gib": mem_gib, "gpu": "none used",
            "numpy": np.__version__, "rcdrift": rcdrift.__version__,
            "simulator": SIMULATOR_VERSION}


def bench_simulation(repeat: int) -> list[dict[str, object]]:
    rows = []
    for sid in ("solo_reference", "tandem_matched"):
        for fps in (30, 60):
            cfg = SimulationConfig(sid, fps=fps, seed=0)
            res = simulate(cfg)
            n = len(res.frames)
            ts = _time(lambda cfg=cfg: simulate(cfg), repeat)
            truth_only = SimulationConfig(sid, fps=fps, seed=0, include_observations=False)
            ts_truth = _time(lambda c=truth_only: simulate(c), repeat)
            med, med_t = statistics.median(ts), statistics.median(ts_truth)
            rows.append({"scenario": sid, "fps": fps, "frames": n,
                         "sim_seconds": round(n / fps, 3),
                         "runtime_s_median": round(med, 4),
                         "frames_per_s": round(n / med, 1),
                         "truth_only_runtime_s_median": round(med_t, 4),
                         "realtime_factor": round((n / fps) / med, 2)})
    return rows


def bench_geometry(repeat: int) -> dict[str, object]:
    g = VehicleGeometry.rc_drift_1_10()
    rng = np.random.default_rng(1)
    pairs = []
    for _ in range(2000):
        a = footprint_from_reference(g, Vec2(0, 0), float(rng.uniform(-3, 3)))
        b = footprint_from_reference(g, Vec2(*rng.uniform(-1, 1, 2)), float(rng.uniform(-3, 3)))
        pairs.append((a.corners, b.corners))

    def run_pairs() -> None:
        for a, b in pairs:
            convex_polygon_separation(a, b)

    fp = statistics.median(_time(run_pairs, repeat)) / len(pairs)

    track = get_track("hairpin")
    course = track.course
    pts = [Vec2(*rng.uniform(-1, 6, 2)) for _ in range(2000)]

    def glob() -> None:
        for p in pts:
            course.project(p)

    g_us = statistics.median(_time(glob, repeat)) / len(pts)
    path = [track.geometry.frame(s) for s in np.linspace(0, track.geometry.length, 2000)]

    def windowed() -> None:
        tr = ProgressTracker(course)
        for i, f in enumerate(path):
            tr.update(Vec2(f.x, f.y), i * 16_666_667)

    w_us = statistics.median(_time(windowed, repeat)) / len(path)
    return {"footprint_distance_us_per_pair": round(fp * 1e6, 2),
            "course_samples": len(course.vertices),
            "global_projection_us_per_query": round(g_us * 1e6, 2),
            "progress_tracker_us_per_update": round(w_us * 1e6, 2)}


def bench_export(repeat: int) -> dict[str, object]:
    res = simulate(SimulationConfig("tandem_contact", fps=60, seed=0))
    render_t = statistics.median(_time(lambda: render_files(res), repeat))
    with tempfile.TemporaryDirectory() as d:
        write_t = statistics.median(_time(lambda: write_run(res, Path(d)), repeat))
        root = Path(d) / res.simulation_id
        sizes = {str(p.relative_to(root)).replace(os.sep, "/"): p.stat().st_size
                 for p in sorted(root.rglob("*")) if p.is_file()}
    return {"scenario": "tandem_contact", "fps": 60, "frames": len(res.frames),
            "serialise_s_median": round(render_t, 4), "write_s_median": round(write_t, 4),
            "total_bytes": sum(sizes.values()), "file_bytes": sizes}


def bench_memory() -> dict[str, object]:
    tracemalloc.start()
    res = simulate(SimulationConfig("tandem_matched", fps=60, seed=0))
    _cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return {"scenario": "tandem_matched", "fps": 60, "frames": len(res.frames),
            "tracemalloc_peak_mib": round(peak / 2**20, 2),
            "note": "Python allocations only (tracemalloc), including observations"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    report = {"origin": "synthetic simulator benchmark", "environment": _env(),
              "repeat": a.repeat, "simulation": bench_simulation(a.repeat),
              "geometry": bench_geometry(a.repeat), "export": bench_export(a.repeat),
              "memory": bench_memory()}
    text = json.dumps(report, indent=2)
    print(text)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
