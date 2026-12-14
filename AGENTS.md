# AGENTS.md — permanent instructions for every coding agent

These rules apply to every session and every agent working in this repository
(Claude Code reads them through CLAUDE.md). If a task conflicts with them, stop and ask.

## 1. What we are building
**RacingJudge**: Windows-first desktop software that judges RC drift competitions from
stationary elevated cameras. It uses computer vision to get calibrated physical measurements
and deterministic mathematics to turn them into explainable scores. Python package: `rcdrift`.

Pipeline (each stage is a separate, replaceable, testable component):

```
camera -> detection -> pose -> identity tracking -> world coordinates
       -> physical measurements -> reference-line comparison -> rule engine -> results
```

The long-term scope is set out in `BUILD_PLAN.md`. Current progress is recorded in `BUILD_STATUS.md`.

## 2. Non-negotiable rules
1. **No fake functionality.** Never fake detections, hardcode measurements, generate random
   scores, fabricate benchmarks or training results, or build UI that pretends an
   unimplemented feature works. Label anything incomplete *unavailable*, *experimental*,
   *simulated* or *unverified*.
2. **No LLM judging.** Never use a general-purpose language model to watch footage or
   decide results. Judging = CV measurements + deterministic, versioned rules.
3. **Synthetic is not real.** Every frame, state, event and result carries
   `origin: DataOrigin` (`real` / `synthetic`). Never present synthetic results as real-world
   accuracy. Keep synthetic training, synthetic evaluation and real held-out evaluation
   separate.
4. **The simulator oracle must never feed production inference.** Detectors receive
   `FramePacket` images only. Production code under `rcdrift/engine/detection`,
   `tracking` and `pose_estimation` must not import `rcdrift.simulator`.
5. **Zero additional spend.** Do not buy anything, rent GPUs, enable paid APIs, create paid
   accounts or add paid dependencies without explicit written approval from the owner.
   Record current spend in `BUILD_STATUS.md` (it is $0).
6. **Licences before dependencies.** Before you add any library, model weight, dataset or
   binary, check that it can be used commercially and redistributed in a closed-source
   product. Record the result in `docs/licensing.md`. Avoid GPL/AGPL code (for example,
   Ultralytics YOLO is AGPL-3.0) unless the owner approves it.
7. **Tests are mandatory and honest.** Every mathematical function needs tests whose
   expected values are derived independently (by hand, from closed forms or from known
   triangles), not copied from the function's own output. Never report tests as passing
   unless you ran them. Never skip or weaken a failing test to get green.
8. **Missing data is not a score.** A missing measurement is `None` and produces a
   review flag. It never counts as full marks or as zero.
9. **Uncertain identity is flagged, not guessed.** If the tracker can't be sure which car is
   which, it marks that interval for review.
10. **Privacy/security.** Never commit credentials, camera passwords, customer data,
    private footage, raw datasets or model binaries (see `.gitignore`). The local backend
    binds to `127.0.0.1` by default. Never send customer video to external services.
11. **Don't overwrite unrelated user changes.** Check `git status` before you edit.

## 3. Engineering conventions
- Internal units are **SI: metres, seconds, radians**. Convert only at UI/IO boundaries
  using `rcdrift.core.units`. Field names carry units (`_m`, `_mps`, `_rad`, `_ns`, `_px`).
- Timestamps are **integer nanoseconds** from a monotonic capture clock. Never assume a
  constant frame interval; always difference real timestamps.
- Angles are wrapped to **[-pi, pi)** with `normalize_angle`. Use
  `signed_angle_difference` for comparisons and `circular_mean` for averages. Never
  average raw angles.
- **Heading** (where the body points) and **course** (where it moves) are always separate fields.
  `drift_angle = wrap(heading - course)`, and it is `None` below the minimum speed.
- Coordinate frames, sign conventions and the parallax limitation are defined in
  `docs/coordinate-system.md`. Read it before you touch geometry.
- Components exchange the typed contracts in `rcdrift.contracts`. These are frozen pydantic
  models with `extra="forbid"`, no NaN/inf, and `schema_version`. A breaking change bumps the major
  version and updates `docs/data-contracts.md`.
- Determinism: same inputs + same versions -> same outputs. No global RNG; pass seeded
  `numpy.random.Generator`s. No wall-clock reads inside computation.
- Python 3.11–3.13; code must run on Windows. Use `pathlib` and never hardcode `/` paths
  or shell-only tooling in product code.

## 4. Workflow
```
uv venv .venv && uv pip install -p .venv -e ".[dev]"   # or: python -m venv + pip
.venv/bin/ruff check .        # lint     (Windows: .venv\Scripts\ruff check .)
.venv/bin/mypy                # strict types
.venv/bin/pytest -q           # tests
.venv/bin/rcdrift smoke       # end-to-end self-check
```
`scripts/check.sh` / `scripts/check.ps1` run all four. All four must pass before a commit.

After each meaningful milestone, update `BUILD_STATUS.md` with what was done, the actual test
output, any blockers and unverified items, and the next task. Record significant design
decisions as ADRs in `docs/architecture.md`.

Do not move to a later phase until the validation gate in `BUILD_PLAN.md` for the earlier
phase is met. Don't create empty placeholder modules to make the tree look complete.

## 5. Current priority
Phase 3: production camera calibration (see `BUILD_PLAN.md`). The Phase 2 simulator
(`docs/simulator.md`) is the test oracle. Use its calibration fixtures and roof projections,
but never import `rcdrift.simulator` from `rcdrift/engine`.
