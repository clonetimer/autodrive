"""Read-only audit of the frozen R1 training-label pilot: no label approval or simulator calls."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from audit_r1_progress_training_support import coverage_masks, digest, require
from audit_r1_gpl_v43_p3_archives import stage_zip, ROOT
from r1_progress_training_label_contract import STAGES, LINEAGES, FIELDS, summarize_arrays, coverage_gate
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS

SOURCE=ROOT/"docs/r1_progress_label_quality_sources.json"
ACCELS=(1.0,2.5)
HORIZONS=(2.0,3.0,4.0)
RADIUS=5.0
DT=.25


def held_mask(a):
    _,_,waited,_=coverage_masks(a["state"],a["seed"],a["step"])
    return waited & (a["base_action"][:,1]<=0) & (np.abs(a["policy_action"][:,1]-a["base_action"][:,1])<=.05)


def sweep_proxy(state, acceleration, horizon, clearance=RADIUS):
    """Approximate ego-route sweep vs constant-velocity visible traffic.

    State schema v4: 4 preview points in ego frame, relative velocity in the
    same frame. Use origin + preview polyline and a hypothetical constant
    nonnegative ego acceleration, NOT a mapping from a normalized pedal to
    actual acceleration. The six neighbors are not an authoritative complete
    scene. Missing/exhausted/degenerate route is unknown, never a clear result.
    Bounding-circle separation is only an exploratory conflict flag, not
    collision probability or a right-of-way check. No behavior action is output.
    """
    s=np.asarray(state,dtype=np.float64)
    require(s.ndim==2 and s.shape[1]==62 and np.isfinite(s).all(),"invalid state")
    require(acceleration>=0 and horizon>0 and clearance>0,"invalid sweep settings")
    n=len(s)
    if n==0:
        return tuple(np.zeros(0,dtype=bool) for _ in range(3))
    v=s[:,0]*30
    neighbors=s[:,20:].reshape(n,6,7)
    present=neighbors[:,:,6]>.5
    pos=neighbors[:,:,:2]*np.array([60.,20.])
    vel=neighbors[:,:,2:4]*30.
    vel[:,:,0]+=v[:,None]
    points=np.concatenate([np.zeros((n,1,2)),s[:,12:20].reshape(n,4,2)*np.array([60.,20.])],axis=1)
    lengths=np.linalg.norm(np.diff(points,axis=1),axis=2)
    arc=np.concatenate([np.zeros((n,1)),np.cumsum(lengths,axis=1)],axis=1)
    times=np.linspace(0,horizon,int(round(horizon/DT))+1)
    distance=v[:,None]*times[None,:]+.5*acceleration*times[None,:]**2
    known=(v>=0)&(s[:,12]>0)&(lengths.min(axis=1)>1e-6)&(arc[:,-1]>=distance[:,-1])
    paths=np.zeros((n,len(times),2),dtype=np.float64)
    for i in np.flatnonzero(known):
        for dim in range(2):
            paths[i,:,dim]=np.interp(distance[i],arc[i],points[i,:,dim])
    moving=pos[:,:,None,:]+vel[:,:,None,:]*times[None,None,:,None]
    separation=np.linalg.norm(moving-paths[:,None,:,:],axis=-1)
    proximity=(separation<=clearance)&present[:,:,None]&known[:,None,None]
    nonparallel=np.abs(neighbors[:,:,4])>=.5
    return proximity.any(axis=(1,2)),(proximity&nonparallel[:,:,None]).any(axis=(1,2)),~known


def inspect_labels(a):
    _,_,waited,_=coverage_masks(a["state"],a["seed"],a["step"])
    low=(a["state"][:,0]*30<.5)
    valid=a["teacher_valid"]
    teacher=a["teacher_action"][:,1]
    held=held_mask(a)
    positive=held&valid&(teacher>=.2)
    negative=held&valid&(teacher<=0)
    s=a["state"][positive]
    seeds=a["seed"][positive]
    steps=a["step"][positive]
    proxies=[]
    for acc in ACCELS:
        for t in HORIZONS:
            hit,cross,unknown=sweep_proxy(s,acc,t)
            require(not (hit&unknown).any() and (cross<=hit).all(),"proxy classification inconsistent")
            proxies.append(dict(acceleration_mps2=acc,horizon_s=t,
                                candidates=len(s),proximity_flags=int(hit.sum()),
                                nonparallel_proximity_flags=int(cross.sum()),unknown=int(unknown.sum()),
                                not_flagged=int((~hit&~unknown).sum()),
                                flagged_seed_ids=sorted(map(int,np.unique(seeds[hit]))),
                                flagged_rows=[{"seed":int(se),"step":int(st)} for se,st in zip(seeds[hit],steps[hit])]))
    return dict(samples=len(teacher),valid_teacher=int(valid.sum()),
                teacher_nonpositive_all=int((valid&(teacher<=0)).sum()),
                teacher_nonpositive_low_speed=int((valid&low&(teacher<=0)).sum()),
                teacher_nonpositive_post_wait=int((valid&waited&(teacher<=0)).sum()),
                post_wait=int(waited.sum()),held=int(held.sum()),positive=int(positive.sum()),negative=int(negative.sum()),
                positive_at_maximum=int((positive&(teacher>=.999)).sum()),
                positive_teacher_min=float(teacher[positive].min()) if positive.any() else None,
                positive_teacher_max=float(teacher[positive].max()) if positive.any() else None,
                positive_seed_ids=sorted(map(int,np.unique(seeds))),
                sweep_diagnostics=proxies)


def read(path): return json.loads(path.read_text(encoding="utf-8"))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archives",type=Path,required=True);p.add_argument("--work",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    source=read(SOURCE)
    require(source["schema"]=="r1_progress_label_quality_sources_v1" and source["run"]==46281310102
            and source["head"]=="9ebe5e83dd3d88d2a8dd73da9d364aa40e0cc13e","wrong source run")
    expected={f"r1-progress-training-labels-{l}" for l in LINEAGES}|{"r1-progress-training-label-pilot-summary"}
    require(len(source["artifacts"])==4 and {r["name"] for r in source["artifacts"]}==expected
            and len({r["id"] for r in source["artifacts"]})==4,"wrong artifact roster")
    a.archives.mkdir(parents=True,exist_ok=True)
    require(not a.work.exists() or not any(a.work.iterdir()),"choose empty work")
    for item in source["artifacts"]: stage_zip(item,a.work/item["name"],a.archives)
    summary=read(a.work/"r1-progress-training-label-pilot-summary/r1_progress_training_labels.json")
    require(summary["schema"]=="r1_progress_training_label_pilot_v1" and summary["status"]=="collection_audited_not_approved_for_training"
            and summary["unique_training_scenarios"]==10 and summary["training_collections"]==30
            and summary["all_lineage_exploratory_support_gate_pass"] is False
            and all(summary[k] is False for k in ("teacher_labels_approved_for_training","policy_training_performed","development_states_used","final_accessed","promoted")),
            "pilot not the frozen blocked dataset")
    reports={};locks=set()
    for l in LINEAGES:
        root=a.work/f"r1-progress-training-labels-{l}"
        input_path=root/"inputs/input_receipt.json";inp=read(input_path)
        lock=digest((root/"reports/runtime/pip-freeze.txt").read_bytes());locks.add(lock)
        require(inp["lineage"]==l and tuple(inp["model_sha256"])==FROZEN_ANCHORS[l]
                and inp["runtime_lock_sha256"]==lock and inp["development_states_used"] is False
                and inp["final_accessed"] is False,"input provenance mismatch")
        reports[str(l)]={};episodes=[]
        for stage in STAGES:
            folder=root/"outputs/labels"/stage
            path=folder/"stage.json";r=read(path);m=read(folder/"complete.json")
            require(m["status"]=="complete" and m["stage_sha256"]==digest(path.read_bytes())
                    and r["schema"]=="r1_progress_training_label_stage_v1"
                    and (r["lineage"],r["stage"])==(l,stage)
                    and tuple(r["frozen_hashes"])==FROZEN_ANCHORS[l]
                    and r["input_receipt_sha256"]==digest(input_path.read_bytes())
                    and r["teacher_actions_executed"]==0 and r["collection_only"] is True
                    and all(r[k] is False for k in ("runtime_assist","teacher_labels_approved_for_training","policy_training_performed",
                                                 "development_states_used","validation_accessed","release_accessed","final_accessed")),
                    "stage identity/forbidden access mismatch")
            data=folder/"training_labels.npz"
            require(digest(data.read_bytes())==r["data_sha256"],"training NPZ mismatch")
            with np.load(data,allow_pickle=False) as z:
                require(tuple(z.files)==FIELDS,"schema mismatch")
                arr={k:z[k] for k in z.files}
            stats=summarize_arrays(arr,stage)
            require(stats==r["stats"]==summary["lineages"][str(l)]["stages"][stage]
                    and r["teacher_queries"]==stats["samples"],"stage stats changed")
            episodes.extend(stats["episodes"])
            reports[str(l)][stage]=inspect_labels(arr)
        require(coverage_gate(episodes)==summary["lineages"][str(l)]["coverage"],"original support gate changed")
    require(len(locks)==1,"runtime lock drift")
    stages=[v for r in reports.values() for v in r.values()]
    keys=("samples","valid_teacher","teacher_nonpositive_all","teacher_nonpositive_low_speed",
          "teacher_nonpositive_post_wait","post_wait","held","positive","negative","positive_at_maximum")
    totals={k:sum(s[k] for s in stages) for k in keys}
    require(totals["samples"]==summary["total"]["samples"] and totals["positive"]==summary["total"]["positive_candidates"]
            and totals["negative"]==summary["total"]["nonpositive_teacher_candidates"],"total mismatch")
    sweep=[]
    for i,(acc,t) in enumerate((acc,t) for acc in ACCELS for t in HORIZONS):
        rows=[s["sweep_diagnostics"][i] for s in stages]
        sweep.append(dict(acceleration_mps2=acc,horizon_s=t,
                          **{k:sum(r[k] for r in rows) for k in
                             ("candidates","proximity_flags","nonparallel_proximity_flags","unknown","not_flagged")},
                          flagged_unique_seeds=sorted({s for r in rows for s in r["flagged_seed_ids"]})))
    result=dict(schema="r1_progress_label_quality_audit_v1",status="audit_complete_labels_blocked",
                source=source,totals=totals,sensitivity=sweep,lineages=reports,
                geometry=dict(clearance_m=RADIUS,sample_interval_s=DT,hypothetical_accelerations_mps2=list(ACCELS),
                              horizons_s=list(HORIZONS),visible_neighbor_limit=6),
                claim_boundary="Observation-derived geometric proxy only. Neither flagged nor unflagged rows are validated right-of-way labels. Teacher saturation is not an actual acceleration command; temporal correlations and shared seeds preclude independent-sample interpretation.",
                original_support_gate_pass=False,teacher_labels_approved_for_training=False,
                new_rollouts=0,new_teacher_queries=0,policy_training_performed=False,development_states_used=False,
                validation_accessed=False,release_accessed=False,final_accessed=False,promoted=False)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"totals":totals,"sensitivity":sweep,"original_support_gate_pass":False,
                      "teacher_labels_approved_for_training":False,"final_accessed":False},indent=2))


if __name__=="__main__":main()
