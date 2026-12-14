# CLAUDE.md

The canonical project rules live in AGENTS.md (shared with other coding agents):

@AGENTS.md

## Claude-specific notes
- Read `BUILD_STATUS.md` first in every session; it is the source of truth for what works.
- Before you start on a phase, read its section of `BUILD_PLAN.md` and the docs it references.
- Report results with evidence: paste the real pytest/ruff/mypy summary lines and classify
  milestone outcomes as PASS / PARTIAL / BLOCKED.
- The development container may be Linux even though the product is Windows-first. Say
  explicitly when something has only been verified on Linux.
