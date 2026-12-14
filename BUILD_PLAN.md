# Build plan

Each phase ends at a validation gate (defined in `docs/validation-strategy.md` §6). Do not
start a phase until the previous gate passes, except where an item is marked "parallel-safe".

| # | Phase | Key deliverables | Gate |
|---|---|---|---|
| 1 | Foundation | package, contracts, core maths, tests, docs | G1 ✅ |
| 2 | Mathematical simulator | `docs/simulator-spec.md` | G2 |
| 3 | Calibration & metric coordinates | homography (DLT + normalisation, RANSAC), undistortion, hold-out validation, camera pose for height compensation, ArUco/manual-point calibration, camera-movement detection | G3 |
| 4 | Track mapping | background model, surface segmentation (classical first), boundaries, skeleton centreline, operator editor data model, versioned TrackMap storage | G4 |
| 5 | Ideal line | A geometric (spline + constraint optimisation on the distance field), B expert runs aligned by course progress with robust statistics, C hybrid; approval + lock | G5 |
| 6 | Perception | classical baseline (background subtraction + oriented boxes) measured first; then a permissively licensed detector/keypoint model; parallax-compensated pose; multi-object tracker with appearance cues and review flags | G6 |
| 7 | Measurement engine | filtered WorldVehicleState, windowed progress tracking, footprint distance, uncertainty propagation | G7 |
| 8 | Solo scoring | RuleProfile-driven criteria, traceable RunEvents, missing-data handling | G8 |
| 9 | Tandem | lead/chase metrics, simultaneous vs same-position proximity, role swap, OMT, contact *detection* (no automatic fault) | G9 |
| 10 | Real-time | capture workers, bounded queues, recording, latency instrumentation | G10 |
| 11 | Desktop app | FastAPI (loopback) + WebSocket, SQLite, React/TS UI, Electron shell, replay, operator review | — |
| 12 | Real-world validation | instrumented accuracy study, independent judge comparison | G12 |
| 13 | Private track beta | permissioned real events | — |
| 14 | Commercial | Windows installer, code signing, offline-capable licensing, notices | legal review |

## Phase 2 (next) — breakdown and order
1. `simulator/rng.py` and the determinism harness (hash test scaffold).
2. `core/geometry`: oriented-rectangle distance (separating axis), polygon area/contains, needed by
   tandem and clipping zones. Hand-derived tests.
3. `simulator/track.py`: primitives, sampling, offsets, self-intersection rejection, TrackMap export.
4. `simulator/profiles.py` and `vehicle.py`: speed/drift profiles, feasibility checks, integration.
5. `simulator/mistakes.py`, `tandem.py`.
6. `simulator/camera.py`: projection, exact homography, parallax check, timing jitter/drops.
7. `simulator/export.py`, `scenarios.py`, `cli.py` (`rcdrift sim run`).
8. Optional `render.py` (top-down raster) only if needed for Phase 6 plumbing.

Dependencies: numpy (installed). No new dependencies are expected. If SciPy becomes necessary,
record it in `docs/licensing.md` first (BSD-3, $0).

## Parallel-safe work (can start any time)
- Collect **permissioned** real footage: ask local tracks or clubs for overhead clips with
  written consent, and record them in `docs/licensing.md`.
- Print ArUco markers and measure a test floor layout for Phase 3 real calibration (T3 data).
- Set up a Windows test machine or free CI runner to verify Windows support.
