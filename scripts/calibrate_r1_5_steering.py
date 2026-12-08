"""Versioned paired low-speed steering-sign calibration for MetaDrive 0.4.3.

Protocol v2 extends the observation window to 48 samples while preserving the
same exploratory seed, symmetric +/-0.08 steering inputs, warmup, throttle,
lane identity checks and 0.05 m acceptance threshold used by v1. The v1
24-sample failure remains immutable evidence; v2 is a separately reported
diagnostic, not a retroactive pass of v1.
"""
from __future__ import annotations
import argparse
import json
import statistics
from pathlib import Path

import numpy as np
from metadrive import MetaDriveEnv
from studio.lane_change_calibration import infer_steering_sign


def probe(seed: int, steering: float, steps: int):
    env = MetaDriveEnv({
        "use_render": False, "map": "S", "traffic_density": 0.0,
        "start_seed": seed, "num_scenarios": 1, "horizon": steps + 20,
        "out_of_road_done": True,
    })
    samples = []
    try:
        env.reset(seed=seed)
        vehicle = env.vehicle
        lane = vehicle.lane
        initial_s, initial_l = lane.local_coordinates(vehicle.position)
        lane_id = tuple(lane.index)
        for _ in range(8):
            env.step(np.asarray([0.0, 0.2], dtype=np.float32))
        vehicle = env.vehicle
        lane = vehicle.lane
        if tuple(lane.index) != lane_id:
            raise RuntimeError("lane identity changed during neutral warmup")
        _, baseline = lane.local_coordinates(vehicle.position)
        for _ in range(steps):
            _, _, terminated, truncated, _ = env.step(
                np.asarray([steering, 0.2], dtype=np.float32)
            )
            vehicle = env.vehicle
            if tuple(vehicle.lane.index) != lane_id:
                raise RuntimeError("lane identity changed during steering probe")
            _, lateral = lane.local_coordinates(vehicle.position)
            samples.append(float(lateral - baseline))
            if terminated or truncated:
                raise RuntimeError("probe episode terminated before full sample budget")
        return {
            "status": "measured", "seed": seed, "steering": steering,
            "lateral_delta_m": statistics.median(samples),
            "lateral_trace_m": samples,
            "samples": len(samples),
            "initial_longitudinal_m": float(initial_s),
            "initial_lateral_m": float(initial_l),
        }
    finally:
        env.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true",
                        help="explicitly run isolated MetaDrive calibration")
    parser.add_argument("--seed", type=int, default=59101,
                        help="fixed R1.5 exploratory seed; never a formal SOTA seed")
    parser.add_argument("--steps", type=int, default=48,
                        help="v2 fixed observation window; do not tune per run")
    parser.add_argument("--output", type=Path,
                        default=Path("reports/r1_5_steering_calibration_v2.json"))
    args = parser.parse_args()
    if not args.execute:
        parser.error("refusing to run without explicit --execute")
    if args.steps != 48:
        parser.error("calibration protocol v2 requires exactly 48 probe steps")

    positive = probe(args.seed, +0.08, args.steps)
    negative = probe(args.seed, -0.08, args.steps)
    result = infer_steering_sign(
        positive["lateral_delta_m"], negative["lateral_delta_m"]
    )
    report = {
        "schema": "r1_studio_steering_calibration_v2",
        "protocol": {
            "steps_per_direction": 48,
            "warmup_steps": 8,
            "steering_inputs": [+0.08, -0.08],
            "longitudinal_input": 0.2,
            "minimum_abs_median_lateral_displacement_m": 0.05,
            "seed": args.seed,
        },
        "supersedes_v1": False,
        "prior_v1_receipt": {
            "run_id": 47985273418,
            "result": "inconclusive",
            "reason": "probe_displacement_below_minimum",
        },
        "simulator": "MetaDrive 0.4.3",
        "map": "S",
        "traffic_density": 0.0,
        "seed": args.seed,
        "positive_probe": positive,
        "negative_probe": negative,
        "calibration": result,
        "limitations": [
            "separate exploratory diagnostic; does not retroactively pass v1",
            "not a lane-change performance or safety evaluation",
            "LC-3 remains disconnected unless a separate integration gate passes",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if result["status"] != "calibrated":
        raise SystemExit("steering sign inconclusive; LC-3 execution remains disabled")


if __name__ == "__main__":
    main()
