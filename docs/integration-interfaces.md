# Integration interfaces (for independent research work)

Phase 2 deliberately **does not** implement a perfect-line optimiser, expert-run learner or
any judging/scoring. Those can be built independently against stable contracts and the
Protocols in `src/rcdrift/interfaces.py`, then tested with simulator output.

## Rules for integrators
- Depend on `rcdrift.contracts`, `rcdrift.core` and `rcdrift.interfaces`. **Never import
  `rcdrift.simulator`** from production code (the architecture tests enforce this for
  `engine/`, `contracts/`, `core/` and `interfaces.py`). Read simulator output from exported
  files or `SimulationResult` in tests only.
- Production algorithms consume **observations**, never ground truth. Use ground truth only to
  grade your algorithm's output in tests.
- Missing data arrives as missing (no observation / `None`). It is never a score.
- Results on synthetic runs must be labelled synthetic (`origin=synthetic`).

## Track geometry
- `track/track_map.json` → `TrackMap` (schema 0.2.0): boundaries, zones, gates,
  `centerline` + `centerline_closed` + per-vertex `centerline_width_left_m/right_m`.
- `rcdrift.interfaces.course_from_track_map(track) -> core.course.Course` gives projection,
  tangent/normal/curvature, widths, boundary polylines, `footprint_clearance`, and
  `validate_course`.
- `track/course_samples.csv`: `s_m, x_m, y_m, heading_rad, curvature_1pm, width_left_m,
  width_right_m` at 0.05 m spacing. This is what a line optimiser needs (curvature is the
  exact analytic value).

## Protocols (`src/rcdrift/interfaces.py`)
| Protocol | Signature | Notes |
|---|---|---|
| `ReferenceTrajectoryGenerator` | `generate(track, course, expert_runs=()) -> ReferenceTrajectory` | proposals must be operator-approved and locked before judging |
| `IncrementalMeasurement` | `on_frame(ObservationFrame) -> [MeasurementEvent]`, `finish()` | frames arrive in timestamp order; may have gaps (`dropped_before`) |
| `SoloRunScorer` | `score(run_id, track, reference, rules, vehicle, events) -> ScoreSnapshot` | rule-profile driven, deterministic |
| `TandemBattleScorer` | `score(run_id, track, reference, rules, lead, chase, events) -> (ScoreSnapshot, ScoreSnapshot)` | contact is evidence for review, not an automatic fault |

## Measurement inputs
- `ObservationFrame` / `VehicleObservation`: neutral labels (`obs-A`...), position and heading with
  sigmas, possible 180° ambiguity, dimensions, appearance signature, identity confidence,
  detection confidence. List order carries no meaning.
- `MeasurementEvent` (`contracts/events.py`): factual events (zone enter/exit, boundary
  violation, footprint overlap, drift direction change, low drift angle, spin, stop/move,
  reverse, gate crossing). Events carry measurements, never points.
- `CourseProgressEstimate` (`contracts/course.py`): progress with explicit
  `LOCKED/UNCERTAIN/LOST/OFF_COURSE` status. `engine.measurement.progress.ProgressTracker`
  is a reference implementation.
- `core.footprint` / `core.polygon`: exact footprint distance and boundary compliance.

## Grading against ground truth (tests only)
`ground_truth/frames.jsonl` gives the exact state, footprint, named points, prescribed inputs,
boundary clearance, zones occupied and pair metrics (simultaneous footprint distance and
same-position time lag). `ground_truth/corruption_log.json` gives the label map
(`obs-A` → vehicle) and every drop, miss, flip and swap, so a tracker can be graded on identity
recovery.

## Compatibility promise
Contracts follow semantic versioning (`data-contracts.md`): MINOR changes add optional fields
only. The Protocols are new in 0.2.0 and may still change before Phase 5. Any change will
be recorded in the ADR log.
