"""Run a scenario: ground truth, events, corrupted observations and camera fixtures."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from rcdrift.contracts import MeasurementEvent, ObservationFrame
from rcdrift.simulator.camera import PinholeCamera, auto_cameras
from rcdrift.simulator.events import extract_events
from rcdrift.simulator.ground_truth import FeasibilityReport, GroundTruthFrame, build_frames
from rcdrift.simulator.observations import CorruptionConfig, CorruptionLog, corrupt
from rcdrift.simulator.scenarios import ScenarioDefinition, ScenarioPlan, get_scenario
from rcdrift.simulator.tracks import SimTrack, get_track

MAX_FRAMES = 200_000
MIN_METRIC_FACTOR = 0.05


class SimulationError(ValueError):
    pass


@dataclass(frozen=True)
class SimulationConfig:
    scenario_id: str
    track_id: str | None = None  # None -> the scenario's default track
    seed: int = 0
    fps: float = 60.0
    duration_s: float | None = None  # None -> the scenario's natural duration
    corruption: CorruptionConfig | None = None  # None -> the scenario's corruption
    include_observations: bool = True

    def validate(self) -> None:
        if not (math.isfinite(self.fps) and 0 < self.fps <= 1000):
            raise SimulationError(f"fps must be in (0, 1000], got {self.fps}")
        if self.duration_s is not None and not (0 < self.duration_s <= 600):
            raise SimulationError("duration must be in (0, 600] seconds")
        if not isinstance(self.seed, int) or self.seed < 0:
            raise SimulationError("seed must be a non-negative integer")


@dataclass
class SimulationResult:
    config: SimulationConfig
    simulation_id: str
    scenario: ScenarioDefinition
    plan: ScenarioPlan
    track: SimTrack
    frames: list[GroundTruthFrame]
    events: list[MeasurementEvent]
    observations: list[ObservationFrame]
    corruption_config: CorruptionConfig
    corruption_log: CorruptionLog | None
    cameras: dict[str, PinholeCamera]
    feasibility: FeasibilityReport
    notes: list[str] = field(default_factory=list)


def frame_times_ns(fps: float, duration_s: float) -> list[int]:
    """Exact integer-ns simulation timestamps: round(i * 1e9 / fps)."""
    n = math.floor(duration_s * fps + 1e-9) + 1
    if n > MAX_FRAMES:
        raise SimulationError(f"{n} frames exceeds the limit of {MAX_FRAMES}")
    return [round(i * 1e9 / fps) for i in range(n)]


def simulate(config: SimulationConfig) -> SimulationResult:
    config.validate()
    scenario = get_scenario(config.scenario_id)
    track_id = config.track_id or scenario.default_track
    track = get_track(track_id, seed=config.seed)
    plan = scenario.build(track, config.seed)
    duration = config.duration_s or plan.duration_s
    times = frame_times_ns(config.fps, duration)
    sim_id = f"{scenario.scenario_id}.{track.track_id}.seed{config.seed}.fps{config.fps:g}"
    frames, feas = build_frames(sim_id, scenario.scenario_id, track, list(plan.vehicles), times)
    if feas.min_metric_factor <= MIN_METRIC_FACTOR:
        raise SimulationError("the prescribed line folds over itself (offset exceeds the "
                              f"turn radius; min 1-kn = {feas.min_metric_factor:.3f})")
    events = extract_events(sim_id, track, frames)
    corr = config.corruption or plan.corruption
    observations: list[ObservationFrame] = []
    log: CorruptionLog | None = None
    if config.include_observations:
        observations, log = corrupt(frames, list(plan.vehicles), corr, config.seed)
    cams = auto_cameras(track.course.bounding_box())
    return SimulationResult(config, sim_id, scenario, plan, track, frames, events,
                            observations, corr, log, cams, feas)
