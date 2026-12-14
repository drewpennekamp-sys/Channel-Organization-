import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from rcdrift.contracts import MeasurementEvent, ObservationFrame, TrackMap
from rcdrift.simulator.export import render_files, write_run
from rcdrift.simulator.ground_truth import GroundTruthFrame
from rcdrift.simulator.run import SimulationConfig, simulate
from rcdrift.simulator.scenarios import SCENARIOS


def _files(seed: int, fps: float = 30.0) -> dict[str, str]:
    return render_files(simulate(SimulationConfig("tandem_missing_observations", seed=seed,
                                                  fps=fps, duration_s=4.0)))


def test_same_seed_identical_bytes() -> None:
    assert _files(7) == _files(7)


def test_different_seed_changes_driver_and_observations() -> None:
    # the seed drives both the per-driver style perturbation and the corruption streams
    a, b = _files(7), _files(8)
    assert a["observations/observations.jsonl"] != b["observations/observations.jsonl"]
    assert a["ground_truth/states.csv"] != b["ground_truth/states.csv"]
    assert a["track/track_map.json"] == b["track/track_map.json"]  # library track: fixed


def test_export_layout_hashes_and_contracts(tmp_path: Path) -> None:
    res = simulate(SimulationConfig("tandem_contact", seed=1, fps=30, duration_s=4.0))
    root = write_run(res, tmp_path)
    man = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    assert man["origin"] == "synthetic" and "SYNTHETIC" in man["warning"]
    assert man["frame_count"] == len(res.frames)
    for rel, digest in man["files_sha256"].items():
        assert hashlib.sha256((root / rel).read_bytes()).hexdigest() == digest
    TrackMap.model_validate_json((root / "track/track_map.json").read_text(encoding="utf-8"))
    lines = (root / "ground_truth/frames.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(res.frames)
    for ln in lines:
        assert GroundTruthFrame.model_validate_json(ln).origin.value == "synthetic"
    for ln in (root / "ground_truth/events.jsonl").read_text(encoding="utf-8").splitlines():
        MeasurementEvent.model_validate_json(ln)
    obs = (root / "observations/observations.jsonl").read_text(encoding="utf-8").splitlines()
    for ln in obs:
        ObservationFrame.model_validate_json(ln)
    header = (root / "ground_truth/states.csv").read_text(encoding="utf-8").splitlines()[0]
    assert header.startswith("frame_index,")
    # ground truth and observations live in separate directories
    assert not any("ground_truth" in p for p in man["files_sha256"] if p.startswith("obs"))


def test_invalid_config_rejected() -> None:
    for cfg in (SimulationConfig("solo_reference", fps=0),
                SimulationConfig("solo_reference", seed=-1),
                SimulationConfig("solo_reference", duration_s=-1.0),
                SimulationConfig("nope")):
        with pytest.raises((ValueError, KeyError)):
            simulate(cfg)


@pytest.mark.parametrize("sid", sorted(SCENARIOS))
def test_every_scenario_is_byte_deterministic(sid: str) -> None:
    def digest() -> str:
        res = simulate(SimulationConfig(sid, seed=12, fps=10, duration_s=3.0))
        files = render_files(res)
        return hashlib.sha256("".join(k + v for k, v in sorted(files.items())).encode()
                              ).hexdigest()

    assert digest() == digest()


def test_deterministic_across_processes_and_hash_seeds(tmp_path: Path) -> None:
    """Set/dict iteration order must not leak into outputs (PYTHONHASHSEED varies)."""
    manifests = []
    for hs in ("1", "2"):
        out = tmp_path / hs
        env = {**os.environ, "PYTHONHASHSEED": hs}
        subprocess.run([sys.executable, "-m", "rcdrift", "simulate", "--scenario",
                        "tandem_similar_cars", "--seed", "3", "--fps", "10", "--duration", "3",
                        "--export", str(out)], check=True, env=env, capture_output=True)
        (man,) = list(out.glob("*/manifest.json"))
        manifests.append(man.read_bytes())
    assert manifests[0] == manifests[1]
