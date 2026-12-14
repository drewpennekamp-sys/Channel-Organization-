# Build status

_Last updated: 2026-12-14 — Phase 2 (mathematical simulator) milestone._

## Overall
**Phase 1: PASS. Phase 2: PASS on Linux; not verified on Windows.** RacingJudge has a
deterministic **synthetic** drift simulator for testing, plus the shared course, footprint and
progress geometry. No camera input, vision, tracking of real cars, scoring or UI exists yet.
Simulator results are **synthetic** and are not evidence of real-world accuracy.

## Environment used
Ubuntu 24.04 cloud container (x86_64 Intel Xeon, 4 vCPU, 15.7 GiB RAM, **no GPU**), Python
3.12.3 in `.venv`. Python 3.11.18 and 3.13.18 were also tested in throwaway environments. uv 0.11.32.
This is **not** the customer target (Windows 10/11).

## Completed (verified)
### Phase 1 (foundation)
Package `rcdrift`, core maths, contracts, CLI smoke test, architecture rules and docs (see the git history).

### Phase 2 (simulator), see `docs/simulator.md`
- **core/** `polygon.py` (exact convex separation, touching/intersecting/contained, overlap
  depth, point-in-polygon, simplicity); `footprint.py` (`VehicleGeometry` with wheelbase,
  overhangs, axle track, reference point, named points); `course.py` (`Course`: arc length,
  tangent/normal/curvature, widths, windowed projection with open-end extension, section
  candidates, boundary polylines, `validate_course`, whole-footprint `footprint_clearance`).
- **engine/measurement/progress.py**: `ProgressTracker` (motion window, nearby-section
  conflict → `uncertain`, `lost` after repeated failure, unambiguous re-acquire, lap unwrap,
  missing input = no progress).
- **simulator/**:
  - Seeded named RNG streams; C2 profiles.
  - 6 library tracks plus a seeded procedural track, with curvature-continuous clothoid joins.
  - Exact prescribed kinematics with a reported plausibility envelope.
  - Ground truth with pair metrics; factual events.
  - Observation corruption: noise, flips, jitter, drops, missing data, occlusion, dimension
    error, identity swaps and ambiguity. Labels are neutral and order is shuffled.
  - **12 solo + 10 tandem scenarios**, each with a tested property.
  - Pinhole/distortion cameras, exact homography, parallax experiment, calibration fixtures.
  - JSON/JSONL/CSV export with a SHA-256 manifest; optional PNG/GIF rendering;
    `rcdrift simulate`.
- **contracts 0.2.0** (additive): `TimeDomain`, `VehicleFootprint`,
  `CourseProgressEstimate`, `VehicleObservation`/`ObservationFrame`, `MeasurementEvent`,
  and `TrackMap` centreline widths/closure/origin. A 0.1.0 payload still loads (tested).
- **interfaces.py**: Protocols for an independent reference-line generator, incremental
  measurement and solo/tandem scorers. Nothing here implements them (no optimiser, no judging).
- Benchmarks script + results; docs: `simulator.md`, `integration-interfaces.md`,
  `benchmarks.md`, ADR-009…013, updated contracts/coordinates/licensing/spec deviations.

## Test results (actually executed, 2026-12-14, Linux)
```
scripts/check.sh (Python 3.12.3):
  ruff check .   -> All checks passed!
  mypy (strict)  -> Success: no issues found in 42 source files
  pytest -q      -> 231 passed in 38.63s
  rcdrift smoke  -> 10/10 PASS, "smoke: OK"
Python 3.13.18: pytest 231 passed in 36.09s; mypy Success (42 files)
Python 3.11.18: pytest 231 passed in 38.15s; mypy Success (42 files)
```
Key verified numbers:
- Kinematics vs central finite differences (dt 1e-5 s, through transitions): velocity
  < 1e-5 m/s, yaw rate < 1e-5 rad/s.
- Independent check on exported positions converges at first order (0.0050 / 0.0025 /
  0.0013 m/s at 240 / 480 / 960 fps).
- Parallax H = 3 m, h = 0.12 m, d = 2 m: simulated 0.0833333 m vs analytic 0.0833333 m.
- Determinism: all 22 scenarios byte-identical on repeat. Identical manifests across processes
  with different `PYTHONHASHSEED`.
- Reference and tandem_matched: 0 off-track frames on all 7 tracks.
- Tandem minimum footprint gap at 30 fps: far 2.29 > matched 0.45 > close 0.10 m; contact 0.0.

Benchmarks (measured, `docs/benchmarks.md`): tandem at 60 fps 441 frames/s (7.4× real time);
a 30 s tandem at 60 fps in 4.5–4.7 s (spec limit 10 s); footprint distance 149 µs/pair;
progress update 119 µs; export 4.04 MB in 0.19 s; peak 9.9 MiB.

## Validation gate G2 (docs/validation-strategy.md)
| Criterion | Result |
|---|---|
| Same seed ⇒ byte-identical output | PASS (every scenario; across hash seeds) |
| Kinematic invariants hold | PASS (heading = course + β; drift None below 0.15 m/s; FD agreement; continuous curvature/speed) |
| Scenario catalogue generated | PASS (22 scenarios; property tests) |

## Defects found and fixed during Phase 2
- Offset-line speed jumped at straight/arc joints, an implicit infinite acceleration found by
  the independent FD test. Fixed with centred clothoid transitions (ADR-010).
- Observation order revealed ground-truth identity. Now shuffled per frame (seeded).
- Containment overlap depth was wrong; closed-course projection windows failed after 2 laps;
  collinear straights were reported as self-intersections; open-course ends gave false
  off-track. All fixed and covered by tests.
- The off-track excursion peaked at ~3.7 g. The ramp was lengthened (now ≤ 1.5 g).
- A clean clone with only `.[dev]` failed mypy (matplotlib missing), and render tests would have
  been skipped. `dev` now includes the `viz` extra. Re-verified from a fresh clone: all four
  checks pass with 0 skipped. A core-only install (`pip install -e .`) simulates and exports.
  `--render` exits with code 3 and a clear message.

## Outstanding
- Phases 3–14 (see `BUILD_PLAN.md`). Next: Phase 3, production camera calibration.

## Unverified / limitations
- Windows install and `scripts/check.ps1` (written, never run on Windows).
- The simulator is kinematic (no tyre/force model). Driver behaviour is parametric. Observation
  noise is idealised (Gaussian/Bernoulli). There is no image synthesis yet, so perception cannot
  be tested on it.
- Progress-tracker confidences and observation confidences are heuristic, not calibrated.
- Event thresholds (5° low drift, 90° spin, stop/move speeds) and
  `DEFAULT_MIN_SPEED_FOR_DIRECTION_MPS = 0.15` are defaults, not tuned on real data.
- Footprint overlap is geometric, not proof of physical contact.

## Technical blockers / risks
- **No real footage** with usage rights yet. All accuracy work beyond the synthetic tiers depends on it.
- **No Windows machine** and **no GPU** in the dev environment.
- **Parallax:** ~8 cm ground error for roof features in a 3 m setup. Phase 3 must deliver
  height compensation.
- GitHub repo admin actions (rename to `RacingJudge`, set the default branch to `main`, delete
  old branches) need the owner to do them on github.com.

## Architectural decisions
ADR-001…013 in `docs/architecture.md` (Phase 2 added: 009 prescribed kinematics, 010 clothoid
joins, 011 shared geometry in core, 012 separate ground truth/observations, 013 optional viz extra).

## Known bugs
- None known.

## Dependencies
Runtime: numpy 2.5.5 (BSD-3), pydantic 2.14.4 (MIT). Optional `viz`: matplotlib 3.11.2
(PSF-based) + Pillow 13.0.0 (MIT-CMU) and their permissive dependencies (`docs/licensing.md`).
Dev: pytest, ruff, mypy (MIT).

## Development spend
**$0.** No purchases, paid APIs, cloud GPUs or paid accounts.

## Next recommended task
Phase 3, steps 1–2 of `BUILD_PLAN.md`: normalised DLT homography and RANSAC with hold-out RMSE,
tested against the simulator's calibration fixtures (exact answer known).
