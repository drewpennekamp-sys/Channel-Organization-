# Build status

_Last updated: 2026-12-14 — Phase 1 (foundation) milestone._

## Overall
**Phase 1: PASS on Linux; not verified on Windows.** No vision, tracking, scoring, UI or
real-footage functionality exists yet.

## Environment used
Ubuntu 24.04 cloud container (x86_64, 4 vCPU, 15 GiB RAM, **no GPU**), Python 3.12.3 in
`.venv` (system 3.13 also present), Node 22.23.5 / npm 10.9.9 (unused so far), git 2.43, uv 0.11.32.
This is **not** the customer target (Windows 10/11).

## Completed (verified)
- Repository reset to a fresh history. Package `rcdrift` (src layout, hatchling, editable install).
- `rcdrift.core`: units, angle wrapping/differences/circular mean, `Vec2`, distance,
  polyline projection (progress + signed offset), footprint corners, timestamp-based
  velocity (non-uniform central differences), yaw rate, course and drift angle with
  low-speed `None`.
- `rcdrift.contracts` (schema 0.1.0): all 17 required contracts plus supporting types, with
  validation of invariants (see `docs/data-contracts.md`).
- CLI smoke test `rcdrift smoke` (8 checks against hand-derived values).
- Architecture rule tests: perception cannot import the simulator; core stays pure.
- Docs: AGENTS/CLAUDE, README, BUILD_PLAN, architecture (8 ADRs), coordinate system
  (including parallax analysis), data contracts, validation strategy, licensing register,
  simulator spec.

## Test results (actually executed, 2026-12-14, Linux)
```
pytest -q            -> 62 passed in 0.35s
ruff check .         -> All checks passed!
mypy (strict)        -> Success: no issues found in 17 source files
rcdrift smoke        -> 8/8 PASS, "smoke: OK"
```

## In progress
- Nothing.

## Outstanding
- Phases 2–14 (see `BUILD_PLAN.md`). Next: Phase 2 simulator.

## Unverified
- Windows install and `scripts/check.ps1` (written, never run on Windows).
- Python 3.11 and 3.13 compatibility (declared, only 3.12 tested).
- `DEFAULT_MIN_SPEED_FOR_DIRECTION_MPS = 0.15` is a placeholder, not tuned on real data.

## Technical blockers / risks
- **No real footage** with usage rights yet. All accuracy work beyond T1/T2 depends on it.
- **No Windows machine** in the dev environment.
- **No GPU** here. Model training (Phase 6) must fit CPU, or use the owner's own hardware.
- **Parallax:** ground-plane homography on roof features gives ~8 cm error in a typical
  3 m-high setup (`docs/coordinate-system.md`). Height compensation is mandatory for the 3 cm target.
- GitHub repo admin actions (rename to `RacingJudge`, set default branch, delete old branches)
  could not be done from this environment and need the owner to do them on github.com.

## Architectural decisions
ADR-001…008 in `docs/architecture.md` (measurement+rules, src package, pydantic contracts,
SI/ns/[-pi,pi) conventions, explicit height compensation, minimal deps, Python 3.12 baseline,
AGENTS.md canonical).

## Known bugs
- None known.

## Dependencies
Runtime: numpy 2.5.5 (BSD-3), pydantic 2.14.4 (MIT). Dev: pytest 9.2.0, ruff 0.17.7,
mypy 2.4.1 (all MIT). Licences in `docs/licensing.md`.

## Development spend
**$0.** No purchases, paid APIs, cloud GPUs or paid accounts.

## Next recommended task
Phase 2, steps 1–2 of `BUILD_PLAN.md`: seeded RNG + determinism harness, and exact
oriented-rectangle distance in `core/geometry`. Then the track generator.
