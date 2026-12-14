"""Regenerate the small example renders committed under docs/examples/.

Usage:  python scripts/make_examples.py
Requires the optional ``viz`` extra (matplotlib). Everything produced is SYNTHETIC.
"""

from __future__ import annotations

from pathlib import Path

from rcdrift.simulator.render import (
    render_birdseye_png,
    render_camera_png,
    render_gif,
    representative_frame,
)
from rcdrift.simulator.run import SimulationConfig, simulate

OUT = Path(__file__).resolve().parents[1] / "docs" / "examples"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tandem = simulate(SimulationConfig("tandem_contact", fps=30, seed=0,
                                       include_observations=False))
    k = representative_frame(tandem)
    render_birdseye_png(tandem, k, OUT / "tandem_contact_birdseye.png")
    render_camera_png(tandem, "angled", k, OUT / "tandem_contact_camera_angled.png")
    render_gif(tandem, OUT / "tandem_contact.gif", out_fps=6, max_frames=36)
    solo = simulate(SimulationConfig("solo_reference", track_id="technical", fps=30, seed=0,
                                     include_observations=False))
    render_birdseye_png(solo, representative_frame(solo), OUT / "solo_reference_technical.png")
    for p in sorted(OUT.iterdir()):
        print(f"{p.name}: {p.stat().st_size} bytes")


if __name__ == "__main__":
    main()
