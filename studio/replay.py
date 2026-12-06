"""Read-only replay of recorded R1 ego telemetry; never reconstruct missing map or actors."""
import math
from pathlib import Path
from contract import *
from scene_record import SCENE_MARKER,SCENE_FILE,load_scene

FIELDS=("x","y","yaw","time","speed","lane_offset","route_completion",
        "learned_adapter_base_steering","learned_adapter_applied_steering",
        "learned_adapter_base_longitudinal","learned_adapter_applied_longitudinal",
        "learned_adapter_longitudinal_authority","learned_adapter_gate_probability")
FLAGS=("collision","out_of_road","success","terminated","truncated")
def number(v):
    return type(v) in (int,float) and math.isfinite(v)
def vector(v):
    return isinstance(v,list) and len(v)==2 and all(number(x) and -1<=x<=1 for x in v)
def build_replay(folder):
    folder=Path(folder)
    receipt=read(folder/"receipt.json")
    require(receipt.get("kind") in ("run","custom-run") and receipt.get("status")=="complete","仅可回放已验收的仿真记录。")
    req=read(folder/"request.json");verified=verify_any_report(folder,req)
    require(receipt.get("result")==verified and receipt.get("lineage")==req["lineage"]
            and receipt.get("scene")==req["scene"],"运行回执与原报告不一致。")
    raw=read(folder/"trajectories.json");groups={s:[] for s in req["profile"]["seeds"]}
    for row in raw:
        seed=row.get("seed");require(type(seed) is int and seed in groups,"未知回合种子。")
        g=groups[seed];require(row.get("agent")=="agent0" and row.get("backend")=="metadrive" and row.get("scenario_seed")==seed,"轨迹来源不一致。")
        require(row.get("step")==len(g)+1 and all(number(row.get(k)) for k in FIELDS),"轨迹步序或遥测字段缺失。")
        require(all(type(row.get(k)) is bool for k in FLAGS),"事件标志无效。")
        require(number(row.get("dt")) and abs(row["dt"]-.1)<1e-8 and abs(row["time"]-.1*row["step"])<1e-6,"仿真时间不连续。")
        require(vector(row.get("action")) and row["action"]==row.get("applied_action")
                and row.get("safety_intervention") is False and row.get("route_assist_intervention") is False,"实际动作或辅助控制不一致。")
        require(0<=row["route_completion"]<=1 and row["speed"]>=0
                and 0<=row["learned_adapter_longitudinal_authority"]<=1
                and 0<=row["learned_adapter_gate_probability"]<=1,"遥测范围无效。")
        require(abs(row["action"][0]-row["learned_adapter_applied_steering"])<=1e-6 and
                abs(row["action"][1]-row["learned_adapter_applied_longitudinal"])<=1e-6,"策略输出诊断不一致。")
        require(not g or not (g[-1]["terminated"] or g[-1]["truncated"]),"结束后仍存在轨迹。")
        g.append({"step":row["step"],**{k:row[k] for k in FIELDS+FLAGS},"action":row["action"]})
    episodes=[]
    for e in verified["episodes"]:
        s=e["seed"];g=groups[s];require(g and (g[-1]["terminated"] or g[-1]["truncated"]),"回合结束记录缺失。")
        require(any(r["collision"] for r in g)==e["collision"] and any(r["out_of_road"] for r in g)==e["out_of_road"]
                and g[-1]["truncated"]==e["truncated"] and abs(g[-1]["route_completion"]-e["route_completion"])<1e-6,
                "回放事件与评估报告不一致。")
        episodes.append({"seed":s,"summary":e,"frames":g})
    require(sum(len(e["frames"]) for e in episodes)==verified["world_steps"],"帧数与仿真步数不一致。")
    result={"schema":"r1_studio_ego_replay_v1","lineage":req["lineage"],"scene":req["scene"],
            "source_commit":SOURCE_COMMIT,"component_sha256":req["component_sha256"],
            "trajectory_sha256":sha(folder/"trajectories.json"),"world_steps":verified["world_steps"],
            "map_geometry_available":False,"other_vehicle_geometry_available":False,
            "episodes":episodes,"simulation_executed":False,
            "evaluation_class":req.get("evaluation_class","canonical_benchmark"),
            "parameters":req.get("parameters",{})}
    # Old records have no map. New records must have complete verified geometry.
    if receipt.get("scene_capture") is True or (folder/SCENE_MARKER).exists() or (folder/SCENE_FILE).exists():
        d,summary=load_scene(folder,req)
        require(receipt.get("scene_summary")==summary,"scene receipt differs")
        for e,g in zip(episodes,d["episodes"]):
            require(e["seed"]==g["seed"],"scene episode mismatch")
            e["map"]=g["map"]
            for f,s in zip(e["frames"],g["frames"]):
                f["ego"]=s["ego"];f["traffic"]=s["traffic"];f["route"]=s["route"]
                if "neighbor_geometry" in s:f["neighbor_geometry"]=s["neighbor_geometry"]
                for key in ("lane_index","lane_count","lane_width_m","lane_offset_m","road_offset_m",
                            "lane_topology","lane_change_candidates","lane_change_observation_v5",
                            "lane_change_decision_lc2"):
                    if key in s:f[key]=s[key]
        result.update(schema="r1_studio_scene_replay_v2",map_geometry_available=True,
                      other_vehicle_geometry_available=True,scene_summary=summary)
    return result
