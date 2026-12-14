# RacingJudge

Software that judges RC drift competitions automatically. It uses stationary elevated cameras,
calibrated computer-vision measurements and deterministic, explainable scoring.

> **Status: pre-alpha (Phase 2 complete).** What exists today: the core maths library (including
> exact footprint and course geometry), typed data contracts, a deterministic **synthetic**
> drift simulator for testing, tests and engineering docs. **No camera input, car
> detection, tracking, track mapping or scoring exists yet.** Simulator output is synthetic
> and says nothing about real-world accuracy. See `BUILD_STATUS.md` for the verified state.

## Quick start

### Windows (PowerShell). The target platform, but this setup is not yet verified on Windows
```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\rcdrift smoke
powershell -ExecutionPolicy Bypass -File scripts\check.ps1
```

### Linux / macOS (verified on Ubuntu 24.04)
```bash
uv venv .venv -p 3.12 && uv pip install -p .venv -e ".[dev]"
# or: python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/rcdrift smoke
scripts/check.sh            # ruff + mypy --strict + pytest + smoke
```

### Mathematical simulator (synthetic test data)
```bash
rcdrift simulate --list-scenarios          # 12 solo + 10 tandem scenarios
rcdrift simulate --list-tracks             # 6 library tracks + seeded procedural
rcdrift simulate --scenario tandem_contact --seed 0 --fps 60 --export out/
uv pip install -p .venv -e ".[viz]"        # optional: matplotlib for --render
rcdrift simulate --scenario solo_reference --track technical --export out/ --render
rcdrift simulate --parallax                # camera-height parallax experiment
```
Details: `docs/simulator.md`. Example renders: `docs/examples/`.

`rcdrift smoke` computes real results (distances, angle wrapping, non-uniform-timestep
velocity, drift angle, course progress, contract round-trip) and compares them with
hand-derived expected values. It exits with code 1 on any mismatch.

## Repository map
| Path | What |
|---|---|
| `src/rcdrift/core/` | Pure maths: units, angles, geometry, kinematics, polygons, footprints, course geometry |
| `src/rcdrift/contracts/` | Versioned, validated data contracts between components (schema 0.2.0) |
| `src/rcdrift/engine/measurement/` | Progress tracker (windowed, ambiguity-aware) |
| `src/rcdrift/simulator/` | Synthetic testing oracle: tracks, kinematics, scenarios, corruption, camera, export |
| `src/rcdrift/interfaces.py` | Protocols for independent optimiser / measurement / scoring work |
| `src/rcdrift/cli.py` | `rcdrift smoke`, `rcdrift version`, `rcdrift simulate` |
| `tests/` | pytest suite (unit, contract, simulator, determinism, architecture rules) |
| `benchmarks/` | measured simulator benchmarks (`docs/benchmarks.md`) |
| `docs/` | architecture, coordinate system, contracts, validation, licensing, simulator, integration |
| `AGENTS.md` / `CLAUDE.md` | Permanent rules for coding agents |
| `BUILD_PLAN.md` / `BUILD_STATUS.md` | Roadmap with gates / current verified state |

## Principles
Real measurements only. Deterministic and explainable scoring. Synthetic data is always
labelled. Local-first and offline. $0 additional spend without approval. See `AGENTS.md`.

Proprietary. All rights reserved.
