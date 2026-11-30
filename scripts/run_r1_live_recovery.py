"""Collect live R1 random assignments; no replay, no teacher, no fitting in worker."""
from __future__ import annotations
import argparse
from collections import deque
import gzip
import json
from pathlib import Path
import _bootstrap
import numpy as np
import torch
from r1_live_recovery_contract import *
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS
from evaluate_r1_gpl_v43_dev import load_agent
from r1_progress_conflict_label_contract import STAGES
from src.agents.trainer import load_checkpoint
from src.evaluation.safety_suite import SafetySuiteSpec
from src.multi_agent.marl_env import make_parallel_env
from src.utils.logger import sha256

def read(p):return json.loads(p.read_text())
def write(p,x):p.write_text(json.dumps(x,indent=2,allow_nan=False)+"\n")

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--lineage",type=int,choices=LINEAGES,required=True)
    p.add_argument("--inputs",type=Path,required=True);p.add_argument("--prior",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    torch.set_num_threads(1)
    require(not a.output.exists() or not any(a.output.iterdir()),"choose empty output")
    a.output.mkdir(parents=True,exist_ok=True)
    prior=read(a.prior);inp=read(a.inputs/"input_receipt.json")
    require(prior["schema"]=="r1_blocked_preference_reacceptance_v1" and prior["matched_contexts"]==6
            and prior["support_all"] is False and prior["prior_labels_approved"] is False and prior["final_accessed"] is False
            and inp["new_training_profiles"]["intersection_stress_dense"]["seeds"]==list(SEEDS)
            and inp["development_states_used"] is False and inp["final_accessed"] is False,"source or training roster changed")
    paths=tuple(a.inputs/"models"/n for n in ("base.pt","curve.pt","longitudinal.pt"))
    require(tuple(sha256(p) for p in paths)==FROZEN_ANCHORS[a.lineage],"frozen weights changed")
    agent,_=load_agent(a.lineage,"v42",*paths);_,cfg,_=load_checkpoint(paths[0])
    spec=SafetySuiteSpec(name="intersection_stress_dense",**STAGES["intersection_stress_dense"])
    ec=spec.env(cfg.env);ec.route_assist=False;ec.safety_supervisor=False
    require(ec.backend=="metadrive" and ec.observation=="state" and ec.num_agents==1 and ec.neighbors==6
            and ec.state_schema_version==4 and ec.dt==.1 and ec.dataset is None
            and ec.metadrive_map=="SXT" and ec.metadrive_traffic_density==.22 and ec.max_steps==MAX_STEPS,"wrong runtime profile")
    env=make_parallel_env(ec);receipts=[]
    try:
        for seed in SEEDS:
            for rep,arm in enumerate(assignment(a.lineage,seed)):
                obs,_=env.reset(seed=seed);agent.reset()
                for _ in range(3):agent.predict(obs["agent0"])
                agent.reset()
                history=deque(maxlen=HISTORY);trigger=None;frames=[]
                for k in range(MAX_STEPS):
                    require(bool(env.agents),"unexpected inactive ego")
                    state=np.asarray(obs["agent0"],np.float32).copy();history.append(state)
                    frozen=np.asarray(agent.predict(state),np.float32)
                    d=agent.last_diagnostics
                    base=float(d["learned_adapter_base_longitudinal"])
                    authority=float(d["learned_adapter_longitudinal_authority"])
                    if trigger is None and eligible(history,frozen,base,authority,k):trigger=k
                    age=None if trigger is None else k-trigger
                    applied=action_for(state,frozen,base,authority,arm,age)
                    obs,_,term,trunc,infos=env.step({"agent0":applied.copy()});info=infos["agent0"]
                    require(np.array_equal(info["applied_action"],applied) and not info["safety_intervention"]
                            and not info["route_assist_intervention"] and int(info["step"])==k+1,"actual action/step differs")
                    f=dict(offset=k,state=state.tolist(),frozen_action=frozen.tolist(),applied_action=applied.tolist(),
                           base_pedal=base,authority=authority,progress_m=float(info["progress_m"]),
                           post_speed=float(info["speed"]),post_completion=float(info["route_completion"]),
                           collision=bool(info["collision"]),offroad=bool(info["out_of_road"]),success=bool(info["success"]),
                           terminated=bool(term["agent0"]),truncated=bool(trunc["agent0"]))
                    frames.append(f)
                    if f["collision"] or f["offroad"] or f["success"] or f["terminated"] or f["truncated"] or (age is not None and age+1==WINDOW):break
                r=audit_episode(frames,a.lineage,seed,rep)
                require(r["trigger"]==trigger and r["assigned_arm"]==arm,"local audit mismatch")
                path=a.output/f"{seed}-{rep}.json.gz"
                with gzip.open(path,"wt",encoding="utf-8") as stream:
                    json.dump({"schema":"r1_live_recovery_episode_v1","lineage":a.lineage,"seed":seed,"rep":rep,
                               "frames":frames},stream,separators=(",",":"),allow_nan=False)
                receipts.append({"filename":path.name,"sha256":sha256(path),"metrics":r})
                print(json.dumps(r,allow_nan=False),flush=True)
        write(a.output/"collection.json",dict(schema="r1_live_recovery_collection_v1",lineage=a.lineage,
              source_audit_sha256=sha256(a.prior),input_receipt_sha256=sha256(a.inputs/"input_receipt.json"),
              frozen_hashes=list(FROZEN_ANCHORS[a.lineage]),episodes=receipts,teacher_queries=0,
              archived_prefix_executed=False,prior_labels_used=False,training_performed=False,
              development_states_used=False,validation_accessed=False,release_accessed=False,final_accessed=False))
        write(a.output/"complete.json",{"status":"complete","sha256":sha256(a.output/"collection.json")})
    finally:
        env.close()
if __name__=="__main__":main()
