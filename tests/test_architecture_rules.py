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


def _package_of(module: str) -> str | None:
    parts = module.split(".")
    if parts[0] != "rcdrift" or len(parts) < 2:
        return None
    return parts[1] if parts[1] != "engine" or len(parts) < 3 else f"engine.{parts[2]}"


def _module_package(py: Path) -> str:
    rel = py.relative_to(SRC).with_suffix("").parts
    if len(rel) == 1:
        return rel[0]
    return rel[0] if rel[0] != "engine" or len(rel) < 3 else f"engine.{rel[1]}"


def _package_graph() -> dict[str, set[str]]:
    graph: dict[str, set[str]] = {}
    for py in SRC.rglob("*.py"):
        src = _module_package(py)
        deps = {d for n in _imports(py) if (d := _package_of(n)) and d != src}
        graph.setdefault(src, set()).update(deps)
    return graph


def test_engine_and_contracts_do_not_import_simulator() -> None:
    """The oracle is test infrastructure: only the simulator, CLI and tests may use it."""
    for pkg in ("engine", "contracts", "core"):
        for py in (SRC / pkg).rglob("*.py"):
            bad = [n for n in _imports(py) if n.startswith("rcdrift.simulator")]
            assert not bad, f"{py} imports {bad}"
    bad = [n for n in _imports(SRC / "interfaces.py") if n.startswith("rcdrift.simulator")]
    assert not bad


def test_contracts_depend_only_on_pydantic_and_stdlib() -> None:
    for py in (SRC / "contracts").rglob("*.py"):
        bad = [n for n in _imports(py) if n.startswith("rcdrift.")
               and not n.startswith("rcdrift.contracts")]
        assert not bad, f"{py.name} imports {bad}"


def test_no_package_level_import_cycles() -> None:
    graph = _package_graph()
    state: dict[str, int] = {}

    def visit(node: str, stack: list[str]) -> None:
        state[node] = 1
        for dep in graph.get(node, ()):
            if state.get(dep) == 1:
                raise AssertionError("import cycle: " + " -> ".join([*stack, node, dep]))
            if dep not in state:
                visit(dep, [*stack, node])
        state[node] = 2

    for n in sorted(graph):
        if n not in state:
            visit(n, [])


def test_no_wall_clock_or_global_rng_in_computation() -> None:
    """Determinism: no wall-clock reads or global RNG in core/engine/simulator."""
    banned_calls = {"time.time", "time.time_ns", "datetime.now", "datetime.utcnow",
                    "random.random", "np.random.seed", "numpy.random.seed",
                    "np.random.rand", "np.random.randn", "np.random.normal"}
    for pkg in ("core", "engine", "simulator"):
        for py in (SRC / pkg).rglob("*.py"):
            text = py.read_text(encoding="utf-8")
            for call in banned_calls:
                assert f"{call}(" not in text, f"{py.name} calls {call}"
            assert "import random" not in text, py.name


def test_observation_stream_contains_only_contract_types() -> None:
    from rcdrift.contracts import ObservationFrame, VehicleObservation
    from rcdrift.simulator.run import SimulationConfig, simulate

    res = simulate(SimulationConfig("tandem_similar_cars", fps=10, duration_s=2.0))
    assert res.observations
    for f in res.observations:
        assert type(f) is ObservationFrame
        assert all(type(o) is VehicleObservation for o in f.observations)
