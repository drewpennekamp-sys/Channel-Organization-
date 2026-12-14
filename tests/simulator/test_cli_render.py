import json
from pathlib import Path

import pytest

from rcdrift.cli import main


def test_list_commands(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["simulate", "--list-scenarios"]) == 0
    out = capsys.readouterr().out
    assert "solo_reference" in out and "tandem_contact" in out
    assert main(["simulate", "--list-tracks"]) == 0
    assert "hairpin" in capsys.readouterr().out


def test_invalid_inputs_exit_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["simulate", "--scenario", "nope"]) == 2
    assert main(["simulate", "--scenario", "solo_reference", "--fps", "0"]) == 2
    assert main(["simulate", "--scenario", "solo_reference", "--track", "nope"]) == 2


def test_parallax_command(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["simulate", "--parallax"]) == 0
    assert "0.0833" in capsys.readouterr().out


def test_export_and_render(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    rc = main(["simulate", "--scenario", "solo_reference", "--seed", "1", "--fps", "15",
               "--duration", "2", "--export", str(tmp_path), "--render", "--no-gif"])
    assert rc == 0
    (root,) = list(tmp_path.iterdir())
    assert json.loads((root / "manifest.json").read_text(encoding="utf-8"))["seed"] == 1
    pngs = sorted(p.name for p in (root / "render").glob("*.png"))
    assert "birdseye.png" in pngs and any(p.startswith("camera_") for p in pngs)
    assert (root / "render/birdseye.png").read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_short_gif(tmp_path: Path) -> None:
    pytest.importorskip("matplotlib")
    from rcdrift.simulator.render import render_gif
    from rcdrift.simulator.run import SimulationConfig, simulate
    res = simulate(SimulationConfig("tandem_contact", fps=10, duration_s=1.0,
                                    include_observations=False))
    p = render_gif(res, tmp_path / "a.gif", out_fps=5, max_frames=6)
    assert p.read_bytes()[:6] in (b"GIF89a", b"GIF87a")
