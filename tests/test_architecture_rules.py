"""Static architecture rules that must hold as the codebase grows."""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "rcdrift"

# Production perception must never see simulator ground truth.
ORACLE_FORBIDDEN = ["engine/detection", "engine/pose_estimation", "engine/tracking"]


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_perception_does_not_import_simulator() -> None:
    offenders = []
    for rel in ORACLE_FORBIDDEN:
        for py in (SRC / rel).rglob("*.py") if (SRC / rel).exists() else []:
            if any(n == "rcdrift.simulator" or n.startswith("rcdrift.simulator.")
                   for n in _imports(py)):
                offenders.append(str(py))
    assert not offenders, f"perception code imports the simulator oracle: {offenders}"


def test_core_is_pure() -> None:
    """core/ is dependency-free maths: no I/O frameworks, no contracts, no simulator."""
    banned = ("rcdrift.contracts", "rcdrift.simulator", "rcdrift.engine", "pydantic")
    for py in (SRC / "core").rglob("*.py"):
        bad = [n for n in _imports(py) if n.startswith(banned)]
        assert not bad, f"{py.name} imports {bad}"
