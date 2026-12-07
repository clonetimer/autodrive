"""Run paired low-speed steering-sign probes in MetaDrive 0.4.3.

Requires an isolated MetaDrive environment with matching assets. This script
must be explicitly invoked with --execute; it never touches formal SOTA seeds.
"""
from __future__ import annotations
import argparse,json,statistics
from pathlib import Path
import numpy as np

from metadrive import MetaDriveEnv
from studio.lane_change_calibration import infer_steering_sign

def probe(seed,steering,steps=24):
    env=MetaDriveEnv({"use_render":False,"map":"S","traffic_density":0.0,
                      "start_seed":seed,"num_scenarios":1,"horizon":steps+20,
                      "out_of_road_done":True})
    samples=[]
    try:
        env.reset(seed=seed)
        vehicle=env.vehicle
        lane=vehicle.lane
        initial_s,initial_l=lane.local_coordinates(vehicle.position)
        lane_id=tuple(lane.index)
        for _ in range(8):
            env.step(np.asarray([0.0,0.2],dtype=np.float32))
        vehicle=env.vehicle
        lane=vehicle.lane
        if tuple(lane.index)!=lane_id:
            raise RuntimeError("lane identity changed during neutral warmup")
        _,baseline=lane.local_coordinates(vehicle.position)
        for _ in range(steps):
            _,_,terminated,truncated,info=env.step(np.asarray([steering,0.2],dtype=np.float32))
            vehicle=env.vehicle
            if tuple(vehicle.lane.index)!=lane_id:
                raise RuntimeError("lane identity changed during steering probe")
            _,lateral=lane.local_coordinates(vehicle.position)
            samples.append(float(lateral-baseline))
            if terminated or truncated:
                raise RuntimeError("probe episode terminated before full sample budget")
        return {"status":"measured","seed":seed,"steering":steering,
                "lateral_delta_m":statistics.median(samples),
                "samples":len(samples),"initial_longitudinal_m":float(initial_s),
                "initial_lateral_m":float(initial_l)}
    finally:
        env.close()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--execute",action="store_true",help="explicitly run isolated MetaDrive calibration")
    parser.add_argument("--seed",type=int,default=59101,help="R1.5 exploratory seed only")
    parser.add_argument("--output",type=Path,default=Path("reports/r1_5_steering_calibration.json"))
    args=parser.parse_args()
    if not args.execute:
        parser.error("refusing to run without explicit --execute")
    positive=probe(args.seed,+0.08)
    negative=probe(args.seed,-0.08)
    result=infer_steering_sign(positive["lateral_delta_m"],negative["lateral_delta_m"])
    report={"schema":"r1_studio_steering_calibration_v1",
            "simulator":"MetaDrive 0.4.3","map":"S","traffic_density":0.0,
            "seed":args.seed,"positive_probe":positive,"negative_probe":negative,
            "calibration":result,
            "limitations":["exploratory isolated simulator probe only",
                           "not a lane-change performance or safety evaluation"]}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))
    if result["status"]!="calibrated":
        raise SystemExit("steering sign inconclusive; LC-3 execution remains disabled")

if __name__=="__main__":main()
