"""Diagnostic-only teacher shadow replay, not raw-policy performance evaluation.

Uses frozen R1 v4.2 on six already-consumed P3 intersection scenes. The IDM
and fixed RouteAssist teachers see the current pre-step observation/snapshot;
their outputs are recorded but are never passed to env.step. Replay matching
against immutable original P3 episode receipts is required before interpreting
the teacher disagreements. No model training, promotion or holdout access.
"""
from __future__ import annotations
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import _bootstrap
import numpy as np
import torch

from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS, check_stage_receipts
from r1_intersection_shadow_analysis import STAGES, LINEAGES, compare_original, summarize, require
from evaluate_r1_gpl_v43_dev import make_suite_specs, load_agent, _terminate
from src.agents.trainer import load_checkpoint
from src.envs.reward import traffic_risk
from src.evaluation.learned_adapter_metrics import EpisodeMetrics
from src.experts.metadrive_idm import MetaDriveIDMTeacher
from src.multi_agent.marl_env import make_parallel_env
from src.navigation.route_assist import RouteAssist
from src.utils.logger import save_json, sha256


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def frozen_models(root,lineage):
    paths=tuple(Path(root)/n for n in ("base.pt","curve.pt","longitudinal.pt"))
    require(tuple(sha256(p) for p in paths)==FROZEN_ANCHORS[lineage],"frozen component hash mismatch")
    return paths


def stage_spec(stage):
    suite,seeds=STAGES[stage]
    selected=[s for s in make_suite_specs(suite) if s.name==stage]
    require(len(selected)==1 and tuple(selected[0].seeds)==seeds,"registered intersection roster drift")
    return selected[0]


def archived_stage(root,lineage,stage):
    suite,_=STAGES[stage]
    folder=Path(root)/suite/"outputs"/str(lineage)/"v42"/suite
    report_path=folder/"suite_report.json"
    report=read(report_path)
    require(report["lineage"]==lineage and report["arm"]=="v42" and report["suite"]==suite
            and (report["base_model_sha256"],report["curve_adapter_sha256"],report["longitudinal_adapter_sha256"])
            ==FROZEN_ANCHORS[lineage],"archived frozen R1 reference mismatch")
    check_stage_receipts(report_path,report,suite)
    source=folder/stage
    return source,read(source/"evaluation.json"),read(source/"failure_traces.json")


def worker(args):
    torch.set_num_threads(1)
    base,curve,gpl=frozen_models(args.models,args.lineage)
    spec=stage_spec(args.stage)
    source,original,failures=archived_stage(args.reference,args.lineage,args.stage)
    archived={e["seed"]:e for e in original["episodes"]}
    tails={f["seed"]:f for f in failures}
    agent,_=load_agent(args.lineage,"v42",base,curve,gpl)
    training=agent.lateral.adapter_payload["training"]
    require(training["teacher"]=="fixed_policy_visible_pure_pursuit","unknown original lateral teacher")
    blend=float(training["teacher_blend"])
    teacher_route=RouteAssist(blend,mode="fixed")
    _,config,_=load_checkpoint(base)
    env_cfg=spec.env(config.env)
    env_cfg.route_assist=False
    env_cfg.safety_supervisor=False
    require(asdict(env_cfg)==original["env_config"],"diagnostic env differs from frozen raw reference")
    env=make_parallel_env(env_cfg)
    out=Path(args.output)
    results=[]
    total_steps=0
    try:
        for seed in spec.seeds:
            obs,_=env.reset(seed=seed)
            agent.reset()
            for _ in range(3):
                agent.predict(obs["agent0"])
            agent.reset()
            teacher=MetaDriveIDMTeacher(env,"agent0",seed=seed,target_speed_mps=env_cfg.target_speed)
            metric=EpisodeMetrics(seed,"agent0")
            frames=[]
            while env.agents:
                state=np.asarray(obs["agent0"],dtype=np.float32).copy()
                snap=env._last_snapshots["agent0"]
                pre={"speed":float(snap.ego.speed),"route_completion":float(snap.completion),
                     "lane_offset":float(snap.lane_offset),"lane_width":float(snap.lane_width),
                     "heading_error":float(np.arctan2(state[1],state[2])),
                     "x":float(snap.ego.x),"y":float(snap.ego.y),"yaw":float(snap.ego.yaw),
                     "risk":traffic_risk(snap).to_dict()}
                start=time.perf_counter_ns()
                action=np.asarray(agent.predict(state),dtype=np.float32).copy()
                latency=(time.perf_counter_ns()-start)/1e6
                diag=dict(agent.last_diagnostics)
                original_action=action.copy()
                base_action=np.array([diag["learned_adapter_base_steering"],
                                      diag["learned_adapter_base_longitudinal"]],dtype=np.float32)
                route=teacher_route.decide(base_action,state)
                idm_action=None
                error=None
                try:
                    idm_action=teacher.decide().action.tolist()
                except Exception as exc:
                    # Preserve unavailable labels explicitly; do not substitute fabricated targets.
                    error=type(exc).__name__
                require(np.array_equal(action,original_action),"teacher mutated policy action")
                next_obs,reward,term,trunc,infos=env.step({"agent0":action.copy()})
                info=infos["agent0"]
                actual=np.asarray(info["applied_action"],dtype=np.float32)
                require(np.array_equal(actual,original_action) and
                        not info["safety_intervention"] and not info["route_assist_intervention"],
                        "teacher/assist action leaked into simulator")
                require(not set(diag).intersection(info),"diagnostic key collision")
                info.update(diag)
                metric.update(reward["agent0"],info,term["agent0"],trunc["agent0"],latency)
                post={k:float(info[k]) for k in ("time","x","y","speed","lane_offset","route_completion")}
                frames.append({"step":int(info["step"]),"dt":float(info["dt"]),"pre":pre,"post":post,
                               "state":state.tolist(),"base_action":base_action.tolist(),
                               "policy_action":original_action.tolist(),"executed_action":actual.tolist(),
                               "curve_delta":float(original_action[0]-base_action[0]),
                               "gpl_delta":float(original_action[1]-base_action[1]),
                               "gpl_gate":float(diag["learned_adapter_gate_probability"]),
                               "gpl_authority":float(diag["learned_adapter_longitudinal_authority"]),
                               "route_teacher_target":float(route.applied[0]),
                               "route_teacher_pure_pursuit":float(route.target_steering),
                               "idm_action":idm_action,"idm_error":error,
                               "collision":bool(info["collision"]),"out_of_road":bool(info["out_of_road"])})
                total_steps+=1
                obs={name:next_obs[name] for name in env.agents}
            episode=metric.result()
            match=compare_original(episode,frames,archived[seed],tails.get(seed))
            stats=summarize(episode,frames)
            path=out/f"trace-{seed}.json"
            save_json({"seed":seed,"frames":frames},path)
            results.append({"episode":episode,"original_episode":archived[seed],
                            "replay_equivalence":match,"teacher_disagreement":stats,
                            "trace":path.name,"trace_sha256":sha256(path)})
        result={"schema":"r1_intersection_shadow_stage_v1","lineage":args.lineage,
                "stage":args.stage,"spec":spec.to_dict(),"results":results,"world_steps":total_steps,
                "source_eval_run":46259834794,"source_evaluation_sha256":sha256(source/"evaluation.json"),
                "source_failure_trace_sha256":sha256(source/"failure_traces.json"),
                "frozen_hashes":list(FROZEN_ANCHORS[args.lineage]),"route_teacher_blend":blend,
                "teacher_shadow_only":True,"runtime_assists":False,"teacher_actions_executed":0,
                "training_performed":False,"final_accessed":False,"validation_accessed":False,
                "release_accessed":False}
        save_json(result,out/"stage.json")
        save_json({"status":"complete","world_steps":total_steps,"stage_sha256":sha256(out/"stage.json")},out/"complete.json")
    finally:
        env.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lineage",type=int,choices=LINEAGES,required=True)
    p.add_argument("--models",type=Path,required=True)
    p.add_argument("--reference",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--stage",choices=tuple(STAGES))
    a=p.parse_args()
    if a.stage:
        worker(a)
        sys.stdout.flush();sys.stderr.flush();os._exit(0)
    require(not a.output.exists() or not any(a.output.iterdir()),"choose empty output")
    a.output.mkdir(parents=True,exist_ok=True)
    receipts=[]
    for stage in STAGES:
        folder=a.output/stage
        folder.mkdir()
        command=[sys.executable,str(Path(__file__).resolve()),"--lineage",str(a.lineage),
                 "--models",str(a.models.resolve()),"--reference",str(a.reference.resolve()),
                 "--output",str(folder.resolve()),"--stage",stage]
        with (folder/"worker.log").open("w",encoding="utf-8") as log:
            process=subprocess.Popen(command,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            deadline=time.monotonic()+900
            try:
                while time.monotonic()<deadline:
                    if (folder/"complete.json").is_file():
                        break
                    if process.poll() is not None:
                        break
                    time.sleep(.25)
            finally:
                if process.poll() is None:
                    _terminate(process,grace=.5)
        require((folder/"complete.json").is_file(),f"diagnostic worker incomplete: {stage}")
        done=read(folder/"complete.json")
        result=read(folder/"stage.json")
        require(done["status"]=="complete" and done["stage_sha256"]==sha256(folder/"stage.json"),
                "stage completion mismatch")
        receipts.append({"stage":stage,"stage_sha256":done["stage_sha256"],
                         "world_steps":result["world_steps"],"episodes":len(result["results"])})
    save_json({"lineage":a.lineage,"stages":receipts,"teacher_shadow_only":True,
               "final_accessed":False},a.output/"lineage.json")


if __name__=="__main__":
    main()
