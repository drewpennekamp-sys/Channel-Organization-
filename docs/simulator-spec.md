# Mathematical drift simulator: specification (Phase 2)

Status: **implemented (Phase 2, 2026-12-14).** This file is the original specification, kept
for traceability. The as-built documentation is `simulator.md`. Where the build differs from the
specification, the table below says how and why.

## As-built deviations from this specification
| Spec item | As built | Reason |
|---|---|---|
| Package layout (`track.py`, `tandem.py`, `mistakes.py`; `rcdrift sim run`) | `tracks.py`, `driver.py`, `scenarios.py` (tandem + mistakes are scenario builders), `ground_truth.py`, `events.py`, `observations.py`; CLI `rcdrift simulate --scenario ...` | the Phase 2 work order asked for `rcdrift simulate`; mistakes are expressed as profile changes per scenario |
| Integrate `s` with a 1 ms sub-step | progress is closed form (piecewise-linear rate), so no integration is needed | exact ground truth, no drift (ADR-009) |
| Speed/lateral-acceleration and β-rate limits *enforced* | **reported** per run (`FeasibilityReport`); only line fold-over is rejected | the spin-out scenario must exceed normal limits deliberately. Envelope is regression-tested |
| Optional clothoid smoothing | always on (0.6 m centred transitions) | needed for continuous speed on offset lines (ADR-010) |
| Procedural generator: radius [0.6, 3.0], sweep [30°, 180°] | radius [1.0, 3.0], sweeps [40°, 130°] plus one closing arc of 30°–200°, straights [0.8, 3.0] m, point-symmetric closure, validated | guarantees exact closure and drivable widths |
| Raster `frames/` (numpy) | matplotlib bird's-eye + camera PNG/GIF (optional `viz` extra) | a human-readable check was the actual need. A raster for perception plumbing is deferred to Phase 6 |
| `ground_truth.jsonl`, `camera.json` at the run root | sub-directories `track/`, `cameras/`, `ground_truth/`, `observations/` + CSV mirrors | keeps the oracle and observations visibly apart (ADR-012) |
| Event names (`STRAIGHTENING`, `SPINOUT`, `CLIP_MISS`, ...) | factual `MeasurementEventKind` (low drift angle, spin threshold, zone enter/exit, boundary violation, footprint overlap ...) | events describe measurements, not judgements. A "missed clip" is the absence of a zone entry |
| Catalogue names (§8) | 12 solo + 10 tandem scenarios listed in `simulator.md` | Phase 2 work order defined the scenario list |
| `angled_camera_parallax` scenario | `rcdrift simulate --parallax` + per-frame roof/ground projections for every run | parallax applies to every run, not one scenario |

## Purpose
Produce runs with **exact ground truth** to test tracking, measurement, reference-line and
scoring logic before real footage exists. It is a *testing oracle*, not a physics engine, and its
output is always labelled `origin=synthetic`. Success on simulated data is never evidence of
real-world accuracy.

Non-goals for Phase 2: photorealism, tyre/suspension dynamics, Blender rendering, ML training.

## Package layout (as originally specified; see deviations above)
```
src/rcdrift/simulator/
  rng.py          seeded sub-stream factory
  track.py        procedural track generator -> SimTrack (+ TrackMap export)
  profiles.py     speed and drift-angle profiles along course progress
  vehicle.py      kinematic drift vehicle; integrates a run -> list[WorldVehicleState]
  tandem.py       lead/chase scenario composition
  mistakes.py     scenario modifiers (spin-out, straightening, off-track, contact)
  camera.py       pinhole + distortion projection, frame timing (jitter/drops)
  render.py       optional top-down raster frames (numpy only) for pipeline plumbing tests
  export.py       JSONL/JSON writers; manifest
  scenarios.py    named scenario catalogue
  cli.py          `rcdrift sim run <scenario> --seed N --out DIR`
```
Dependencies: numpy only. SciPy is added only if a spline/ODE requirement truly needs it.

## 1. Determinism
- One `numpy.random.SeedSequence(seed)` per scenario, `spawn()`ed into named sub-streams
  (`track`, `driver_lead`, `driver_chase`, `camera`, `timing`, `noise`). Adding a new
  consumer does not change existing streams.
- No global RNG, no wall-clock reads, no dict-order dependence, no multithreaded reduction.
- Integer-nanosecond simulation clock.
- Acceptance: the same `(scenario, seed, simulator_version)` produces **byte-identical** output
  files (hash-compared in a test).

## 2. Track representation
- `SimTrack`: centreline as a sequence of primitives: `Straight(length_m)` and
  `Arc(radius_m, sweep_rad)` (signed: + = left/CCW). These are joined G1-continuously (tangent
  matched) and later optionally smoothed with clothoid transitions.
- Sampled to a dense polyline with arc length `s`. Constant `width_m` or `width(s)`.
- Derived exactly: inner/outer boundaries (offset curves), curvature `k(s)`, total length.
- Procedural generator: a random sequence of primitives with radius in [0.6, 3.0] m, sweep in
  [30°, 180°], straights in [0.5, 4] m. Reject self-intersecting layouts (boundary polygons
  must not overlap except at adjacent segments). Bounding box fits the camera's view.
- Export to `TrackMap` (boundaries, centreline, gates, clipping zones generated from rules
  such as "outside zone on the outer boundary of arc k from s_a to s_b") with
  `confirmed_by_operator=True` *only* because they are simulator-defined. The map stays
  `origin`-tagged through the session.

## 3. Vehicle state and kinematics
State at each step: `(x, y, heading, course, speed, drift_angle, yaw_rate, s, lateral_offset)`.
Kinematic model ("path + slip"):
1. The driver follows a **target line** = centreline offset `n(s)` (left positive) chosen from the
   scenario, which lets lines hug the outside zones.
2. The **course angle** is the tangent of the target line at `s` (plus optional small lateral
   tracking error from a first-order lag).
3. **Speed** `v(s)` comes from a profile: per-section targets, limited by
   `|a_long| <= a_max` and lateral `v^2 * k <= a_lat_max`.
4. **Drift angle** `beta(s)` comes from a profile: 0 on straights before the initiation gate, ramping
   with bounded rate `|d beta/dt| <= beta_rate_max` to a section target (sign follows corner
   direction), and passing through 0 at transitions (switching direction).
5. `heading = wrap(course + beta)`. Yaw rate is the analytic derivative, cross-checked against finite
   differences.
6. Integrate `s` with `ds/dt = v` using a fixed sub-step (e.g. 1 ms), then sample at camera times.
Vehicle footprint: a length/width rectangle (defaults 0.44 × 0.19 m, a 1/10 RC drift body),
plus a body-roof height (default 0.12 m) for the camera projection.

Feasibility limits (configurable, all checked): max |beta| ≤ 70°, beta rate ≤ 400°/s,
yaw accel bound, lateral accel bound. Profiles that violate them are rejected at build time.

## 4. Tandem scenarios
- Lead runs a scenario as above. The chase follows a **progress gap** `g(t)` (metres of course
  progress behind the lead) and its own line offset/angle profile.
- Ground truth outputs include both **simultaneous** proximity (footprint-to-footprint
  distance at the same instant) and **same-position** comparisons (chase state when it
  reaches the lead's progress `s`).
- Footprint distance = the minimum distance between two oriented rectangles (0 when overlapping),
  computed exactly with a separating-axis test plus edge-distance. A `contact` flag is set on overlap.

## 5. Mistake modifiers (each with exact event ground truth)
| Modifier | Effect | GT event |
|---|---|---|
| `straighten(s_a, s_b)` | beta → 0 within section | `STRAIGHTENING` interval |
| `spinout(s_a)` | beta grows past 90°, then speed decays to 0 | `SPINOUT` at time/position |
| `off_track(s_a, s_b, depth)` | line offset exceeds the boundary | `OFF_TRACK` interval |
| `miss_clip(zone)` | line offset keeps the target part outside the zone | `CLIP_MISS` |
| `late_initiation(ds)` | initiation ramp shifted | timing delta |
| `contact(t)` | chase gap closes to overlap | `CONTACT_SUSPECTED` (+ who, only in GT) |
| `jitter/dropout` (camera) | irregular timestamps, dropped frames | `dropped_before` counts |

## 6. Camera projection
- Pinhole camera with `CameraIntrinsics` (optional radial-tangential distortion) and a pose:
  height `H`, position, pitch (0 = straight down), yaw.
- Projects 3-D points: footprint corners at z = 0 **and** roof corners at z = h. That lets tests
  measure the parallax error predicted by `coordinate-system.md`.
- Provides the exact ground-plane homography (`CalibrationMethod.SIMULATOR_EXACT`) and
  synthetic calibration correspondences with configurable pixel noise for Phase 3 tests.
- Frame timing: nominal fps, Gaussian jitter (σ configurable), independent drop
  probability, optional burst drops. Timestamps strictly increase.
- Visibility: points outside the image or behind the camera are flagged. Partial visibility is
  reported per corner.

## 7. Outputs
Per run directory:
```
manifest.json         scenario name, seed, simulator & schema versions, parameters, file hashes
track_map.json        TrackMap
camera.json           CameraProfile + exact CalibrationProfile
ground_truth.jsonl    WorldVehicleState per car per frame (source=simulator_ground_truth)
projections.jsonl     per frame per car: corner/roof pixels, visibility
events.jsonl          ground-truth events (RunEvent-shaped, origin=synthetic, no points)
frames/ (optional)    top-down PNG/NPZ raster frames, only when requested
```
Ground truth is written to separate files. Production inference APIs accept only
`FramePacket`s and never receive these files. `tests/test_architecture_rules.py` enforces
the import boundary.

## 8. Scenario catalogue (initial)
`solo_clean_oval`, `solo_figure8_transitions`, `solo_straightening`, `solo_spinout`,
`solo_off_track`, `solo_dropped_frames`, `tandem_clean`, `tandem_close_proximity`,
`tandem_contact`, `tandem_role_swap`, `angled_camera_parallax`, `procedural_<seed>`.

## 9. Acceptance criteria for Phase 2
1. All the modules above are implemented with strict types, and lint is clean.
2. **Invariants tested:** speed ≥ 0; |a_lat| and beta rate within limits; heading = course + beta
   (wrapped) to 1e-9; finite-difference velocity of GT positions matches GT velocity
   within a tolerance derived from the sub-step; `s` is monotonic for non-spin runs;
   footprint distance is correct on hand-built rectangle cases.
3. Projection tests: points on the ground round-trip through the exact homography to < 1e-6 m;
   roof-point ground error matches `d*h/(H-h)` to < 1e-6 m.
4. Determinism hash test passes for every catalogue scenario.
5. `rcdrift sim run <scenario>` writes the output layout and validates every line against the
   contracts.
6. Runtime: a 30 s, 60 fps tandem scenario generates in < 10 s on the dev container (measured
   and recorded).
7. `BUILD_STATUS.md` updated with real results.
