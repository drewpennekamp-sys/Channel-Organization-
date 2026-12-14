# Architecture

## Goals that drive the design
1. **Explainable, reproducible judging.** Every point comes from a measurement, a rule
   and a timestamp. The same inputs and versions produce the same result.
2. **Replaceable components.** A detector, tracker or reference generator can be swapped
   without touching the scoring engine.
3. **Local and offline.** Runs on a customer's Windows PC with a consumer camera and no
   cloud dependency for judging.
4. **Honest uncertainty.** Every measurement carries a source, confidence and sigma.
   Uncertain identity or missing data triggers review.

## Component pipeline
```
 FrameSource (USB | IP | file | simulator)
     │  FramePacket (bounded queue, drop-oldest + counted)
     ▼
 Detector ──► VehicleDetection (image space)
     ▼
 PoseEstimator ──► VehiclePose (world, height-compensated)   uses CalibrationProfile
     ▼
 Tracker ──► VehicleTrack / WorldVehicleState (identity, filtering, predicted vs observed)
     ▼
 MeasurementEngine ──► progress, offset, drift angle, proximity   uses TrackMap, ReferenceTrajectory
     ▼
 RuleEngine ──► RunEvent, ScoreSnapshot                            uses RuleProfile
     ▼
 Session/Results ──► CompetitionResult, ReplayMetadata ──► local API (FastAPI + WebSocket) ──► UI
```
Each arrow is a typed contract from `rcdrift.contracts`. Each stage has its own tests and can
be fed from recorded contract streams (JSONL) instead of live upstream stages.

## Package layout
Only the modules marked ✅ exist. The rest are planned, and their directories will be created
when they get real code.

```
src/rcdrift/
  core/            ✅ units, angles, geometry, kinematics, polygon, footprint, course (pure maths)
  contracts/       ✅ typed, versioned data contracts (schema 0.2.0)
  interfaces.py    ✅ Protocols for independent optimiser/measurement/scoring work
  cli.py           ✅ `rcdrift smoke`, `rcdrift version`, `rcdrift simulate`
  simulator/       ✅ Phase 2: tracks, prescribed kinematics, scenarios, corruption, camera,
                      export, optional rendering (testing oracle; never imported by production)
  engine/
    camera/        ⏳ Phase 10: capture sources, bounded queues, health monitoring
    calibration/   ⏳ Phase 3: homography, intrinsics, hold-out validation
    track_mapping/ ⏳ Phase 4
    perfect_line/  ⏳ Phase 5
    detection/     ⏳ Phase 6 (must not import simulator)
    pose_estimation/ ⏳ Phase 6
    tracking/      ⏳ Phase 6
    measurement/   ✅ progress tracker (Phase 2) · ⏳ rest in Phase 7
    scoring/       ⏳ Phase 8
    tandem/        ⏳ Phase 9
    replay/        ⏳ Phase 11
  backend/         ⏳ Phase 11: FastAPI on 127.0.0.1, WebSocket telemetry, SQLite
frontend/, desktop/ ⏳ Phase 11: React + TypeScript, Electron shell (to be confirmed by an ADR)
training/          ⏳ Phase 6: datasets, annotation, model training/export (ONNX)
benchmarks/        ✅ simulator benchmarks · ⏳ Phase 6+: accuracy and latency with recorded hardware
```
This is a single installable `src/` package instead of top-level `engine/`, `simulator/`... folders.
That means one import root, no `sys.path` hacks, and clean Windows packaging (ADR-002).

## Real-time design (Phase 10, recorded now so earlier code stays compatible)
- Each stage runs in its own worker with a **bounded queue**. Capture never blocks on
  inference. When full, the oldest unprocessed frame is dropped and counted in
  `dropped_before`. Recording runs in parallel so the replay is complete even when inference
  drops frames.
- The UI receives score/telemetry snapshots over a WebSocket at a throttled rate. UI
  rendering can never block scoring.
- Latency is measured per stage from `capture_ts_ns` to the result emission time on the same
  monotonic clock.

## Architectural decision records
**ADR-001 — Measurement + rules, not end-to-end learning.** Neural networks are used only for
perception (detection/pose). All judging is deterministic maths over calibrated measurements.
*Why:* explainability, reproducibility, no per-run API cost, and judges can audit it.

**ADR-002 — Single `src/rcdrift` package.** *Why:* clean imports and packaging. Subsystems are
subpackages created only when they contain real code.

**ADR-003 — Pydantic v2 for contracts; plain dataclasses for hot-path image data.**
*Why:* strict validation and JSON schemas at component boundaries. `FramePacket` avoids
per-frame validation cost and array copies. Pydantic is MIT-licensed.

**ADR-004 — SI units, integer-ns monotonic timestamps, angles in [-pi, pi).** *Why:*
removes ambiguity, makes dropped frames safe, and gives exact time arithmetic. See
`coordinate-system.md`.

**ADR-005 — Ground-plane homography plus explicit height compensation.** A homography alone is
wrong for elevated features (8 cm error in a typical setup). The pose stage must compensate and
report the residual error.

**ADR-006 — Minimal runtime dependencies.** Only `numpy` and `pydantic` so far. OpenCV, SciPy,
ONNX Runtime etc. are added in the phase that needs them, after a licence check
(`licensing.md`).

**ADR-007 — Python 3.12 as the development baseline, supporting 3.11–3.13.** *Why:* broad wheel
availability on Windows for OpenCV/ONNX Runtime/PyTorch.

**ADR-008 — Canonical agent instructions in AGENTS.md, imported by CLAUDE.md.** *Why:* one
source of truth for every coding agent.

**ADR-009 — Prescribed-trajectory kinematic simulator, not a dynamics model (Phase 2).**
The scenario prescribes progress s(t), line offset n(s) and sideslip β(s). Position,
velocity, acceleration, heading and yaw rate are then derived in closed form. *Why:* exact,
deterministic ground truth with no integration drift, and every scenario property is directly
controllable. *Cost:* no tyre or force realism. A plausibility envelope is reported per run
instead (`simulator.md`).

**ADR-010 — Curvature-continuous tracks via centred clothoid transitions.** Curvature jumps
at primitive joints are replaced by linear-curvature ramps centred on each joint (a box filter
on κ). *Why:* with constant curvature per piece, an offset driving line's speed
`ṡ(1−κn)` jumped at every joint, an implicit infinite acceleration that an independent
finite-difference test exposed. Centring preserves length, turning and joint positions,
so closure is unchanged.

**ADR-011 — Shared geometry lives in `core`, measurement helpers in `engine`.** Course
projection, footprint geometry and polygon distance are pure maths used by the simulator *and*
by future production measurement. The simulator depends on them, never the reverse. Tests
enforce no package-level import cycles and no simulator imports from `engine`, `contracts`,
`core` or `interfaces`.

**ADR-012 — Ground truth and observations are separate streams.** Observations are generated
*from* ground truth by a seeded corruption stage, written to a separate directory, use
neutral labels and shuffled order, and leave missing data missing. A `CorruptionLog` on the
ground-truth side records exactly what was done. *Why:* trackers and scorers can be graded
honestly without access to the oracle.

**ADR-013 — Optional visualisation extra.** matplotlib (+ Pillow) is installed only through
the `viz` extra and imported lazily. *Why:* the core product stays dependency-light, and
rendering is a developer aid, not a product feature.
