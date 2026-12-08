"""Exploratory MetaDrive steering-response characterization for R1.5.

This diagnostic is deliberately separate from the steering-sign gate and from
formal SOTA-R1. It measures the response to a fixed, symmetric set of steering
inputs on one fixed exploratory seed. It does not tune controller gains or
change any acceptance threshold.
"""
from __future__ import annotations
import argparse
import json
import math
import statistics
from pathlib import Path

import numpy as np
from metadrive import MetaDriveEnv
from metadrive.component.pgblock.first_block import FirstPGBlock

AMPLITUDES = (0.08, 0.16, 0.24)
SEED = 59103
STEPS = 48
WARMUP = 8
LONGITUDINAL = 0.2


def run_probe(steering: float) -> dict:
    env = MetaDriveEnv({
        "use_render": False, "map": "SSSSSSSS",
        "spawn_lane_index": 1,
        "spawn_lane_contract": "central_of_three", "traffic_density": 0.0,
        "start_seed": SEED, "num_scenarios": 1,
        "random_spawn_lane_index": False,
        "agent_configs": {"default_agent": {"spawn_lane_index": (FirstPGBlock.NODE_1, FirstPGBlock.NODE_2, 1)}},
        "horizon": STEPS + WARMUP + 20, "out_of_road_done": True,
    })
    trace = []
    lane_ids = []
    terminated_at = None
    try:
        env.reset(seed=SEED)
        vehicle = env.vehicle
        reference_lane = vehicle.lane
        reference_lane_id = tuple(reference_lane.index)
        reference_lanes = list(getattr(getattr(vehicle, "navigation", None), "current_ref_lanes", []) or [])
        try:
            initial_lane_index = reference_lanes.index(reference_lane)
        except ValueError:
            initial_lane_index = None
        if initial_lane_index != 1 or len(reference_lanes) != 3:
            raise RuntimeError(
                f"central-lane spawn contract failed: index={initial_lane_index}, "
                f"reference_lane_count={len(reference_lanes)}, lane_id={reference_lane_id}"
            )
        initial_s, initial_l = reference_lane.local_coordinates(vehicle.position)
        initial_lane_heading = float(reference_lane.heading_theta_at(float(initial_s)))
        initial_vehicle_heading = float(vehicle.heading_theta)
        initial_heading_error = (initial_vehicle_heading - initial_lane_heading + math.pi) % (2 * math.pi) - math.pi
        for _ in range(WARMUP):
            _, _, terminated, truncated, _ = env.step(
                np.asarray([0.0, LONGITUDINAL], dtype=np.float32)
            )
            if terminated or truncated:
                return {"status": "terminated_during_warmup", "steering": steering,
                        "samples": trace, "reference_lane_id": reference_lane_id}
        vehicle = env.vehicle
        _, baseline_l = reference_lane.local_coordinates(vehicle.position)
        for step in range(1, STEPS + 1):
            _, _, terminated, truncated, info = env.step(
                np.asarray([steering, LONGITUDINAL], dtype=np.float32)
            )
            vehicle = env.vehicle
            lane_id = tuple(vehicle.lane.index)
            lane_ids.append(lane_id)
            longitudinal_s, lateral = reference_lane.local_coordinates(vehicle.position)
            speed = float(vehicle.speed)
            heading = float(vehicle.heading_theta)
            lane_heading = float(reference_lane.heading_theta_at(float(longitudinal_s)))
            heading_error = (heading - lane_heading + math.pi) % (2 * math.pi) - math.pi
            trace.append({
                "step": step,
                "lateral_delta_from_reference_lane_m": float(lateral - baseline_l),
                "longitudinal_progress_from_reference_lane_m": float(longitudinal_s - initial_s),
                "speed_mps": speed,
                "heading_theta_rad": heading,
                "reference_lane_heading_theta_rad": lane_heading,
                "heading_error_to_reference_lane_rad": heading_error,
                "lane_id": list(lane_id),
                "terminated": bool(terminated),
                "truncated": bool(truncated),
                "out_of_road": bool(info.get("out_of_road", False)),
                "crash": bool(info.get("crash", False)),
            })
            if terminated or truncated:
                terminated_at = step
                break
        deltas = [x["lateral_delta_from_reference_lane_m"] for x in trace]
        speeds = [x["speed_mps"] for x in trace]
        return {
            "status": "measured" if len(trace) == STEPS else "episode_ended_early",
            "steering": steering,
            "samples": trace,
            "sample_count": len(trace),
            "reference_lane_id": list(reference_lane_id),
            "initial_lane_index_in_route": initial_lane_index,
            "reference_lane_count_in_route": len(reference_lanes),
            "adjacent_lane_indices": {
                "left": initial_lane_index - 1 if initial_lane_index is not None and initial_lane_index > 0 else None,
                "right": initial_lane_index + 1 if initial_lane_index is not None and initial_lane_index + 1 < len(reference_lanes) else None,
            },
            "initial_lateral_coordinate_m": float(initial_l),
            "initial_reference_lane_heading_theta_rad": initial_lane_heading,
            "initial_vehicle_heading_theta_rad": initial_vehicle_heading,
            "initial_heading_error_to_reference_lane_rad": initial_heading_error,
            "heading_error_final_rad": trace[-1]["heading_error_to_reference_lane_rad"] if trace else None,
            "heading_error_min_rad": min(x["heading_error_to_reference_lane_rad"] for x in trace) if trace else None,
            "heading_error_max_rad": max(x["heading_error_to_reference_lane_rad"] for x in trace) if trace else None,
            "observed_lane_ids": [list(x) for x in lane_ids],
            "lane_identity_change_count": sum(a != b for a, b in zip(lane_ids, lane_ids[1:])),
            "terminated_at_step": terminated_at,
            "lateral_delta_median": statistics.median(deltas) if deltas else None,
            "lateral_delta_min": min(deltas) if deltas else None,
            "lateral_delta_max": max(deltas) if deltas else None,
            "lateral_delta_final": deltas[-1] if deltas else None,
            "speed_median_mps": statistics.median(speeds) if speeds else None,
            "speed_final_mps": speeds[-1] if speeds else None,
            "collision_any": any(x["crash"] for x in trace),
            "out_of_road_any": any(x["out_of_road"] for x in trace),
        }
    finally:
        env.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", type=Path,
                        default=Path("reports/r1_5_steering_response_diagnostic.json"))
    args = parser.parse_args()
    if not args.execute:
        parser.error("refusing to run without explicit --execute")
    probes = []
    for magnitude in AMPLITUDES:
        probes.append(run_probe(+magnitude))
        probes.append(run_probe(-magnitude))
    report = {
        "schema": "r1_studio_steering_response_central_lane_diagnostic_v1",
        "classification": "exploratory_diagnostic_not_acceptance",
        "simulator": "MetaDrive 0.4.3",
        "map": "SSSSSSSS",
        "traffic_density": 0.0,
        "seed": SEED,
        "warmup_steps": WARMUP,
        "steps_per_probe": STEPS,
        "longitudinal_input": LONGITUDINAL,
        "steering_amplitudes_symmetric": list(AMPLITUDES),
        "probe_order": ["+0.08", "-0.08", "+0.16", "-0.16", "+0.24", "-0.24"],
        "calibration_reference": {
            "run_id": 47997007271,
            "artifact_id": 16140070343,
            "steering_sign": 1,
            "status": "calibrated",
        },
        "probes": probes,
        "interpretation_limits": [
            "constant-input actuator response only; not LC-3 controller performance",
            "no steering gain tuning or acceptance threshold change",
            "all early terminations, collisions and off-road outcomes are retained",
            "not a safety certification or formal SOTA-R1 result",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if len(probes) != 6 or any(not p.get("samples") for p in probes):
        raise SystemExit("diagnostic incomplete; preserve receipt and investigate")


if __name__ == "__main__":
    main()
