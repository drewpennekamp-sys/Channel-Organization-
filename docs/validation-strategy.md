# Validation strategy

The product is only as credible as its measured accuracy. Every claim needs a dataset, a
metric, a measured value, hardware details and a date. Nothing is assumed.

## 1. Evidence tiers (always labelled)
| Tier | Data | What it can show | What it can NOT show |
|---|---|---|---|
| T0 Unit | Hand-derived cases | The maths is correct | Anything about video |
| T1 Synthetic-math | Simulator ground truth (no images) | Scoring/tracking logic is correct under known inputs | Perception accuracy |
| T2 Synthetic-image | Rendered frames + exact ground truth | Pipeline works end-to-end; relative comparisons | Real-world accuracy |
| T3 Real-instrumented | Real footage with independent ground truth (markers, surveyed points) | Real measurement accuracy | Judging agreement |
| T4 Real-judged | Real events judged by experienced human judges | Agreement with judges | Universal correctness |

Reports must state the tier. A T1/T2 result is never described as real-world accuracy.

## 2. Ground truth for real footage (zero cost)
- **Static points:** tape-measured distances between floor marks, used as calibration
  hold-out points. Hold-out points are never used to fit.
- **Moving cars:** temporary printed ArUco/AprilTag markers on the car **at a known height**.
  Marker pose gives position/heading to compare with marker-less detection. Markers are a
  validation aid only. The product must not require them.
- **Timing/latency:** an on-screen or LED event with a known timestamp captured by the camera,
  compared with the emission time on the same monotonic clock.

## 3. Dataset hygiene
- Split by **track, vehicle and recording session**, never by random frame. Adjacent frames
  are near-duplicates and leak across splits.
- Keep held-out real test sets frozen and versioned. Never train or tune thresholds on them.
- Record the source licence and consent for every real clip (`licensing.md`). Publicly viewable
  videos are not automatically licensed for training.

## 4. Metrics (reported per tier with n, mean, p50, p95, max)
| Area | Metric |
|---|---|
| Calibration | hold-out ground-plane RMSE and p95 (m); reprojection RMSE (px) |
| Detection | precision, recall, AP at fixed IoU (oriented), per lighting/camera condition |
| Pose | position error (m), heading error (deg), 180° flip rate |
| Tracking | identity switches (target: **0 unreviewed**), coverage %, occlusion recovery time |
| Measurement | drift angle error (deg), course-progress error (m), footprint-gap error (m) |
| Performance | sustained FPS, per-stage and end-to-end latency p50/p95, dropped frames, with CPU/GPU model |
| Judging | per-criterion agreement with judges (ICC or Lin's concordance), Kendall's tau on rankings, battle-winner agreement (Cohen's kappa), disagreement case review |

## 5. Initial engineering targets (targets, NOT achievements)
30 FPS minimum / 60 FPS optimised; < 300 ms end-to-end latency initially, < 150 ms optimised;
< 3 cm p95 position error; < 8° heading error initially; provisional results < 2 s after a run.
Targets are evaluated only on T3/T4 data on named hardware. If a target is missed, report the
measured value.

## 6. Phase validation gates
| Gate | Required evidence before moving on |
|---|---|
| G1 Foundation | unit tests, lint, strict types, smoke all pass (T0) |
| G2 Simulator | determinism test (same seed means byte-identical output); kinematic invariants hold; scenario catalogue generated (T1) |
| G3 Calibration | synthetic: recovers known homography < 1 mm; real: hold-out RMSE reported on at least one real setup (T3) |
| G4 Track map | operator-editable map saved/loaded; auto-map IoU vs hand-labelled map reported |
| G5 Reference line | generated line satisfies the track constraints; expert-run alignment tested on synthetic runs |
| G6 Perception | T2 and T3 detection/pose/tracking metrics reported; parallax compensation measured |
| G7 Measurement | drift-angle and proximity errors on T3 data reported |
| G8/G9 Scoring | every deduction traceable; T4 agreement study design approved before any accuracy claim |
| G10 Real-time | FPS/latency measured on named Windows hardware |
| G12 | independent judge comparison on real events before private beta |
