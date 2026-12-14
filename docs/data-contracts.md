# Data contracts (schema 0.2.0)

Code: `src/rcdrift/contracts/`. Tests: `tests/contracts/test_contracts.py`.

## Common rules
- Every contract is a frozen pydantic v2 model: `extra="forbid"`, NaN/inf rejected,
  JSON round-trip via `model_dump_json()` / `model_validate_json()`.
- `schema_version` is `MAJOR.MINOR.PATCH`. A payload with a different MAJOR is rejected.
  Adding optional fields is a MINOR bump. Removing, renaming or changing the meaning of a field
  is a MAJOR bump.
- Identifiers: 1–128 chars from `[A-Za-z0-9._:-]`. An ID is unique within its parent
  (session, track map, profile) and never reused for a different object. Versioned objects
  (`TrackMap`, `CalibrationProfile`, `ReferenceTrajectory`, `RuleProfile`) keep their ID and
  increment `version` on every change. Published versions are immutable.
- **Confidence** in [0, 1] is a model/tracker score. It is *not* a calibrated probability
  unless the producing component's docs say it has been calibrated on held-out data.
- **`origin: DataOrigin`** (`real` | `synthetic`) is carried on frames, detections, states,
  events, snapshots, sessions, results and replays.
- **`source: MeasurementSource`** distinguishes `observed`, `predicted`, `interpolated`,
  `manual` and `simulator_ground_truth`. Only `observed` values come from sensor evidence at
  that instant.
- `None` means "not measured". It is never a default for "perfect" or "zero".

## Contracts
| Contract | Purpose | Key invariants |
|---|---|---|
| `FrameMetadata` / `FramePacket` | One frame from any source (USB, IP, file, simulator) | uint8 image shape matches width/height/pixel format; `dropped_before` counts known lost frames. `FramePacket` is a dataclass so the numpy image isn't copied or validated per frame |
| `CameraIntrinsics` | Pinhole + OpenCV radial-tangential distortion | coefficient count is 0 (none) or 4/5/8 |
| `CameraProfile` | Configured physical camera | fps in (0, 1000] |
| `CalibrationProfile` | Undistorted pixel -> ground plane homography | non-singular; at least 4 correspondences (except simulator-exact); `PASSED` requires a measured **hold-out** RMSE; stores reference image hash for camera-movement checks |
| `TrackBoundary` | Inner/outer/wall polyline | closed needs at least 3 points |
| `ClippingZone` | Outside zone / inside clip polygon + target vehicle part | operator confirmation flag |
| `CourseGate` | Start/finish/initiation/transition line | distinct endpoints |
| `TrackMap` | Versioned track definition | unique child IDs; `APPROVED` requires confirmed direction, zones and gates |
| `OrientedBoxPx`, `Keypoint`, `VehicleDetection` | Detector output in image space | detector ID + version recorded |
| `VehiclePose` | Single-frame world pose | heading may be `None` or flagged 180°-ambiguous |
| `WorldVehicleState` | Tracked state (m, s, rad) | speed consistent with velocity; drift angle requires heading and course |
| `ReviewInterval`, `VehicleTrack` | Per-car time series | strictly increasing timestamps; open review intervals mean status cannot be `CONFIRMED` |
| `ReferenceSample`, `ReferenceTrajectory` | Ideal line with angle/speed targets and corridor | progress strictly increasing; `locked` requires approver; expert/hybrid must list expert runs |
| `ScoringCriterion`, `RuleProfile` | Configurable judging profile | `STYLE` criteria must require human review; unique criterion IDs; example profiles flagged `is_illustrative_example` |
| `RunEvent` | Explainable event (time, place, measurements, rule, confidence) | a points deduction must name its criterion and be <= 0 |
| `ScoreSnapshot` | Per-car score at time t | `total_points` is `None` if any criterion is unscored |
| `JudgingSession` | Pins every versioned input for reproducibility | track/calibration/reference/rule/software/model versions |
| `ResultEntry`, `CompetitionResult` | Rankings | final results require a reviewer and no pending reviews |
| `ReplayMetadata` | Recorded video + telemetry | relative paths only, no `..`, no drive letters |

## 0.2.0 changes (Phase 2, additive: 0.1.x payloads still validate)
| Contract | Change |
|---|---|
| `TimeDomain` (new enum) | `capture_monotonic` (real capture), `media` (file PTS), `simulation` (ns since scenario start) |
| `FrameMetadata` | new `time_domain`, default `capture_monotonic` (0.1.0 payloads load unchanged, tested) |
| `TrackMap` | new optional `centerline_closed`, `centerline_width_left_m`, `centerline_width_right_m` (one per centreline vertex, validated) and `origin` |
| `VehicleFootprint` (new) | centre, heading, length, width and corners (FL, FR, RR, RL) of the plan-view rectangle |
| `ProgressStatus`, `CourseProgressEstimate` (new, `course.py`) | progress with explicit `locked/uncertain/lost/off_course`. `lost` carries no progress, `locked` requires it |
| `VehicleObservation`, `ObservationFrame` (new, `observation.py`) | what a perception stage emits: neutral label, identity confidence, optional position/heading with sigmas, 180° ambiguity flag, dimensions, appearance signature; must contain a position or a heading, and a position needs a sigma |
| `MeasurementEventKind`, `MeasurementEvent` (new, `events.py`) | factual, explainable events with measurements and **no points** |

Simulator-only models (`simulator/ground_truth.py`: `GroundTruthFrame`, `GroundTruthVehicle`,
`GroundTruthPair`, `PrescribedInputs`) follow the same frozen-pydantic rules but are **not**
production contracts. Production code must not import them.

## Planned (not yet implemented)
- Explicit `TandemPair` / `BattleResult` contracts (Phase 9).
- A height-aware camera pose (extrinsics) contract for parallax compensation (Phase 3).
- A formal schema for the simulator run `manifest.json` (currently documented in `simulator.md`).
