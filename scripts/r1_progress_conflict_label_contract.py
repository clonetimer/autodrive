"""Diagnostic full-scene geometry for a bounded training-only traffic stress pilot.

No function here returns an action or a training label. Independent full-scene
geometry is an additional conflict witness, not a right-of-way oracle.
"""
from __future__ import annotations
import json
import gzip
import math
from pathlib import Path

import numpy as np
from audit_r1_progress_training_support import coverage_masks,require
from r1_progress_training_label_contract import STAGES as ORIGINAL,LINEAGES,FIELDS
from r1_progress_training_label_contract import summarize_arrays as original_summary
from audit_r1_progress_label_quality import sweep_proxy

STAGES={"intersection_stress_dense":{**ORIGINAL["intersection_stress"],"traffic_density":.22}}
QUALITY_SOURCE={"id":15318249069,"sha256":"81743797a793520b601cf7d3fd5a5bd4d7bb8fac111bf10d6379a32bfa83a865"}
HYPOTHESES=((1.,3.),(2.5,4.))


def summarize_arrays(a,stage):
    require(stage in STAGES,"wrong dense-training stage")
    return original_summary(a,"intersection_stress")


def vehicle_record(v):
    result={k:getattr(v,k) for k in ("id","x","y","yaw","speed","length","width","active")}
    return {"id":str(result["id"]), "active":bool(result["active"]),
            **{k:float(result[k]) for k in ("x","y","yaw","speed","length","width")}}


def capture_geometry(snapshot,seed,step):
    ego=vehicle_record(snapshot.ego)
    traffic=sorted((vehicle_record(v) for v in snapshot.vehicles
                    if v.id!=snapshot.ego.id and v.active),key=lambda x:x["id"])
    result={"seed":int(seed),"step":int(step),"ego":ego,"traffic":traffic,
            "route":np.asarray(snapshot.route,dtype=float).tolist(),
            "completion":float(snapshot.completion),"road_heading":float(snapshot.road_heading),
            "lane_offset":float(snapshot.lane_offset),"lane_width":float(snapshot.lane_width)}
    validate_geometry(result)
    return result


def validate_geometry(r):
    require(type(r["seed"]) is int and type(r["step"]) is int and r["step"]>=1,
            "invalid geometry key")
    vehicles=[r["ego"],*r["traffic"]]
    require(len({v["id"] for v in vehicles})==len(vehicles),"duplicate vehicle identities")
    for v in vehicles:
        require(v["active"] is True and all(math.isfinite(v[k]) for k in
                    ("x","y","yaw","speed","length","width"))
                and v["speed"]>=0 and v["length"]>0 and v["width"]>0,"invalid physical snapshot")
    route=np.asarray(r["route"],dtype=float)
    require(route.ndim==2 and route.shape[1]==2 and len(route)>=2 and np.isfinite(route).all(),
            "invalid lane route geometry")
    require(all(math.isfinite(r[k]) for k in ("completion","road_heading","lane_offset","lane_width"))
            and r["lane_width"]>0,"invalid road geometry")


def full_scene_proxy(r,acc,horizon):
    """Approximate progress along actual sampled current/next-lane polyline.

    All active simulator vehicles, actual footprint bounding-circle radii + .3m
    pair margin, constant velocities and hypothetical acceleration. The path
    approximation and traffic prediction are not verified future vehicle intent.
    Unknown geometry never counts as a conflict-free observation.
    """
    validate_geometry(r)
    ego=r["ego"]; origin=np.array([ego["x"],ego["y"]])
    route=np.asarray(r["route"],dtype=float)
    nearest=int(np.argmin(np.linalg.norm(route-origin,axis=1)))
    if np.linalg.norm(route[nearest]-origin)>4.0 or nearest>=len(route)-1:
        return {"known":False,"flag":False,"nonparallel":False,"witness_ids":[]}
    forward=np.concatenate([origin[None,:],route[nearest+1:]],axis=0)
    lengths=np.linalg.norm(np.diff(forward,axis=0),axis=1)
    keep=np.concatenate(([True],lengths>1e-7))
    forward=forward[keep]
    if len(forward)<2:
        return {"known":False,"flag":False,"nonparallel":False,"witness_ids":[]}
    tangent=forward[1]-forward[0]
    if float(tangent@np.array([math.cos(ego["yaw"]),math.sin(ego["yaw"])]))<=0:
        return {"known":False,"flag":False,"nonparallel":False,"witness_ids":[]}
    arc=np.concatenate(([0.],np.cumsum(np.linalg.norm(np.diff(forward,axis=0),axis=1))))
    ts=np.linspace(0,horizon,int(round(horizon/.25))+1)
    distances=ego["speed"]*ts+.5*acc*ts**2
    if distances[-1]>arc[-1]:
        return {"known":False,"flag":False,"nonparallel":False,"witness_ids":[]}
    path=np.column_stack([np.interp(distances,arc,forward[:,j]) for j in range(2)])
    radius=.5*math.hypot(ego["length"],ego["width"])
    witnesses=[];nonparallel=False
    for v in r["traffic"]:
        vel=v["speed"]*np.array([math.cos(v["yaw"]),math.sin(v["yaw"])])
        future=np.array([v["x"],v["y"]])[None,:]+ts[:,None]*vel[None,:]
        clearance=radius+.5*math.hypot(v["length"],v["width"])+.3
        if float(np.min(np.linalg.norm(future-path,axis=1)))<=clearance:
            witnesses.append(v["id"])
            nonparallel|=abs(math.sin(v["yaw"]-ego["yaw"]))>=.5
    return {"known":True,"flag":bool(witnesses),"nonparallel":nonparallel,"witness_ids":witnesses}


def inspect_geometry(a,path):
    # Full scene recorded for ALL low-speed incomplete pre-step observations,
    # including initial starts and cases where frozen R1 already accelerates.
    _,slow,waited,_=coverage_masks(a["state"],a["seed"],a["step"])
    expected={(int(a["seed"][i]),int(a["step"][i])):i for i in np.flatnonzero(slow)}
    held=waited&(a["base_action"][:,1]<=0)&(abs(a["policy_action"][:,1]-a["base_action"][:,1])<=.05)
    target=a["teacher_action"][:,1];valid=a["teacher_valid"]
    positive=held&valid&(target>=.2); negative=held&valid&(target<=0)
    visible={}
    for accel,horizon in HYPOTHESES:
        v,c,u=sweep_proxy(a["state"][held],accel,horizon)
        visible[(accel,horizon)]={int(i):(bool(f),bool(unk)) for i,f,unk in zip(np.flatnonzero(held),v,u)}
    seen=set();counts={};witness_rows=[];per_seed={}
    for seed in STAGES["intersection_stress_dense"]["seeds"]:
        per_seed[str(seed)]={"positive_unflagged":0,"negative_conflict_supported":0}
    with gzip.open(path,"rt",encoding="utf-8") as f:
        for line in f:
            r=json.loads(line);validate_geometry(r)
            key=r["seed"],r["step"]
            require(key in expected and key not in seen,"unexpected/duplicate geometry row")
            seen.add(key);i=expected[key]
            ego=r["ego"]
            require(np.allclose(a["ego_pose"][i],[ego[k] for k in ("x","y","yaw","speed")],rtol=1e-5,atol=1e-5)
                    and math.isclose(float(a["state"][i,0]*30),ego["speed"],rel_tol=1e-5,abs_tol=1e-5)
                    and math.isclose(float(a["state"][i,9]),1-r["completion"],rel_tol=1e-5,abs_tol=1e-5),
                    "geometry not aligned to policy-visible pre-step state")
            counts["full_snapshot_rows"]=counts.get("full_snapshot_rows",0)+1
            counts["snapshots_more_than_six_active_vehicles"]=counts.get("snapshots_more_than_six_active_vehicles",0)+int(len(r["traffic"])>6)
            if not held[i]:continue
            full=[full_scene_proxy(r,acc,t) for acc,t in HYPOTHESES]
            vis=[visible[x][i] for x in HYPOTHESES]
            known=all(f["known"] for f in full) and not any(u for _,u in vis)
            conflict=any(f["flag"] for f in full)
            flagged_visible=any(f for f,_ in vis)
            positive_unflagged=bool(positive[i] and known and not conflict and not flagged_visible
                                    and a["front_risk"][i]<=.1 and a["rear_risk"][i]<=.1)
            negative_supported=bool(negative[i] and conflict)
            conditions={"held_unknown":not known,"held_full_conflict":conflict,
                        "held_full_conflict_visible_not_flagged":conflict and not flagged_visible and not any(u for _,u in vis),
                        "held_full_nonparallel_conflict":any(f["nonparallel"] for f in full),
                        "positive_full_conflict":bool(positive[i] and conflict),
                        "positive_unflagged":positive_unflagged,
                        "negative_conflict_supported":negative_supported}
            for k,v in conditions.items():counts[k]=counts.get(k,0)+int(v)
            for k,v in (("positive_unflagged",positive_unflagged),("negative_conflict_supported",negative_supported)):
                per_seed[str(key[0])][k]+=int(v)
            if conflict or not known or negative[i]:
                witness_rows.append({"seed":key[0],"step":key[1],"teacher_pedal":float(target[i]),
                                     "teacher_valid":bool(valid[i]),"visible_proxy":vis,"full_proxy":full})
    require(seen==set(expected),"missing full-scene records")
    for k in ("full_snapshot_rows","snapshots_more_than_six_active_vehicles","held_unknown","held_full_conflict",
              "held_full_conflict_visible_not_flagged","held_full_nonparallel_conflict","positive_full_conflict",
              "positive_unflagged","negative_conflict_supported"):
        counts.setdefault(k,0)
    classes={k:sum(v[k]>0 for v in per_seed.values()) for k in ("positive_unflagged","negative_conflict_supported")}
    return {"counts":counts,"per_seed":per_seed,"distinct_seed_counts":classes,
            "exploratory_geometry_support_gate":all(counts[k]>=20 and classes[k]>=2 for k in classes),
            "witness_rows":witness_rows}
