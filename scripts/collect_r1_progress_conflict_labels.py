"""Collect full-action IDM suggestions on frozen R1 training states at fixed higher traffic density.

Explicit data acquisition, not raw performance or shadow equivalence. Teacher
actions are never executed and live teacher calls may affect simulator state.
No labels are declared safe for training by this pilot.
"""
from __future__ import annotations
import argparse
from dataclasses import asdict
import json
import gzip
import os
from pathlib import Path
import subprocess
import sys
import time

import _bootstrap
import numpy as np
import torch
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS
from r1_progress_conflict_label_contract import STAGES,LINEAGES,FIELDS,summarize_arrays,require,capture_geometry,inspect_geometry
from evaluate_r1_gpl_v43_dev import load_agent,_terminate
from src.agents.trainer import load_checkpoint
from src.evaluation.safety_suite import SafetySuiteSpec
from src.envs.reward import traffic_risk
from src.experts.metadrive_idm import MetaDriveIDMTeacher
from src.multi_agent.marl_env import make_parallel_env
from src.utils.logger import save_json,sha256


def read(p): return json.loads(Path(p).read_text())


def worker(a):
    torch.set_num_threads(1)
    model_root=a.inputs/"models";paths=tuple(model_root/k for k in ("base.pt","curve.pt","longitudinal.pt"))
    require(tuple(sha256(p) for p in paths)==FROZEN_ANCHORS[a.lineage],"model anchor mismatch")
    agent,_=load_agent(a.lineage,"v42",*paths)
    _,cfg,_=load_checkpoint(paths[0])
    spec=SafetySuiteSpec(name=a.stage,**STAGES[a.stage]);env_cfg=spec.env(cfg.env)
    env_cfg.route_assist=False;env_cfg.safety_supervisor=False
    require(env_cfg.backend=="metadrive" and env_cfg.observation=="state" and env_cfg.state_schema_version==4
            and env_cfg.num_agents==1 and env_cfg.neighbors==6 and env_cfg.dt==.1 and env_cfg.dataset is None,
            "wrong real training collection runtime")
    env=make_parallel_env(env_cfg);rows={k:[] for k in FIELDS}
    a.output.mkdir(parents=True,exist_ok=True)
    geometry_path=a.output/"pre_step_geometry.jsonl.gz"
    geometry=gzip.open(geometry_path,"wt",encoding="utf-8")
    try:
        for seed in spec.seeds:
            require(50000<=seed<=52999,"nontraining seed")
            obs,_=env.reset(seed=seed);agent.reset()
            for _ in range(3): agent.predict(obs["agent0"])
            agent.reset()
            teacher=MetaDriveIDMTeacher(env,"agent0",seed=seed,target_speed_mps=env_cfg.target_speed)
            step=0
            while env.agents:
                step+=1
                state=np.asarray(obs["agent0"],np.float32).copy()
                snap=env._last_snapshots["agent0"];risk=traffic_risk(snap)
                pose=[snap.ego.x,snap.ego.y,snap.ego.yaw,snap.ego.speed]
                if state[0]*30<.5 and state[9]>.05:
                    geometry.write(json.dumps(capture_geometry(snap,seed,step),allow_nan=False,separators=(",",":"))+"\n")
                action=np.asarray(agent.predict(state),np.float32).copy()
                base=[agent.last_diagnostics["learned_adapter_base_steering"],
                      agent.last_diagnostics["learned_adapter_base_longitudinal"]]
                label=np.zeros(2,np.float32);valid=False;error=""
                try:
                    label=teacher.decide().action.copy();valid=True
                except Exception as exc:
                    error=type(exc).__name__
                nxt,_,term,trunc,infos=env.step({"agent0":action.copy()});info=infos["agent0"]
                require(int(info["step"])==step,"source step mismatch")
                executed=np.asarray(info["applied_action"],np.float32)
                require(np.array_equal(executed,action) and not info["safety_intervention"]
                        and not info["route_assist_intervention"],"teacher/assist changed behavior policy")
                values=(state,seed,int(info["step"]),base,action,executed,label,valid,error,
                        risk.front_risk,risk.rear_risk,risk.safe_target_mps,snap.road_heading,pose,
                        info["speed"],info["route_completion"],bool(info["collision"]),bool(info["out_of_road"]),
                        bool(info["success"] and not info["collision"] and not info["out_of_road"]),bool(trunc["agent0"]))
                for k,v in zip(FIELDS,values):rows[k].append(v)
                obs={name:nxt[name] for name in env.agents}
        geometry.close()
        boolean={"teacher_valid","collision","out_of_road","success","truncated"}
        arrays={k:np.asarray(v,dtype=bool if k in boolean else np.int32 if k in ("seed","step")
                          else "U64" if k=="teacher_error" else np.float32) for k,v in rows.items()}
        stats=summarize_arrays(arrays,a.stage)
        a.output.mkdir(parents=True,exist_ok=True);data=a.output/"training_labels.npz"
        np.savez_compressed(data,**arrays)
        geometry_stats=inspect_geometry(arrays,geometry_path)
        report=dict(schema="r1_progress_conflict_label_stage_v1",geometry_sha256=sha256(geometry_path),geometry_stats=geometry_stats,lineage=a.lineage,stage=a.stage,
                    spec=spec.to_dict(),env_config=asdict(env_cfg),input_receipt_sha256=sha256(a.inputs/"input_receipt.json"),
                    frozen_hashes=list(FROZEN_ANCHORS[a.lineage]),data_sha256=sha256(data),stats=stats,
                    collection_only=True,teacher="MetaDriveIDMTeacher",teacher_queries=stats["samples"],
                    teacher_actions_executed=0,runtime_assist=False,teacher_labels_approved_for_training=False,
                    policy_training_performed=False,development_states_used=False,validation_accessed=False,
                    release_accessed=False,final_accessed=False)
        save_json(report,a.output/"stage.json")
        save_json(dict(status="complete",stage_sha256=sha256(a.output/"stage.json")),a.output/"complete.json")
    finally:
        geometry.close()
        env.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lineage",type=int,choices=LINEAGES,required=True);p.add_argument("--inputs",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);p.add_argument("--stage",choices=tuple(STAGES))
    a=p.parse_args()
    if a.stage:
        worker(a);sys.stdout.flush();sys.stderr.flush();os._exit(0)
    require(not a.output.exists() or not any(a.output.iterdir()),"choose empty pilot output")
    a.output.mkdir(parents=True,exist_ok=True)
    for stage in STAGES:
        folder=a.output/stage;folder.mkdir()
        cmd=[sys.executable,str(Path(__file__).resolve()),"--lineage",str(a.lineage),"--inputs",str(a.inputs.resolve()),
             "--output",str(folder.resolve()),"--stage",stage]
        with (folder/"worker.log").open("w") as log:
            proc=subprocess.Popen(cmd,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            deadline=time.monotonic()+900
            try:
                while time.monotonic()<deadline and not (folder/"complete.json").is_file() and proc.poll() is None:
                    time.sleep(.25)
            finally:
                if proc.poll() is None:_terminate(proc,grace=.5)
        require((folder/"complete.json").is_file(),"pilot stage did not complete")
        marker=read(folder/"complete.json")
        require(marker["status"]=="complete" and marker["stage_sha256"]==sha256(folder/"stage.json"),"commit marker mismatch")


if __name__=="__main__":main()
