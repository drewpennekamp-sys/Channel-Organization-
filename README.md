# RacingJudge

Software that judges RC drift competitions automatically. It uses stationary elevated cameras,
calibrated computer-vision measurements and deterministic, explainable scoring.

> **Status: pre-alpha foundation (Phase 1).** What exists today is the core maths library,
> typed data contracts, tests and the engineering documentation. **No camera input, car
> detection, tracking, track mapping or scoring exists yet.** See `BUILD_STATUS.md` for the
> verified state.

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

`rcdrift smoke` computes real results (distances, angle wrapping, non-uniform-timestep
velocity, drift angle, course progress, contract round-trip) and compares them with
hand-derived expected values. It exits with code 1 on any mismatch.

## Repository map
| Path | What |
|---|---|
| `src/rcdrift/core/` | Pure maths: units, angles, geometry, kinematics |
| `src/rcdrift/contracts/` | Versioned, validated data contracts between components |
| `src/rcdrift/cli.py` | `rcdrift smoke`, `rcdrift version` |
| `tests/` | pytest suite (unit, contract, repeatability, architecture rules) |
| `docs/` | architecture, coordinate system, contracts, validation, licensing, simulator spec |
| `AGENTS.md` / `CLAUDE.md` | Permanent rules for coding agents |
| `BUILD_PLAN.md` / `BUILD_STATUS.md` | Roadmap with gates / current verified state |

## Principles
Real measurements only. Deterministic and explainable scoring. Synthetic data is always
labelled. Local-first and offline. $0 additional spend without approval. See `AGENTS.md`.

Proprietary. All rights reserved.
