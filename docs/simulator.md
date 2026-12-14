# Mathematical drift simulator (Phase 2, implemented)

> Everything the simulator produces is **SYNTHETIC**. It is a deterministic *testing oracle*
> for measurement, tracking and scoring logic. It is not a physics engine. Good results on
> simulated data say **nothing** about real-world accuracy.

Code: `src/rcdrift/simulator/` (oracle). Shared geometry: `src/rcdrift/core/{course,footprint,polygon}.py`.
Measurement helpers: `src/rcdrift/engine/measurement/progress.py`. Tests: `tests/simulator/`,
`tests/core/`, `tests/engine/`. The original specification and how the build differs from it
are in `simulator-spec.md`.

## Quick use
```bash
rcdrift simulate --list-scenarios
rcdrift simulate --list-tracks
rcdrift simulate --scenario tandem_contact --seed 0 --fps 60 --export out/
rcdrift simulate --scenario solo_reference --track technical --fps 30 --export out/ --render
rcdrift simulate --parallax            # camera-height parallax experiment
```
`--render` needs the optional `viz` extra (`pip install -e ".[viz]"`, matplotlib). Without it the
command exits with code 3 and says so. Invalid input exits with code 2.
`--duration S` overrides the scenario's natural length. `--no-gif` skips the animation.

## Modules
| Module | Role |
|---|---|
| `rng.py` | `stream(seed, name)`: independent named `numpy.random.Generator`s from `SeedSequence(seed, spawn_key=(sha256(name)[:8],))`. Adding a consumer never changes another stream |
| `profiles.py` | C2 quintic "smootherstep" keyframe profiles (`SmoothProfile`) with exact 1st/2nd derivatives; `RampProgress` (piecewise-linear rate, closed form); `FollowProgress` (chase = lead − gap(t)) |
| `tracks.py` | Straight/arc track specs, curvature-continuous closed-form centreline, zones, gates, `TrackMap` export, library + seeded procedural tracks |
| `driver.py` | Driver style → line-offset `n(s)` and slip `β(s)` profiles; start/cruise/stop/reverse progress |
| `vehicle.py` | Exact kinematics from prescribed inputs (below) |
| `ground_truth.py` | Per-frame ground truth contracts, pair metrics, feasibility report |
| `events.py` | Factual measurement events from ground truth (no points, no scores) |
| `observations.py` | Corrupted observation stream generated *from* ground truth, stored separately |
| `scenarios.py` | 12 solo + 10 tandem scenarios |
| `camera.py` | Pinhole + OpenCV radial-tangential distortion, exact ground homography, parallax experiment, calibration fixtures |
| `export.py` | Run directory writer with SHA-256 manifest |
| `render.py` | Optional matplotlib bird's-eye / camera PNGs and GIF, each with a "SYNTHETIC SIMULATION" banner |
| `run.py`, `cli.py` | `simulate(SimulationConfig)` and `rcdrift simulate` |

## Prescribed vs derived (the vehicle model)
The vehicle is a **prescribed-trajectory kinematic model**. The scenario chooses three functions,
and every other quantity is derived from them **analytically**, with no numerical
differentiation and no integration drift:

| Prescribed | Meaning |
|---|---|
| `s(t)` with exact `ṡ`, `s̈` | progress along the centreline |
| `n(s)` | lateral offset of the footprint centre (+ left) |
| `β(s)` | sideslip = heading − direction of the driven line |

With centreline `c(s)`, unit tangent `T`, left normal `N`, curvature `κ(s)` and `κ'(s)`:
```
P   = c + n N
P'  = (1 − κn) T + n' N
P'' = (−κ'n − 2κn') T + ((1 − κn)κ + n'') N
velocity = P' ṡ      acceleration = P'' ṡ² + P' s̈
heading  = angle(P') + β          yaw rate = (P'×P''/|P'|² + β') ṡ
course   = angle(velocity)  (None below 0.15 m/s)      drift = wrap(heading − course)
```
These formulas are checked against central finite differences of the exact position and
heading at dt = 1e-5 s, through curvature transitions: velocity error < 1e-5 m/s,
acceleration < 2e-3 m/s², yaw rate < 1e-5 rad/s (`test_kinematics_truth.py`). A second,
fully independent check differentiates the *exported* positions with
`core.kinematics.velocities_from_samples` on irregular timestamps. The error converges at
first order (0.0050 → 0.0025 → 0.0013 m/s at 240/480/960 fps).

**Not modelled:** tyre forces, mass, friction, suspension, throttle and steering. A spin-out is a
*prescribed* heading rotation. Feasibility is **reported** per run (min `1−κn`, max speed,
yaw rate, acceleration, |β| and β-rate). Only fold-over of the driven line (`1−κn ≤ 0.05`) is
**rejected**. Reported envelope across all scenarios at 30 fps: |β| ≤ 59° (spin-out 184°),
acceleration ≤ 15 m/s², speed ≤ 4.5 m/s. Two scenarios (high angle, spin-out) exceed the 400°/s
β-rate figure in the original spec.

## Tracks
- Six library tracks (`oval`, `hairpin`, `s_curve`, `sweeper`, `variable_width`, `technical`)
  plus `procedural` (seeded, point-symmetric so it closes exactly). Open and closed, constant and
  variable width (1.0–1.6 m), left and right corners, a hairpin whose straights are within
  0.6 m of each other but ~2.8 m apart in progress.
- **Curvature continuity.** Where curvature jumps between primitives, a linear-curvature
  (clothoid) transition of `transition_m` (0.6 m, shortened for short neighbours) is centred on
  the joint. This is a box filter on κ(s): total length, total turning and the s-position of
  every joint are unchanged, so point-symmetric tracks still close to 1e-6 m. Without it, an
  offset line's speed `ṡ(1−κn)` jumped at every joint, by ~0.36 m/s on the reference line, an
  implicit infinite acceleration found by the finite-difference test. Transition positions
  use 24-point Gauss–Legendre quadrature, which is exact to rounding here.
- Open courses must start and end with a straight. They extend straight beyond both ends, and
  the lateral offset there is perpendicular, so cars behind the start or past the finish are
  measured correctly.
- Validation (`core.course.validate_course` plus closure and primitive checks) rejects
  self-intersection, kinks > 20°, width discontinuities, inside half-width ≥ turn radius,
  left/right boundary crossing, overlapping corridors and non-closing closed tracks. Every
  rejection raises `TrackValidationError` listing all issues.
- Zones: an outside zone on every arc ≥ 45° (middle 60%, 0.3 m deep, rear-of-car target)
  and optional inside clips (front target). Gates: start, initiation, finish.

## Footprint and boundary geometry (`core`)
- `VehicleGeometry`: length, width, wheelbase, overhangs (must sum to length), axle track,
  reference point. It provides named points (bumpers, axles, four tyres). Default
  `rc_drift_1_10()`: 0.44 × 0.19 m, 0.257 m wheelbase.
- `convex_polygon_separation`: exact minimum distance between oriented rectangles. Covers
  separated, parallel, rotated, corner–corner, corner–edge, touching (≤ 1e-9 m), intersecting
  and contained cases, plus overlap depth. A footprint intersection is a **geometric**
  overlap and **not** proof of physical contact.
- `footprint_clearance`: whole-footprint inside/outside test, worst corner margin, edge crossing,
  and the nearest side, against the course boundaries.

## Progress tracking (`engine/measurement/progress.py`)
`ProgressTracker` turns positions into course progress. It searches only a motion-limited window
around the previous estimate, flags `UNCERTAIN` when an unwindowed projection disagrees (a
nearby section), goes `LOST` after repeated failures, and re-acquires only when the match is
unambiguous. Missing input produces no progress, never a guess. Laps are unwrapped. Open ends
report `OFF_COURSE`. Confidence values (0.95/0.7/0.4/0.2) are **heuristic labels, not
calibrated probabilities**.

Progress is measured along a 0.05 m chord polyline. The chord-vs-arc length discrepancy per
segment is ≈ ℓ·Δθ²/24, below 5e-3 m over a whole track (tested).

## Scenarios
12 solo: `solo_reference`, `solo_wide`, `solo_shallow`, `solo_low_angle`, `solo_high_angle`,
`solo_missed_zone`, `solo_late_transition`, `solo_straightening`, `solo_spinout`, `solo_off_track`,
`solo_stop`, `solo_reverse`.
10 tandem: `tandem_matched`, `tandem_far`, `tandem_close`, `tandem_cut`, `tandem_wrong_angle`,
`tandem_late_transition`, `tandem_contact`, `tandem_similar_cars`, `tandem_missing_observations`,
`tandem_identity_ambiguity`.

Each one has an `expected` description, and a test checks that the property actually appears in
ground truth. For example, missed zone never enters `oz-1`, off-track produces boundary
violation events, contact gives footprint distance 0 with overlap start/end events, and the
proximity ordering is far > matched > close. Default track: `s_curve`. The seed perturbs driver
style (small changes in angle, line and timing) and drives every corruption stream. **No scenario
computes a score, ranking or winner.**

## Time domains
Ground truth uses `TimeDomain.SIMULATION`: integer ns since scenario start. Frame *i* is at
`round(i·1e9/fps)`, so 30 and 60 fps runs share exact timestamps and give identical ground truth
at those instants (tested). Observation timestamps can carry jitter. They stay strictly
increasing. Real capture uses `CAPTURE_MONOTONIC`, and media files use `MEDIA`.

## Observation corruption (`observations.py`)
`corrupt(frames, specs, cfg, seed)` returns `ObservationFrame`s plus a `CorruptionLog` kept
on the ground-truth side. Options: position and heading noise, 180° heading flips, timestamp
jitter, dropped frames (`dropped_before` counts them), random missing measurements, timed
occlusions, length/width scale error, identity swaps, a similar-appearance ambiguity
distance, and appearance signature noise.
- **Missing stays missing.** An occluded or dropped car has no observation. Nothing is
  interpolated, zeroed or filled in.
- Labels are neutral (`obs-A`, `obs-B`). Ground-truth vehicle IDs never appear in
  observations. Observation **order is shuffled every frame**, so identity cannot be inferred
  from position in the list.
- Ground-truth frames are never modified (tested).
- Observation confidences are synthetic heuristics.

## Camera (`camera.py`)
Pinhole cameras with optional OpenCV radial-tangential distortion: `look_at`, `overhead`,
projection with behind-camera and out-of-image flags, exact ground↔image homography, and
undistortion. `auto_cameras` places an overhead camera and an angled one (60° HFOV) to frame a
track. Ground points round-trip through the homography to < 1e-9 m. Distortion round-trips to
< 1e-6 m.

**Parallax:** an elevated feature (roof, h) back-projected to the ground with a ground-plane
homography lands `d·h/(H−h)` too far from the nadir. Simulated with H = 3 m, h = 0.12 m,
d = 2 m: **0.08333 m** (analytic 0.08333 m). This is why Phase 3 needs height compensation.

## Exported run layout
```
<scenario>.<track>.seed<N>.fps<F>/
  manifest.json                    versions, seed, parameters, feasibility, SHA-256 of every file
  track/track_map.json             TrackMap contract (origin=synthetic)
  track/course_samples.csv         s, x, y, heading, curvature, widths (for optimisers)
  cameras/<id>.json                CameraProfile + exact CalibrationProfile, pose
  cameras/calibration_fixture_<id>.json   noisy synthetic correspondences for calibration tests
  ground_truth/frames.jsonl        GroundTruthFrame per frame (state, footprint, named points,
                                   prescribed inputs, clearance, zones, pair metrics)
  ground_truth/states.csv, pairs.csv
  ground_truth/events.jsonl        MeasurementEvent per line
  ground_truth/projections.jsonl   per frame/camera/car: ground and roof corner pixels, visibility
  ground_truth/corruption_log.json exactly which corruption was applied where
  observations/observations.jsonl  ObservationFrame per line (what a perception stage would emit)
  observations/observations.csv
  render/ (with --render)          birdseye.png, camera_<id>.png, animation.gif
```
The same `(scenario, track, seed, fps, duration, simulator version)` always gives
byte-identical files (tested). Example renders are in `docs/examples/`, and can be
regenerated with `python scripts/make_examples.py`.

## Limitations (read before relying on results)
1. Kinematic, not dynamic: plausibility comes from the reported envelope, not from physics.
2. Driver behaviour is a parametric style, not learned from real drivers.
3. Tracks are straights + arcs + clothoid joins. Real tracks are taped and irregular.
4. Observation noise is Gaussian/Bernoulli. Real detectors have correlated, biased errors.
5. No image synthesis: perception (Phase 6) cannot be tested on simulator output yet.
6. Footprint overlap is not contact. Zone occupancy uses the footprint against zone polygons.
7. Event thresholds (low drift 5°, spin 90°, stop 0.05 m/s, etc.) are simulator defaults,
   not rule-book values.
8. Verified on Linux only (Python 3.12.3). Not yet run on Windows.
