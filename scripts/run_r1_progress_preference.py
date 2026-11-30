"""Fixed earliest-held training-only four-schedule comparisons for outcome preferences."""
import argparse,json,os,sys,time,subprocess
from collections import deque
from pathlib import Path
import _bootstrap
import numpy as np
import torch
from r1_progress_preference_contract import *
from r1_progress_conflict_label_contract import capture_geometry,STAGES
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS
from evaluate_r1_gpl_v43_dev import load_agent,_terminate
from src.agents.trainer import load_checkpoint
from src.evaluation.safety_suite import SafetySuiteSpec
from src.experts.metadrive_idm import MetaDriveIDMTeacher
from src.multi_agent.marl_env import make_parallel_env
from src.utils.logger import save_json,sha256

def read(p):return json.loads(Path(p).read_text())

def worker(a):
    torch.set_num_threads(1)
    paths=tuple(a.inputs/"models"/n for n in ("base.pt","curve.pt","longitudinal.pt"))
    require(tuple(sha256(p) for p in paths)==FROZEN_ANCHORS[a.lineage],"frozen anchor mismatch")
    roster=read(a.cases/"cases.json");case=next(c for c in roster["cases"] if (c["seed"],c["step"])==(a.seed,a.step))
    require((a.seed,a.step) in CASES[a.lineage] and case["split"]==split(a.seed),"case not preregistered")
    src=a.cases/f"{a.seed}-{a.step}";prefix=src/"prefix.npz";geo=src/"geometry.json"
    require(sha256(prefix)==case["prefix_sha256"] and sha256(geo)==case["geometry_sha256"],"source prefix changed")
    with np.load(prefix,allow_pickle=False) as z:actions=z["action"];states=z["state"];target=z["entry"];reference_history=z["history"]
    reference=read(geo)
    agent,_=load_agent(a.lineage,"v42",*paths);_,cfg,_=load_checkpoint(paths[0])
    spec=SafetySuiteSpec(name="intersection_stress_dense",**STAGES["intersection_stress_dense"])
    ec=spec.env(cfg.env);ec.safety_supervisor=False;ec.route_assist=False
    require(ec.backend=="metadrive" and ec.observation=="state" and ec.dt==.1 and ec.state_schema_version==4
            and ec.metadrive_traffic_density==.22 and ec.dataset is None,"wrong runtime")
    env=make_parallel_env(ec);frames=[];prefix_done=0;queries=0;prefix_max=0.;entry=None;entry_state=None
    match={"match":False,"differences":["prefix_terminated"],"state_max_abs_delta":None}
    history=deque(maxlen=HISTORY);entry_history=None;history_check=None
    try:
        obs,_=env.reset(seed=a.seed);agent.reset()
        for _ in range(3):agent.predict(obs["agent0"])
        agent.reset()
        teacher=MetaDriveIDMTeacher(env,"agent0",seed=a.seed,target_speed_mps=ec.target_speed)
        # Reproduce the archived collection's call ordering and action prefix.
        for k,act in enumerate(actions):
            if not env.agents:break
            state=np.asarray(obs["agent0"],np.float32).copy()
            history.append(state)
            prefix_max=max(prefix_max,float(np.max(abs(state-states[k]))))
            agent.predict(state)
            queries+=1
            try:teacher.decide()
            except Exception:pass
            obs,_,_,_,infos=env.step({"agent0":act.copy()})
            require(np.array_equal(infos["agent0"]["applied_action"],act),"prefix action changed")
            prefix_done+=1
        if env.agents and prefix_done==len(actions):
            entry_state=np.asarray(obs["agent0"],np.float32).tolist()
            entry=capture_geometry(env._last_snapshots["agent0"],a.seed,a.step)
            match=match_entry(entry_state,entry,target,reference)
            history.append(np.asarray(entry_state,np.float32))
            entry_history=np.stack(list(history)).tolist()
            history_check=history_match(entry_history,reference_history)
            if not history_check["match"]:
                match["match"]=False;match["differences"].append("entry_history")
        # Fail closed on entry mismatch. No branch action on mismatched states.
        if match["match"]:
            for offset in range(HORIZON):
                if not env.agents:break
                pre_state=np.asarray(obs["agent0"],np.float32).copy()
                frozen=agent.predict(obs["agent0"])
                applied=branch_action(frozen,a.arm,offset)
                obs,_,terms,trunc,infos=env.step({"agent0":applied.copy()});info=infos["agent0"]
                require(np.array_equal(info["applied_action"],applied)
                        and not info["safety_intervention"] and not info["route_assist_intervention"],"actual branch action changed")
                post=capture_geometry(env._last_snapshots["agent0"],a.seed,a.step+offset+1)
                frames.append(dict(offset=offset,pre_state=pre_state.tolist(),terminated=bool(terms["agent0"]),truncated=bool(trunc["agent0"]),frozen_action=np.asarray(frozen).tolist(),applied_action=applied.tolist(),
                    collision=bool(info["collision"]),offroad=bool(info["out_of_road"]),success=bool(info["success"]),
                    completion=float(info["route_completion"]),progress_m=float(info["progress_m"]),speed=float(info["speed"]),
                    clearance_m=actual_clearance(post),post_geometry=post))
                if info["collision"] or info["out_of_road"] or terms["agent0"] or trunc["agent0"]:break
        result=dict(schema="r1_progress_preference_branch_v1",lineage=a.lineage,case=case,arm=a.arm,
            frozen_hashes=list(FROZEN_ANCHORS[a.lineage]),source_cases_sha256=sha256(a.cases/"cases.json"),
            prefix_steps=prefix_done,prefix_max_state_delta=prefix_max,teacher_prefix_queries=queries,
            entry_match=match,entry_state=entry_state,entry_geometry=entry,entry_history=entry_history,history_check=history_check,frames=frames,
            metrics=branch_metrics(frames,entry) if frames else None,
            training_performed=False,teacher_actions_executed=0,development_states_used=False,
            validation_accessed=False,release_accessed=False,final_accessed=False,labels_approved=False)
        save_json(result,a.output/"branch.json")
        save_json(dict(status="complete",sha256=sha256(a.output/"branch.json")),a.output/"complete.json")
    finally:env.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lineage",type=int,choices=(101,202,303),required=True)
    for k in ("inputs","cases","output"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--seed",type=int);p.add_argument("--step",type=int);p.add_argument("--arm",choices=ARMS)
    a=p.parse_args()
    if a.arm:worker(a);sys.stdout.flush();sys.stderr.flush();os._exit(0)
    require(not a.output.exists() or not any(a.output.iterdir()),"choose empty branch outputs")
    a.output.mkdir(parents=True,exist_ok=True)
    for seed,step in CASES[a.lineage]:
        l=a.lineage
        for arm in ARMS:
            folder=a.output/f"{seed}-{step}"/arm;folder.mkdir(parents=True)
            cmd=[sys.executable,str(Path(__file__).resolve()),"--lineage",str(l),"--inputs",str(a.inputs.resolve()),
                 "--cases",str(a.cases.resolve()),"--output",str(folder.resolve()),"--seed",str(seed),"--step",str(step),"--arm",arm]
            with (folder/"worker.log").open("w") as log:
                proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                deadline=time.monotonic()+300
                try:
                    while time.monotonic()<deadline and proc.poll() is None and not (folder/"complete.json").is_file():time.sleep(.25)
                finally:
                    if proc.poll() is None:_terminate(proc,grace=.5)
            require((folder/"complete.json").is_file(),"branch worker incomplete")
            m=read(folder/"complete.json")
            require(m["status"]=="complete" and m["sha256"]==sha256(folder/"branch.json"),"invalid branch receipt")

if __name__=="__main__":main()
