"""Predeclared MetaDrive scene/seed discovery for Stage-B directional maneuvers.

Runs baseline-only exploratory episodes and records every seed. It does not
force LC-2 decisions or apply LC-3 steering. A discovered candidate seed is
only a scenario-design lead and must be replayed with paired controls.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path

from contract import custom_request, write, check_source, check_models, require
from scene_record import SCENE_FILE
from smoke_lc3_pre_step import run_one

SCENARIOS=(
    {"scene":"dense_progress","traffic_density":0.28,"target_speed":10.0},
    {"scene":"ramp_merge","traffic_density":0.08,"target_speed":9.0},
    {"scene":"intersection_yield","traffic_density":0.08,"target_speed":8.5},
)
SEEDS=(58003,58004,58005,58006,58007,58008)
MAX_STEPS=300


def analyze_episode(scene_data):
    episodes=scene_data.get("episodes")
    require(isinstance(episodes,list) and len(episodes)==1,"expected one discovery episode")
    frames=episodes[0].get("frames")
    require(isinstance(frames,list) and frames,"discovery episode has no frames")
    result={
        "frames":len(frames),
        "measured_frames":0,
        "left_candidate_frames":0,
        "right_candidate_frames":0,
        "left_eligible_frames":0,
        "right_eligible_frames":0,
        "left_keep_reasons":{},
        "right_keep_reasons":{},
        "first_left_eligible_step":None,
        "first_right_eligible_step":None,
        "lc3_applied_steps":0,
        "collisions":sum(bool(f.get("collision")) for f in frames),
        "out_of_road":sum(bool(f.get("out_of_road")) for f in frames),
    }
    for frame in frames:
        obs=frame.get("lane_change_observation_v5") or {}
        decision=frame.get("lane_change_decision_lc2") or {}
        if obs.get("status")!="measured":
            continue
        result["measured_frames"]+=1
        candidates=decision.get("candidates") or {}
        for side in ("left","right"):
            item=candidates.get(side) or {}
            if item.get("eligible") is True:
                result[side+"_eligible_frames"]+=1
                key="first_"+side+"_eligible_step"
                if result[key] is None:
                    result[key]=frame.get("step")
            elif item:
                for reason in item.get("reason_codes",[]):
                    result[side+"_keep_reasons"][reason]=result[side+"_keep_reasons"].get(reason,0)+1
            observation_side=obs.get(side) or {}
            if observation_side.get("availability")=="candidate":
                result[side+"_candidate_frames"]+=1
        pre=frame.get("lc3_pre_step") or {}
        result["lc3_applied_steps"]+=int(bool(pre.get("applied_before_world_step")))
    return result


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--engine",type=Path,required=True)
    parser.add_argument("--models",type=Path,required=True)
    parser.add_argument("--workspace",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    check_source(args.engine)
    check_models(args.models)
    rows=[]
    for profile in SCENARIOS:
        for seed in SEEDS:
            request=custom_request("101",profile["scene"],
                traffic_density=profile["traffic_density"],
                target_speed=profile["target_speed"],max_steps=MAX_STEPS,
                seed_start=seed,episode_count=1)
            label=f"direction-discovery-{profile['scene']}-{seed}"
            run_one(label,False,args,request)
            folder=args.workspace/label
            scene=json.loads((folder/SCENE_FILE).read_text(encoding="utf-8"))
            summary=analyze_episode(scene)
            require(scene["lc3_execution"]["enabled"] is False,
                    "discovery run unexpectedly enabled LC-3")
            marker=json.loads((folder/"scene.complete.json").read_text(encoding="utf-8"))
            rows.append({"scene":profile["scene"],"seed":seed,
                         "request":request,"summary":summary,
                         "scene_sha256":marker["scene_sha256"],
                         "trajectory_sha256":marker["trajectory_sha256"]})
    directional={
        side:[{"scene":row["scene"],"seed":row["seed"],
               "eligible_frames":row["summary"][side+"_eligible_frames"],
               "first_eligible_step":row["summary"]["first_"+side+"_eligible_step"]}
              for row in rows if row["summary"][side+"_eligible_frames"]>0]
        for side in ("left","right")
    }
    report={
        "schema":"r1_stage_b_directional_scenario_discovery_v1",
        "classification":"baseline-only exploratory scenario discovery; no maneuver executed",
        "predeclared_scenes":list(SCENARIOS),
        "predeclared_seeds":list(SEEDS),
        "runs":rows,
        "directional_candidate_scenes":directional,
        "limitations":[
            "eligibility is LC-2 screening evidence, not proof of safety",
            "discovery uses baseline-only episodes and does not apply steering",
            "candidate seeds must be replayed in paired baseline/LC-3 runs",
            "no result may be promoted to directional completion without measured lane identity, stable hold and stable return"
        ],
        "training":False,"reserved_access":False,
    }
    write(args.output,report)
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))


if __name__=="__main__":
    main()
