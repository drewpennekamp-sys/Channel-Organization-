"""Write a simulation run to disk (deterministic bytes for identical inputs).

Layout (``<out>/<simulation_id>/``):
  manifest.json                      versions, seed, parameters, file hashes, origin
  track/track_map.json               TrackMap contract (public track definition)
  track/course_samples.csv           s, x, y, heading, curvature, widths
  cameras/<id>.json                  CameraProfile + exact CalibrationProfile
  cameras/calibration_fixture_<id>.json  ground points with exact/noisy pixels
  ground_truth/frames.jsonl          GroundTruthFrame per frame   (PRIVILEGED)
  ground_truth/states.csv, pairs.csv flat ground-truth tables      (PRIVILEGED)
  ground_truth/events.jsonl          ground-truth MeasurementEvents (PRIVILEGED)
  ground_truth/projections.jsonl     exact pixel projections       (PRIVILEGED)
  ground_truth/corruption_log.json   what corruption was applied   (PRIVILEGED)
  observations/observations.jsonl    ObservationFrame contracts (noisy, may be incomplete)
  observations/observations.csv
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
from pathlib import Path

import numpy as np

from rcdrift.contracts import CONTRACT_SCHEMA_VERSION
from rcdrift.simulator import SIMULATOR_VERSION
from rcdrift.simulator.camera import calibration_fixture
from rcdrift.simulator.ground_truth import DERIVED_FIELDS, PRESCRIBED_FIELDS
from rcdrift.simulator.rng import stream
from rcdrift.simulator.run import SimulationResult

ROOF_HEIGHT_M = 0.12


def _fmt(v: object) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return repr(v)
    return str(v)


def _csv(rows: list[list[object]], header: list[str]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        w.writerow([_fmt(v) for v in r])
    return buf.getvalue()


def _json(obj: object) -> str:
    return json.dumps(obj, indent=2, sort_keys=True, allow_nan=False) + "\n"


def _projection_lines(res: SimulationResult) -> list[str]:
    lines = []
    for f in res.frames:
        rec: dict[str, object] = {"frame_index": f.frame_index, "sim_time_ns": f.sim_time_ns}
        for cid, cam in res.cameras.items():
            per: dict[str, object] = {}
            for v in f.vehicles:
                c = np.array(v.footprint.corners_m)
                ground = np.column_stack((c, np.zeros(4)))
                roof = np.column_stack((c, np.full(4, ROOF_HEIGHT_M)))
                uv_g, _, vis_g = cam.project(ground)
                uv_r, _, vis_r = cam.project(roof)
                per[v.vehicle_id] = {
                    "ground_corners_px": [[round(float(a), 4) for a in p] for p in uv_g],
                    "roof_corners_px": [[round(float(a), 4) for a in p] for p in uv_r],
                    "ground_visible": [bool(x) for x in vis_g],
                    "roof_visible": [bool(x) for x in vis_r],
                }
            rec[cid] = per
        lines.append(json.dumps(rec, sort_keys=True, allow_nan=False))
    return lines


def render_files(res: SimulationResult) -> dict[str, str]:
    """All export files as relative path -> text content (manifest excluded)."""
    files: dict[str, str] = {}
    tm = res.track.to_track_map()
    files["track/track_map.json"] = tm.model_dump_json(indent=2) + "\n"
    c = res.track.course
    rows: list[list[object]] = []
    for i in range(len(c.vertices)):
        rows.append([float(c.vertex_s[i]), float(c.vertices[i, 0]), float(c.vertices[i, 1]),
                     math.atan2(float(c.vertex_tangent[i, 1]), float(c.vertex_tangent[i, 0])),
                     float(c.vertex_curvature[i]), float(c.width_left[i]),
                     float(c.width_right[i])])
    files["track/course_samples.csv"] = _csv(
        rows, ["s_m", "x_m", "y_m", "heading_rad", "curvature_1pm", "width_left_m",
               "width_right_m"])
    fps = res.config.fps
    for cid, cam in res.cameras.items():
        files[f"cameras/{cid}.json"] = _json({
            "camera_profile": json.loads(cam.profile_contract(fps).model_dump_json()),
            "calibration_profile": json.loads(cam.calibration_contract().model_dump_json()),
            "position_m": list(cam.position), "rotation_world_to_camera": [
                list(r) for r in cam.rotation], "origin": "synthetic"})
        left, right = c.boundary_polylines()
        step = max(1, len(left) // 12)
        gp = np.vstack([left[::step], right[::step]] + [np.array([g.p1, g.p2])
                                                       for g in res.track.gates])
        files[f"cameras/calibration_fixture_{cid}.json"] = _json(
            calibration_fixture(cam, gp, stream(res.config.seed, f"calibration-{cid}")))
    files["ground_truth/frames.jsonl"] = "".join(
        f.model_dump_json() + "\n" for f in res.frames)
    st_rows: list[list[object]] = []
    pair_rows: list[list[object]] = []
    for f in res.frames:
        for v in f.vehicles:
            st = v.state
            st_rows.append([
                f.frame_index, f.sim_time_ns, v.vehicle_id, v.role, st.position_m[0],
                st.position_m[1], st.heading_rad, *(st.velocity_mps or (None, None)), st.speed_mps,
                st.course_rad, st.drift_angle_rad, st.yaw_rate_radps,
                *(st.acceleration_mps2 or (None, None)), st.course_progress_m,
                v.prescribed.progress_param_m, v.prescribed.line_offset_m,
                v.prescribed.slip_rad, v.inside_track, v.boundary_clearance_m,
                "|".join(v.zones_occupied), v.moving_backward])
        for p in f.pairs:
            pair_rows.append([f.frame_index, f.sim_time_ns, p.vehicle_a, p.vehicle_b,
                              p.center_distance_m, p.footprint_distance_m,
                              p.footprint_relation, p.overlap_depth_m, p.progress_gap_m,
                              p.same_position_time_lag_s])
    files["ground_truth/states.csv"] = _csv(st_rows, [
        "frame_index", "sim_time_ns", "vehicle_id", "role", "x_m", "y_m", "heading_rad",
        "vx_mps", "vy_mps", "speed_mps", "course_rad", "drift_angle_rad", "yaw_rate_radps",
        "ax_mps2", "ay_mps2", "course_progress_m", "prescribed_progress_param_m",
        "prescribed_line_offset_m", "prescribed_slip_rad", "inside_track",
        "boundary_clearance_m", "zones_occupied", "moving_backward"])
    if pair_rows:
        files["ground_truth/pairs.csv"] = _csv(pair_rows, [
            "frame_index", "sim_time_ns", "vehicle_a", "vehicle_b", "center_distance_m",
            "footprint_distance_m", "footprint_relation", "overlap_depth_m",
            "progress_gap_m", "same_position_time_lag_s"])
    files["ground_truth/events.jsonl"] = "".join(e.model_dump_json() + "\n"
                                                 for e in res.events)
    files["ground_truth/projections.jsonl"] = "".join(
        line + "\n" for line in _projection_lines(res))
    if res.corruption_log is not None:
        files["ground_truth/corruption_log.json"] = _json(res.corruption_log.summary())
        files["observations/observations.jsonl"] = "".join(
            o.model_dump_json() + "\n" for o in res.observations)
        obs_rows: list[list[object]] = []
        for o in res.observations:
            for ob in o.observations:
                obs_rows.append([o.frame_index, o.capture_ts_ns, o.dropped_before,
                                 ob.observed_label, ob.identity_confidence,
                                 *(ob.position_m or (None, None)), ob.heading_rad,
                                 ob.length_m, ob.width_m, ob.confidence])
        files["observations/observations.csv"] = _csv(obs_rows, [
            "frame_index", "capture_ts_ns", "dropped_before", "observed_label",
            "identity_confidence", "x_m", "y_m", "heading_rad", "length_m", "width_m",
            "confidence"])
    return files


def manifest(res: SimulationResult, files: dict[str, str]) -> dict[str, object]:
    return {
        "simulation_id": res.simulation_id,
        "origin": "synthetic",
        "warning": "SYNTHETIC SIMULATION DATA - not real footage; not evidence of "
                   "real-world accuracy.",
        "simulator_version": SIMULATOR_VERSION,
        "contract_schema_version": CONTRACT_SCHEMA_VERSION,
        "time_domain": "simulation (integer ns since scenario start)",
        "scenario": {"id": res.scenario.scenario_id, "kind": res.scenario.kind,
                     "description": res.scenario.description,
                     "expected": res.scenario.expected,
                     "parameters": res.plan.parameters},
        "track": {"id": res.track.track_id, "name": res.track.spec.name,
                  "closed": res.track.spec.closed, "length_m": res.track.geometry.length},
        "seed": res.config.seed, "fps": res.config.fps,
        "duration_s": (res.frames[-1].sim_time_ns / 1e9) if res.frames else 0.0,
        "frame_count": len(res.frames),
        "vehicles": [{"vehicle_id": v.vehicle_id, "role": v.role,
                      "length_m": v.geometry.length_m, "width_m": v.geometry.width_m,
                      "wheelbase_m": v.geometry.wheelbase_m,
                      "livery_id": v.appearance.livery_id} for v in res.plan.vehicles],
        "prescribed_fields": list(PRESCRIBED_FIELDS),
        "derived_fields": list(DERIVED_FIELDS),
        "corruption": json.loads(res.corruption_config.model_dump_json()),
        "corruption_techniques": res.corruption_config.techniques(),
        "feasibility": {
            "min_metric_factor": res.feasibility.min_metric_factor,
            "max_speed_mps": res.feasibility.max_speed_mps,
            "max_abs_yaw_rate_radps": res.feasibility.max_abs_yaw_rate_radps,
            "max_acceleration_mps2": res.feasibility.max_acceleration_mps2,
            "max_abs_slip_deg": res.feasibility.max_abs_slip_deg,
            "max_abs_slip_rate_degps": res.feasibility.max_abs_slip_rate_degps,
            "enforced": "only min_metric_factor > 0.05 (driven line must not fold); "
                        "other values are reported, not limited"},
        "event_count": len(res.events),
        "files_sha256": {p: hashlib.sha256(t.encode()).hexdigest()
                         for p, t in sorted(files.items())},
    }


def write_run(res: SimulationResult, out_dir: Path) -> Path:
    files = render_files(res)
    root = Path(out_dir) / res.simulation_id
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
    (root / "manifest.json").write_text(_json(manifest(res, files)), encoding="utf-8",
                                        newline="\n")
    return root
