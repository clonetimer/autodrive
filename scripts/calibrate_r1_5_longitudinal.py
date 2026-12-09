"""Isolated exploratory longitudinal calibration, not safety acceptance."""
import argparse
import json
import math
from pathlib import Path
import numpy as np
from metadrive import MetaDriveEnv
from metadrive.component.pgblock.first_block import FirstPGBlock

SEED = 59104
PEDALS = (0.4, 0.0, -0.1, -0.25, -0.5)

def probe(pedal):
    env = MetaDriveEnv(dict(use_render=False, map="SSSSSSSS", traffic_density=0.0,
        start_seed=SEED, num_scenarios=1, random_spawn_lane_index=False,
        agent_configs={"default_agent":{"spawn_lane_index":(FirstPGBlock.NODE_1,FirstPGBlock.NODE_2,1)}},
        horizon=120, physics_world_step_size=0.02, decision_repeat=5))
    rows = []
    try:
        env.reset(seed=SEED)
        for _ in range(40):
            _, _, done, truncated, _ = env.step(np.array([0., 0.6], dtype=np.float32))
            if done or truncated:
                raise RuntimeError("warmup ended early")
        dt = float(env.config["physics_world_step_size"] * env.config["decision_repeat"])
        prev = float(env.vehicle.speed_km_h) / 3.6
        initial = prev
        for step in range(1, 21):
            _, _, done, truncated, info = env.step(np.array([0., pedal], dtype=np.float32))
            speed = float(env.vehicle.speed_km_h) / 3.6
            rows.append(dict(step=step, speed_mps=speed, acceleration_mps2=(speed-prev)/dt,
                collision=bool(info.get("crash",False)), offroad=bool(info.get("out_of_road",False)),
                terminated=bool(done), truncated=bool(truncated)))
            prev = speed
            if done or truncated:
                break
        return dict(pedal=pedal, dt=dt, initial_speed_mps=initial, samples=rows)
    finally:
        env.close()

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--execute", action="store_true")
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    if not args.execute:
        p.error("explicit --execute required")
    probes = [probe(pedal) for pedal in PEDALS]
    report = dict(schema="r1_5_longitudinal_calibration_v1", seed=SEED, probes=probes)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    print(json.dumps(report, indent=2))
    assert all(len(x["samples"]) == 20 and x["initial_speed_mps"] > 1 for x in probes)
    assert all(not r["collision"] and not r["offroad"] for x in probes for r in x["samples"])
    assert max(x["initial_speed_mps"] for x in probes)-min(x["initial_speed_mps"] for x in probes) < 0.1
    assert probes[3]["samples"][-1]["speed_mps"] < probes[1]["samples"][-1]["speed_mps"]

if __name__ == "__main__":
    main()
