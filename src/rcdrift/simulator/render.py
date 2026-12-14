"""Simple 2-D visualisation of simulation runs (optional; needs matplotlib).

Every number drawn comes from the run's ground-truth records. Every image is labelled
as synthetic simulation output.
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from rcdrift.simulator.run import SimulationResult

if TYPE_CHECKING:
    from matplotlib.axes import Axes

BANNER = "SYNTHETIC SIMULATION - not real footage"
ROOF_HEIGHT_M = 0.12


class RenderUnavailableError(RuntimeError):
    pass


def _plt() -> Any:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as e:  # pragma: no cover - exercised only without the extra
        raise RenderUnavailableError(
            "rendering needs matplotlib: pip install -e \".[viz]\"") from e
    return plt


def _vehicle_colors(res: SimulationResult) -> dict[str, tuple[float, float, float]]:
    return {v.vehicle_id: v.appearance.color_rgb for v in res.plan.vehicles}


def representative_frame(res: SimulationResult) -> int:
    """Closest tandem moment, or the solo frame with the largest on-course drift."""
    if res.frames and res.frames[0].pairs:
        return min(range(len(res.frames)),
                   key=lambda i: res.frames[i].pairs[0].footprint_distance_m)
    best, best_val = len(res.frames) // 2, -1.0
    for i, f in enumerate(res.frames):
        v = f.vehicles[0]
        d = v.state.drift_angle_rad
        if d is not None and v.state.course_progress_m is not None and abs(d) < math.pi / 2 \
                and abs(d) > best_val:
            best, best_val = i, abs(d)
    return best


def draw_birdseye(ax: Axes, res: SimulationResult, frame_index: int, trail_s: float = 3.0
                  ) -> None:
    f = res.frames[frame_index]
    c = res.track.course
    left, right = c.boundary_polylines()
    if res.track.spec.closed:
        left = np.vstack([left, left[:1]])
        right = np.vstack([right, right[:1]])
        cl = np.vstack([c.vertices, c.vertices[:1]])
    else:
        cl = c.vertices
    ax.plot(left[:, 0], left[:, 1], color="black", lw=1.2)
    ax.plot(right[:, 0], right[:, 1], color="black", lw=1.2)
    ax.plot(cl[:, 0], cl[:, 1], color="0.6", lw=0.8, ls="--", label="centreline")
    for z in res.track.zones:
        poly = np.array(z.polygon)
        zcol = "tab:orange" if z.kind.value == "outside_zone" else "tab:green"
        ax.fill(poly[:, 0], poly[:, 1], color=zcol, alpha=0.35, lw=0)
        m = poly.mean(axis=0)
        ax.text(m[0], m[1], z.zone_id, fontsize=6, ha="center", va="center")
    for g in res.track.gates:
        ax.plot([g.p1[0], g.p2[0]], [g.p1[1], g.p2[1]],
                color={"start": "green", "finish": "red"}.get(g.gate_id, "purple"), lw=2)
        if g.gate_id == "finish" and res.track.spec.closed:
            continue  # same line as the start gate on a closed course
        label = "start/finish" if g.gate_id == "start" and res.track.spec.closed else g.gate_id
        ax.text(g.p1[0], g.p1[1], label, fontsize=6)
    colors = _vehicle_colors(res)
    t_now = f.sim_time_ns
    lo = t_now - int(trail_s * 1e9)
    for vid, col in colors.items():
        pts = [v.footprint.center_m for fr in res.frames if lo <= fr.sim_time_ns <= t_now
               for v in fr.vehicles if v.vehicle_id == vid]
        if pts:
            arr = np.array(pts)
            ax.plot(arr[:, 0], arr[:, 1], color=col, lw=1.5, alpha=0.7)
    for v in f.vehicles:
        corners = np.array((*v.footprint.corners_m, v.footprint.corners_m[0]))
        col = colors[v.vehicle_id]
        ax.fill(corners[:, 0], corners[:, 1], color=col, alpha=0.85, ec="black", lw=0.8)
        cx, cy = v.footprint.center_m
        h = v.footprint.heading_rad
        ax.annotate("", xy=(cx + 0.4 * math.cos(h), cy + 0.4 * math.sin(h)), xytext=(cx, cy),
                    arrowprops={"arrowstyle": "->", "color": "black", "lw": 1.5})
        if v.state.course_rad is not None:
            cr = v.state.course_rad
            ax.annotate("", xy=(cx + 0.4 * math.cos(cr), cy + 0.4 * math.sin(cr)),
                        xytext=(cx, cy),
                        arrowprops={"arrowstyle": "->", "color": "magenta", "lw": 1.5,
                                    "ls": "--"})
    lines = [BANNER, f"scenario: {res.scenario.scenario_id}   track: {res.track.track_id}",
             f"t = {f.sim_time_ns / 1e9:.3f} s (simulation time)   seed {res.config.seed}"]
    for v in f.vehicles:
        s = v.state
        drift = "undefined (slow)" if s.drift_angle_rad is None else \
            f"{math.degrees(s.drift_angle_rad):+.1f} deg"
        prog = "off course" if s.course_progress_m is None else f"{s.course_progress_m:.2f} m"
        lines.append(f"{v.vehicle_id}: speed {s.speed_mps or 0.0:.2f} m/s, drift {drift}, "
                     f"progress {prog}, {'on track' if v.inside_track else 'OFF TRACK'}")
    for p in f.pairs:
        lines.append(f"footprint separation {p.footprint_distance_m * 100:.1f} cm "
                     f"({p.footprint_relation}); centre distance {p.center_distance_m:.2f} m")
    ax.text(0.01, 0.99, "\n".join(lines), transform=ax.transAxes, va="top", ha="left",
            fontsize=7, family="monospace",
            bbox={"facecolor": "white", "alpha": 0.85, "edgecolor": "0.5"})
    ax.plot([], [], color="black", label="heading (body)")
    ax.plot([], [], color="magenta", ls="--", label="direction of travel")
    ax.legend(loc="lower right", fontsize=6)
    ax.set_aspect("equal")
    ax.set_xlabel("X (m)")
    ax.set_ylabel("Y (m)")
    x0, y0, x1, y1 = c.bounding_box()
    pad = 0.6
    ax.set_xlim(x0 - pad, x1 + pad)
    ax.set_ylim(y0 - pad, y1 + pad + 0.25 * (y1 - y0))


def render_birdseye_png(res: SimulationResult, frame_index: int, path: Path) -> Path:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(10, 8), dpi=110)
    draw_birdseye(ax, res, frame_index)
    ax.set_title("Bird's-eye view (world metres)")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def render_camera_png(res: SimulationResult, camera_id: str, frame_index: int, path: Path
                      ) -> Path:
    plt = _plt()
    cam = res.cameras[camera_id]
    f = res.frames[frame_index]
    fig, ax = plt.subplots(figsize=(10, 5.8), dpi=110)
    left, right = res.track.course.boundary_polylines()
    for poly in (left, right):
        uv, front, _ = cam.project(np.column_stack((poly, np.zeros(len(poly)))))
        uv[~front] = np.nan
        ax.plot(uv[:, 0], uv[:, 1], color="black", lw=1)
    colors = _vehicle_colors(res)
    for v in f.vehicles:
        c = np.array(v.footprint.corners_m)
        g, _, _ = cam.project(np.column_stack((c, np.zeros(4))))
        r, _, _ = cam.project(np.column_stack((c, np.full(4, ROOF_HEIGHT_M))))
        col = colors[v.vehicle_id]
        ax.fill(g[:, 0], g[:, 1], color=col, alpha=0.4, ec=col)
        ax.plot(np.append(r[:, 0], r[0, 0]), np.append(r[:, 1], r[0, 1]), color="black",
                lw=1)
        for k in range(4):
            ax.plot([g[k, 0], r[k, 0]], [g[k, 1], r[k, 1]], color="0.3", lw=0.6)
    ax.set_xlim(0, cam.width)
    ax.set_ylim(cam.height, 0)
    ax.set_aspect("equal")
    ax.set_title(f"{BANNER}\nprojected camera '{camera_id}' at height "
                 f"{cam.position[2]:.2f} m; filled = ground footprint, outline = roof at "
                 f"{ROOF_HEIGHT_M} m (parallax)", fontsize=8)
    ax.set_xlabel("u (px)")
    ax.set_ylabel("v (px)")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def render_gif(res: SimulationResult, path: Path, out_fps: int = 12, max_frames: int = 150
               ) -> Path:
    plt = _plt()
    from matplotlib.animation import FuncAnimation, PillowWriter

    step = max(1, round(res.config.fps / out_fps))
    idx = list(range(0, len(res.frames), step))[:max_frames]
    fig, ax = plt.subplots(figsize=(7, 5.6), dpi=80)

    def update(i: int) -> list[Any]:
        ax.clear()
        draw_birdseye(ax, res, i)
        return []

    anim = FuncAnimation(fig, update, frames=idx, blit=False)
    anim.save(str(path), writer=PillowWriter(fps=out_fps))
    plt.close(fig)
    return path


def render_all(res: SimulationResult, out_dir: Path, gif: bool = True) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    k = representative_frame(res)
    paths = [render_birdseye_png(res, k, out_dir / "birdseye.png"),
             render_camera_png(res, "angled", k, out_dir / "camera_angled.png"),
             render_camera_png(res, "overhead", k, out_dir / "camera_overhead.png")]
    if gif:
        paths.append(render_gif(res, out_dir / "animation.gif"))
    return paths
