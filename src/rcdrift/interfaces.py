"""Integration interfaces for independently developed algorithms.

These are typing Protocols only - deliberately no implementations here. A reference
trajectory optimiser, an expert-run learner or a solo/tandem scoring engine can be
written against these signatures and tested with simulator output, without depending on
the simulator itself. See docs/integration-interfaces.md.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

import numpy as np

from rcdrift.contracts import (
    MeasurementEvent,
    ObservationFrame,
    ReferenceTrajectory,
    RuleProfile,
    ScoreSnapshot,
    TrackMap,
    VehicleTrack,
)
from rcdrift.core.course import Course


class ReferenceTrajectoryGenerator(Protocol):
    """Proposes a reference ("ideal") trajectory. Output must be operator-approved and
    locked before it is used for judging."""

    def generate(self, track: TrackMap, course: Course,
                 expert_runs: Sequence[VehicleTrack] = ()) -> ReferenceTrajectory: ...


class IncrementalMeasurement(Protocol):
    """Consumes observation frames in timestamp order and emits factual events."""

    def on_frame(self, frame: ObservationFrame) -> Sequence[MeasurementEvent]: ...

    def finish(self) -> Sequence[MeasurementEvent]: ...


class SoloRunScorer(Protocol):
    def score(self, run_id: str, track: TrackMap, reference: ReferenceTrajectory,
              rules: RuleProfile, vehicle: VehicleTrack,
              events: Sequence[MeasurementEvent]) -> ScoreSnapshot: ...


class TandemBattleScorer(Protocol):
    def score(self, run_id: str, track: TrackMap, reference: ReferenceTrajectory,
              rules: RuleProfile, lead: VehicleTrack, chase: VehicleTrack,
              events: Sequence[MeasurementEvent]) -> tuple[ScoreSnapshot, ScoreSnapshot]: ...


def course_from_track_map(track: TrackMap) -> Course:
    """Build the shared ``Course`` geometry from a TrackMap's centreline and widths."""
    if track.centerline is None:
        raise ValueError("track map has no centreline")
    pts = np.array(track.centerline, dtype=np.float64)
    n = len(pts)
    default = (track.nominal_width_m or 1.0) / 2.0
    wl = np.array(track.centerline_width_left_m or [default] * n)
    wr = np.array(track.centerline_width_right_m or [default] * n)
    return Course(pts, track.centerline_closed, wl, wr)
