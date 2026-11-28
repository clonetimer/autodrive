"""R1-04B/05B: explicit future risk forecasts on fixed real DAgger data."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from r1_authority_audit import sha
from run_r1_rebuild import read,write
from run_r1_curriculum_comparison import PAIRS,INIT,read_candidate
from run_r1_temporal_authority import frozen_rounds,MIXED_HASH
from run_r1_constrained_ppo import anchor_audit,C0_HASH
from summarize_r1_rebuild import check,STAGES

ROOT=Path(__file__).resolve().parents[1]
ARMS={"F":False,"FC":True}


def worker(args):
    import _bootstrap
    from src.navigation.r1_future_risk import FutureRiskAgent
    from src.evaluation.safety_suite import SafetySuiteSpec
    from src.evaluation.learned_adapter_evaluator import evaluate
    from evaluate_learned_route_suite import _env_for_model
    payload=json.loads(args.worker_spec)
    spec=SafetySuiteSpec(**{**payload,"seeds":tuple(payload["seeds"])})
    from src.evaluation.capability_suite import standard_capability_suite
    from src.evaluation.interaction_suite import interaction_stress_suite
    allowed=[s.to_dict() for f in (standard_capability_suite,interaction_stress_suite) for s in f("r1_rebuild_dev",3)]
    check(payload in allowed,"only fixed consumed development scenarios allowed")
    env=spec.env(_env_for_model(args.base,False,1.8,.68,False))
    check(not env.dataset and not env.safety_supervisor and not env.route_assist,"raw procedural evaluation only")
    agent=FutureRiskAgent(args.base,args.lateral,args.adapter)
    evaluate(lambda name,seed:agent,env,list(spec.seeds),output=args.output,label="r1_future_risk:"+spec.name)
    sys.stdout.flush();sys.stderr.flush();os._exit(0)


def evaluate_suite(root,suite,base,lateral,adapter):
    import _bootstrap
    from src.evaluation.capability_suite import standard_capability_suite
    from src.evaluation.interaction_suite import interaction_stress_suite
    from evaluate_learned_route_suite import _stage_request,_stage_committed,_merge,_terminate
    specs=(standard_capability_suite if suite=="capability" else interaction_stress_suite)("r1_rebuild_dev",3)
    directory=root/suite
    directory.mkdir()
    runtime=[]
    for spec in specs:
        out=directory/spec.name
        out.mkdir()
        expected=_stage_request(str(base),spec,False,1.8,.68,False,lateral_adapter=str(lateral),longitudinal_adapter=str(adapter))
        write(out/"stage_request.json",expected)
        cmd=[sys.executable,str(Path(__file__).resolve()),"--worker-spec",json.dumps(spec.to_dict()),
             "--base",str(base),"--lateral",str(lateral),"--adapter",str(adapter),"--output",str(out)]
        start=time.monotonic()
        with (out/"worker.log").open("w",encoding="utf-8") as log:
            p=subprocess.Popen(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,
                env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"},start_new_session=True)
            try:
                while p.poll() is None and time.monotonic()-start<240:
                    if _stage_committed(out,expected):
                        break
                    time.sleep(.2)
            finally:
                if p.poll() is None:
                    _terminate(p,grace=.5)
        ok=_stage_committed(out,expected)
        runtime.append(dict(stage=spec.name,elapsed_seconds=time.monotonic()-start,return_code=p.poll(),report_complete=ok))
        check(ok,f"incomplete evaluation: {out}")
    _merge(directory,specs,"r1_future_risk_authority",runtime)


def run(a):
    import _bootstrap
    import torch
    from src.agents.trainer import load_checkpoint
    from src.navigation.r1_future_risk import FutureRiskConfig,FutureRiskAdapter,save_future,LABELS
    from src.agents.r1_future_risk_fit import fit
    baseline=Path(a.baseline).resolve();mixed=Path(a.mixed).resolve()
    c0_root=Path(a.c0_root).resolve();root=Path(a.output).resolve()
    check(a.seed in PAIRS and a.arm in ARMS,"invalid experiment")
    base,lateral,c0,hashes=anchor_audit(baseline,c0_root,a.seed)
    _,cfg,_=load_checkpoint(base)
    check(abs(cfg.env.dt-.1)<1e-8,"forecast horizons require the archived 0.1 s world step")
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("choose empty output directory")
    root.mkdir(parents=True,exist_ok=True)
    report=dict(schema="r1_future_risk_comparison_v1",status="running",lineage=a.seed,arm=a.arm,
        condition_control=ARMS[a.arm],initialization_seed=INIT[a.seed],hashes=hashes,
        archived_mixed_sha256=MIXED_HASH[a.seed],c0_sha256=C0_HASH[a.seed],
        validation_accessed=False,release_accessed=False,rounds=[],suites={},
        labels=list(LABELS),dt_seconds=.1)
    write(root/"result.json",report)
    try:
        subprocess.run([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],
            cwd=ROOT,check=True,timeout=180)
        doctor=read(root/"doctor.json")
        check(doctor["smoke_test"]=="passed" and doctor["real_steps_executed"]>0 and
              doctor["metadrive"]["source_version"]==doctor["metadrive"]["assets_version"]=="0.4.3","real simulator required")
        torch.set_num_threads(2);torch.manual_seed(INIT[a.seed])
        model=None
        for i,(data,digest) in enumerate(frozen_rounds(mixed,a.seed)):
            if model is None:
                model=FutureRiskAdapter(FutureRiskConfig(state_dim=data["state"].shape[1],condition_control=ARMS[a.arm]))
            metrics=fit(model,data,40,INIT[a.seed]+i)
            check(metrics["diagnostic_holdout"]["steering_passthrough_max_abs_error"]==0,"steering changed")
            report["rounds"].append(dict(iteration=i,samples=len(data["state"]),dataset_sha256=digest,fit=metrics))
            write(root/"result.json",report)
        check(len(report["rounds"])==3,"three rounds required")
        adapter=root/"adapter.pt"
        artifact=save_future(adapter,model,base,lateral,
            dict(algorithm="r1_fixed_data_future_risk",lineage=a.seed,arm=a.arm),data)
        check(artifact["dataset_sha256"]==report["rounds"][-1]["dataset_sha256"],"model data mismatch")
        report["artifact"]=artifact
        for suite in STAGES:
            evaluate_suite(root,suite,base,lateral,adapter)
            old,bm=read_candidate(c0_root,suite,hashes,C0_HASH[a.seed])
            new,cm=read_candidate(root,suite,hashes,artifact["sha256"])
            check(set(old)==set(new),"paired scenario mismatch")
            report["suites"][suite]=dict(anchor=bm,candidate=cm,
                failure_to_success=sum(not old[k]["success"] and new[k]["success"] for k in new),
                success_to_failure=sum(old[k]["success"] and not new[k]["success"] for k in new))
            write(root/"result.json",report)
        report["status"]="development_evaluated_not_promoted"
        write(root/"result.json",report)
        print(json.dumps({**{k:v for k,v in report.items() if k!="rounds"},
            "forecast_holdout":report["rounds"][-1]["fit"]["diagnostic_holdout"]["forecast"]},indent=2))
    except Exception as exc:
        report.update(status="blocked_or_failed",error=str(exc))
        write(root/"result.json",report)
        raise


def summarize(paths):
    rows=[read(p) for p in paths]
    check(len(rows)==6 and {(r["lineage"],r["arm"]) for r in rows}=={(s,a) for s in PAIRS for a in ARMS},
          "all six forecast arms required")
    for r in rows:
        check(r["status"]=="development_evaluated_not_promoted" and r["condition_control"]==ARMS[r["arm"]]
              and r["validation_accessed"] is False and r["release_accessed"] is False
              and r["initialization_seed"]==INIT[r["lineage"]] and r["c0_sha256"]==C0_HASH[r["lineage"]]
              and (r["hashes"]["base"],r["hashes"]["lateral"])==PAIRS[r["lineage"]]
              and len(r["rounds"])==3,"wrong or incomplete arm")
    for s in PAIRS:
        check(len({tuple(rd["dataset_sha256"] for rd in r["rounds"]) for r in rows if r["lineage"]==s})==1,
              "unmatched training data")
    agg={}
    for arm in ARMS:
        group=[r for r in rows if r["arm"]==arm]
        agg[arm]={"suites":{suite:{k:sum(r["suites"][suite]["candidate"][k] for r in group)
                 for k in ("episodes","success","collision","offroad","catastrophic","world_steps")} for suite in STAGES},
                 "forecast_holdout_by_lineage":{str(r["lineage"]):r["rounds"][-1]["fit"]["diagnostic_holdout"]["forecast"] for r in group}}
    return dict(status="development_comparison_complete",aggregate=agg,arms=rows,holdout_accessed=False,
        claim_boundary="forecast diagnostics on held-aside training scenarios under teacher-mixed behavior; development closed loop is not formal holdout")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline");p.add_argument("--mixed");p.add_argument("--c0-root")
    p.add_argument("--seed",type=int,choices=PAIRS);p.add_argument("--arm",choices=ARMS)
    p.add_argument("--output",required=True);p.add_argument("--summarize",nargs="+")
    p.add_argument("--worker-spec");p.add_argument("--base");p.add_argument("--lateral");p.add_argument("--adapter")
    a=p.parse_args()
    if a.worker_spec:worker(a)
    elif a.summarize:
        r=summarize(a.summarize);write(a.output,r);print(json.dumps(r["aggregate"],indent=2))
    else:run(a)


if __name__=="__main__":
    main()
