# Build plan

Each phase ends at a validation gate (defined in `docs/validation-strategy.md` §6). Do not
start a phase until the previous gate passes, except where an item is marked "parallel-safe".

| # | Phase | Key deliverables | Gate |
|---|---|---|---|
| 1 | Foundation | package, contracts, core maths, tests, docs | G1 ✅ |
| 2 | Mathematical simulator | `docs/simulator.md` (spec: `docs/simulator-spec.md`) | G2 ✅ (Linux) |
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

## Phase 2 — done (2026-12-14)
Delivered as described in `docs/simulator.md`. Deviations from the spec are listed in
`docs/simulator-spec.md`. Gate G2 evidence is in `BUILD_STATUS.md`.

## Phase 3 (next): production camera calibration — breakdown and order
1. Licence check and record OpenCV (`opencv-python-headless`, Apache-2.0; check the wheel's
   bundled FFmpeg/LGPL) in `docs/licensing.md` before adding it, or implement DLT in numpy first.
2. `engine/calibration`: normalised DLT homography and RANSAC from point correspondences, with
   reprojection and **hold-out** RMSE. Test with `cameras/calibration_fixture_*.json` from the
   simulator (synthetic, known answer: recover the exact homography to < 1 mm).
3. Intrinsics + distortion handling (undistort before homography); round-trip tests against
   `simulator/camera.py`.
4. Camera pose (extrinsics) from the homography + intrinsics, giving camera height and the
   parallax correction `d·h/(H−h)`, validated against the simulator's roof projections.
5. Marker/manual-point workflow data model; camera-movement detection via reference-image
   hash/features.
6. Real data (T3): measured floor layout with printed markers on the owner's camera.
   **Blocked until a real setup is available.**

## Parallel-safe work (can start any time)
- Collect **permissioned** real footage: ask local tracks or clubs for overhead clips with
  written consent, and record them in `docs/licensing.md`.
- Print ArUco markers and measure a test floor layout for Phase 3 real calibration (T3 data).
- Set up a Windows test machine or free CI runner to verify Windows support.
