"""R1-09A: frozen state-policy transfer to the official historical Waymo examples.

No model fitting, no formal holdout access, and no redistribution of the source
scenario files. Background traffic is recorded replay, not reactive traffic.
"""
from __future__ import annotations
import argparse
from dataclasses import replace
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import time

from r1_authority_audit import sha
from run_r1_rebuild import read,write
from run_r1_curriculum_comparison import PAIRS
from run_r1_constrained_ppo import anchor_audit,C0_HASH
from summarize_r1_rebuild import check,score

ROOT=Path(__file__).resolve().parents[1]
SUMMARY_SHA="ee085d786c5887a481479794ec5d466328f11f8d3d115796e9ecf03fed2ecbd5"
# The order was verified against the official dataset_summary.pkl and the
# MetaDrive 0.4.3 ScenarioDataManager's summary_lookup contract.
SCENARIOS=(
    ("2a1e44d405a6833f","c146db2e589caec1b5a943dfb28c63344d9620b54defb3dafc4b063ebbe10fc2"),
    ("c403d5992cab9e0","2570afc32e1396c3f7cab687a60cb54113d519969f560f9b9fa9cf0111961f83"),
    ("8a346109094cd5aa","4e1d300106d8d4ad84ab48946398394a1645627967c25614e4ff4e17b1c7e7c5"),
)
POLICIES=("base","curve","c0")
HORIZON=90
TARGET_SPEED=10.


def filename(s):
    return f"sd_training.tfrecord-00000-of-01000_{s}.pkl"


def manifest(dataset):
    dataset=Path(dataset).resolve()
    expected={"dataset_summary.pkl":SUMMARY_SHA,**{filename(s):h for s,h in SCENARIOS}}
    files={p.name for p in dataset.iterdir() if p.is_file()}
    check(files==set(expected),"unexpected or missing official dataset file")
    for name,h in expected.items():
        p=dataset/name
        check(not p.is_symlink() and sha(p)==h,"official scenario hash mismatch: "+name)
    return dict(source="official MetaDrive 0.4.3 assets Waymo examples",
        historical_examples=True,independent_final_holdout=False,
        dataset_summary_sha256=SUMMARY_SHA,
        scenarios=[dict(index=i,id=s,file=filename(s),sha256=h,recorded_frames=91,
            evaluation_max_steps=HORIZON) for i,(s,h) in enumerate(SCENARIOS)],
        reactive_traffic=False,target_speed_mps=TARGET_SPEED)


def worker(a):
    import _bootstrap
    import numpy as np
    import torch
    from metadrive import ScenarioEnv
    from src.agents.trainer import load_checkpoint
    from src.end_to_end.agent import EndToEndAgent
    from src.navigation.learned_route_adapter import LearnedRouteAdapterAgent
    from src.navigation.r1_temporal_authority import R1TemporalDrivingAgent
    from src.multi_agent.marl_env import make_parallel_env
    from src.evaluation.learned_adapter_metrics import EpisodeMetrics
    dataset=Path(a.dataset).resolve()
    m=manifest(dataset)
    check(a.lineage in PAIRS and (sha(a.base),sha(a.lateral))==PAIRS[a.lineage]
          and sha(a.c0)==C0_HASH[a.lineage],"frozen model hash mismatch")
    check(a.index in range(len(SCENARIOS)) and a.policy in POLICIES,"unknown experiment")
    expected=m["scenarios"][a.index]
    torch.set_num_threads(1)
    _,cfg,_=load_checkpoint(a.base)
    check(cfg.env.backend=="metadrive" and cfg.env.observation=="state"
          and cfg.env.num_agents==1 and cfg.env.dataset is None
          and abs(cfg.env.dt-.1)<1e-8,"unexpected frozen model config")
    ec=replace(cfg.env,dataset=str(dataset),max_steps=HORIZON,target_speed=TARGET_SPEED,
               route_assist=False,safety_supervisor=False,observation_noise=0.)
    if a.policy=="base":agent=EndToEndAgent(a.base)
    elif a.policy=="curve":agent=LearnedRouteAdapterAgent(a.base,a.lateral)
    else:agent=R1TemporalDrivingAgent(a.base,a.lateral,a.c0)
    env=make_parallel_env(ec)
    output=Path(a.output)
    check(not output.exists(),"existing worker output")
    output.mkdir(parents=True)
    try:
        obs,_=env.reset(seed=a.index)
        check(isinstance(env.env,ScenarioEnv) and env.env.config["reactive_traffic"] is False,
              "real ScenarioEnv recorded-background mode required")
        dm=env.env.engine.data_manager
        check(str(dm.current_scenario_id)==expected["id"]
              and dm.current_scenario_file_name==expected["file"]
              and dm.current_scenario_length==expected["recorded_frames"],
              "actual scenario identity/length mismatch")
        for _ in range(3):agent.predict(obs["agent0"])
        if hasattr(agent,"reset"):agent.reset()
        accumulator=EpisodeMetrics(a.index,"agent0")
        trace=[];finished=False
        for step in range(HORIZON):
            state=np.asarray(obs["agent0"],np.float32)
            start=time.perf_counter_ns()
            u=np.asarray(agent.predict(state),np.float32)
            latency=(time.perf_counter_ns()-start)/1e6
            check(u.shape==(2,) and np.isfinite(u).all() and (np.abs(u)<=1.000001).all(),
                  "invalid policy action")
            nxt,rew,term,trunc,info=env.step({"agent0":u})
            i=info["agent0"]
            check(i["backend"]=="metadrive" and i["scenario_seed"]==a.index
                  and not i["safety_intervention"] and not i["route_assist_intervention"]
                  and np.allclose(i["applied_action"],u,rtol=0,atol=1e-7),
                  "non-raw simulation action")
            diagnostics=getattr(agent,"last_diagnostics",{})
            check(not set(diagnostics).intersection(i),"diagnostic field collision")
            i.update(diagnostics)
            ended=bool(term["agent0"]);limited=bool(trunc["agent0"])
            # The evaluation window is limited to recorded transitions even
            # when ScenarioEnv allows extra steps after the recording.
            window_limit=step+1==HORIZON and not ended and not limited
            accumulator.update(rew["agent0"],i,ended,limited or window_limit,latency)
            trace.append(dict(step=step+1,action=u.tolist(),route_completion=float(i["route_completion"]),
                speed_mps=float(i["speed"]),lane_offset_m=float(i["lane_offset"]),
                jerk_mps3=float(i["jerk"]),lateral_jerk_mps3=float(i["lateral_jerk"]),
                collision=bool(i["collision"]),offroad=bool(i["out_of_road"]),
                minimum_front_ttc_s=i["risk"].get("ttc_s"),window_limit=window_limit))
            if ended or limited or window_limit:
                finished=True
                break
            obs={n:nxt[n] for n in env.agents}
        check(finished and trace,"no complete evaluation episode")
        episode=accumulator.result()
        score([episode])
        check(episode["steps"]==len(trace)<=HORIZON,"step count mismatch")
        write(output/"trace.json",trace)
        write(output/"result.json",dict(status="complete",lineage=a.lineage,policy=a.policy,
            scenario=expected,backend="metadrive",environment_class=type(env.env).__name__,
            reactive_traffic=False,base_sha256=sha(a.base),lateral_sha256=sha(a.lateral),
            c0_sha256=sha(a.c0),episode=episode,trace_sha256=sha(output/"trace.json"),
            real_world_steps=len(trace),validation_accessed=False,release_accessed=False))
        sys.stdout.flush();sys.stderr.flush();os._exit(0)
    finally:env.close()


def validate_result(root,row,lineage,policy,index,expected):
    check(row["status"]=="complete" and row["lineage"]==lineage and row["policy"]==policy
          and row["scenario"]==expected and row["environment_class"]=="ScenarioEnv"
          and row["backend"]=="metadrive" and row["reactive_traffic"] is False
          and row["validation_accessed"] is False and row["release_accessed"] is False
          and (row["base_sha256"],row["lateral_sha256"])==PAIRS[lineage]
          and row["c0_sha256"]==C0_HASH[lineage],"wrong scenario evaluation identity")
    ep=row["episode"]
    check(ep["seed"]==index and 0<ep["steps"]==row["real_world_steps"]<=HORIZON,"invalid episode length")
    score([ep])
    trace=read(root/"trace.json")
    check(sha(root/"trace.json")==row["trace_sha256"] and len(trace)==ep["steps"] and
          [x["step"] for x in trace]==list(range(1,ep["steps"]+1)),"missing or altered trace")
    check(any(x["collision"] for x in trace)==ep["collision"] and
          any(x["offroad"] for x in trace)==ep["out_of_road"],"trace/event mismatch")
    return ep


def run(a):
    baseline=Path(a.baseline).resolve();c0_root=Path(a.c0_root).resolve()
    base,lateral,c0,hashes=anchor_audit(baseline,c0_root,a.lineage)
    m=manifest(a.dataset)
    root=Path(a.output).resolve()
    if root.exists() and any(root.iterdir()):raise FileExistsError("choose empty output directory")
    root.mkdir(parents=True,exist_ok=True)
    check(a.policy in POLICIES,"wrong policy")
    report=dict(schema="r1_scenarionet_transfer_v1",status="running",lineage=a.lineage,
        policy=a.policy,hashes=hashes,c0_sha256=sha(c0),dataset_manifest=m,episodes=[],
        validation_accessed=False,release_accessed=False)
    write(root/"result.json",report)
    try:
        subprocess.run([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],
                       cwd=ROOT,check=True,timeout=180)
        doc=read(root/"doctor.json")
        check(doc["smoke_test"]=="passed" and doc["real_steps_executed"]>0
              and doc["metadrive"]["source_version"]==doc["metadrive"]["assets_version"]=="0.4.3",
              "real version-matched simulator required")
        for index,expected in enumerate(m["scenarios"]):
            out=root/f"scenario_{index}"
            cmd=[sys.executable,str(Path(__file__).resolve()),"--worker","--lineage",str(a.lineage),
                 "--policy",a.policy,"--index",str(index),"--dataset",str(Path(a.dataset).resolve()),
                 "--base",str(base),"--lateral",str(lateral),"--c0",str(c0),"--output",str(out)]
            with (root/f"scenario_{index}.log").open("w",encoding="utf-8") as log:
                subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=240,
                    env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
            row=read(out/"result.json")
            validate_result(out,row,a.lineage,a.policy,index,expected)
            report["episodes"].append(row)
            write(root/"result.json",report)
        report["metrics"]=score([r["episode"] for r in report["episodes"]])
        report["status"]="historical_examples_evaluated_not_promoted"
        write(root/"result.json",report)
        print(json.dumps(report["metrics"],indent=2))
    except Exception as exc:
        report.update(status="blocked_or_failed",error=str(exc))
        write(root/"result.json",report)
        raise


def summarize(paths):
    rows=[read(p) for p in paths]
    check(len(rows)==9 and {(r["lineage"],r["policy"]) for r in rows}=={(s,p) for s in PAIRS for p in POLICIES},
          "all nine transfer arms required")
    expected_manifest=rows[0]["dataset_manifest"]
    for r,path in zip(rows,paths):
        check(r["status"]=="historical_examples_evaluated_not_promoted" and
              r["dataset_manifest"]==expected_manifest and r["validation_accessed"] is False and
              r["release_accessed"] is False and len(r["episodes"])==3 and
              r["c0_sha256"]==C0_HASH[r["lineage"]],"incomplete transfer arm")
        eps=[validate_result(Path(path).parent/f"scenario_{i}",row,r["lineage"],r["policy"],i,
             expected_manifest["scenarios"][i]) for i,row in enumerate(r["episodes"])]
        check(score(eps)==r["metrics"],"summary metrics mismatch")
    aggregate={}
    for p in POLICIES:
        eps=[e["episode"] for r in rows if r["policy"]==p for e in r["episodes"]]
        aggregate[p]=score(eps)
        for key in ("jerk_rms_mps3","lateral_jerk_rms_mps3","stall_time_fraction","inference_p95_ms"):
            if all(key in e and isinstance(e[key],(int,float)) and math.isfinite(e[key]) for e in eps):
                aggregate[p]["mean_episode_"+key]=sum(e[key] for e in eps)/len(eps)
    return dict(status="historical_examples_comparison_complete",aggregate=aggregate,arms=rows,
        unique_recorded_scenarios=3,total_policy_rollouts=27,holdout_accessed=False,
        claim_boundary="same three historically exposed recorded scenes, ego closed loop and background replay; not independent final generalization or real-road safety")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset");p.add_argument("--baseline");p.add_argument("--c0-root")
    p.add_argument("--lineage",type=int,choices=PAIRS);p.add_argument("--policy",choices=POLICIES)
    p.add_argument("--output",required=True);p.add_argument("--summarize",nargs="+")
    p.add_argument("--worker",action="store_true");p.add_argument("--index",type=int)
    p.add_argument("--base");p.add_argument("--lateral");p.add_argument("--c0")
    a=p.parse_args()
    if a.worker:worker(a)
    elif a.summarize:
        r=summarize(a.summarize);write(a.output,r);print(json.dumps(r["aggregate"],indent=2))
    else:run(a)


if __name__=="__main__":
    main()
