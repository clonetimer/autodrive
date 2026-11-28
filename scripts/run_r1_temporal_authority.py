"""R1-04A/05A: matched offline refits on actual R1-03 mixed DAgger trajectories.

This is an architectural comparison under fixed data exposure, not a fresh
on-policy DAgger experiment. Evaluate only the consumed development domain.
"""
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
from run_r1_curriculum_comparison import PAIRS,INIT,verify_pair,read_candidate
from summarize_r1_rebuild import check,STAGES

ROOT=Path(__file__).resolve().parents[1]
ARMS={"C0":(False,False),"T":(True,False),"E":(False,True),"TE":(True,True)}
MIXED_HASH={
    101:"1ab4fa7c83a6070d66bc2bac98a734183060e62d509771116aacfa0ce08ee8dd",
    202:"7798c53ba6dbd4b3f3be7289c3507fdc9f11441534a92664d0dc8ae59262c631",
    303:"6449e6e7f83636c3a9c6bbc2db3516ae699ec972d0d1d2c522cf107b2c59629c",
}


def frozen_rounds(mixed,seed):
    import numpy as np
    import _bootstrap
    from train_gated_longitudinal_adapter import _concat
    from src.navigation.gated_longitudinal_adapter import _dataset_fingerprint
    from run_r1_curriculum import round_specs,batches,verify_summary,BETAS
    mixed=Path(mixed)
    r=read(mixed/"comparison.json")
    check(r["status"]=="development_evaluated_not_promoted" and r["lineage"]==seed and r["mode"]=="mixed"
          and r["budget"]==60 and r["initialization_seed"]==INIT[seed] and r["validation_accessed"] is False and r["release_accessed"] is False,
          "wrong archived mixed arm")
    check((r["hashes"]["base"],r["hashes"]["lateral"])==PAIRS[seed] and r["longitudinal_sha256"]==MIXED_HASH[seed],
          "wrong archived model identity")
    root=mixed/"train"
    result=read(root/"result.json")
    check(result["mode"]=="mixed" and result["collected_episodes"]==60 and result["training_seed"]==INIT[seed]
          and result["final_artifact"]["sha256"]==MIXED_HASH[seed] and sha(root/"iteration_2/adapter.pt")==MIXED_HASH[seed],
          "wrong archived training result")
    paths=[];seen=set()
    check(len(result["rounds"])==3,"expected three frozen rounds")
    for i,rd in enumerate(result["rounds"]):
        specs=round_specs(60,"mixed",i)
        check(rd["iteration"]==i and rd["allocation"]==specs,"frozen allocation mismatch")
        expected=list(batches(specs))
        check(len(rd["collection"])==len(expected),"missing worker record")
        for (name,spec),record in zip(expected,rd["collection"]):
            p=root/f"iteration_{i}"/f"{name}.npz"
            meta=p.with_suffix(".json")
            check(record["spec"]==spec and sha(p)==record["data_sha256"] and sha(meta)==record["metadata_sha256"],"frozen worker hash mismatch")
            summary=read(meta)
            check(summary==record["summary"],"metadata mismatch")
            verify_summary(summary,spec,BETAS[i],i==0)
            with np.load(p,allow_pickle=False) as data:
                s=data["seed"];steps=data["step"]
                check(set(s.tolist())==set(spec["seeds"]) and len(s)==summary["samples"] and not seen.intersection(spec["seeds"]),"scenario mismatch")
                for episode in spec["seeds"]:
                    st=steps[s==episode]
                    check(np.array_equal(st,np.arange(len(st))),"incomplete episode")
            seen.update(spec["seeds"])
            paths.append(p)
        data=_concat(paths)
        check(_dataset_fingerprint(data)==rd["artifact"]["dataset_sha256"] and len(data["state"])==rd["cumulative_transitions"],"dataset fingerprint mismatch")
        yield data,rd["artifact"]["dataset_sha256"]
    check(len(seen)==60 and len(data["state"])==r["training_transitions"],"frozen budget mismatch")


def worker(args):
    import _bootstrap
    from src.navigation.r1_temporal_authority import R1TemporalDrivingAgent
    from src.evaluation.safety_suite import SafetySuiteSpec
    from src.evaluation.learned_adapter_evaluator import evaluate
    from evaluate_learned_route_suite import _env_for_model
    payload=json.loads(args.worker_spec)
    spec=SafetySuiteSpec(**{**payload,"seeds":tuple(payload["seeds"])})
    check(all(57000<=s<=57399 for s in spec.seeds),"development domain only")
    env=spec.env(_env_for_model(args.base,False,1.8,.68,False))
    check(not env.dataset and not env.safety_supervisor and not env.route_assist,"raw procedural evaluation only")
    agent=R1TemporalDrivingAgent(args.base,args.lateral,args.adapter)
    evaluate(lambda name,seed:agent,env,list(spec.seeds),output=args.output,label="r1_temporal:"+spec.name)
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
    _merge(directory,specs,"r1_temporal_authority",runtime)


def run(a):
    import _bootstrap
    import torch
    from train_gated_longitudinal_adapter import _fit
    from src.navigation.r1_temporal_authority import R1AuthorityConfig,R1TemporalAuthorityAdapter,save_r1_adapter
    baseline=Path(a.baseline).resolve();mixed=Path(a.mixed).resolve();root=Path(a.output).resolve()
    check(a.seed in PAIRS and a.arm in ARMS,"invalid experiment")
    base=baseline/"capability/model.pt";lateral=baseline/"curve/curve_route_adapter.pt"
    audited=verify_pair(baseline,base,lateral)
    check(audited["seed"]==a.seed,"wrong lineage")
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("choose empty output directory")
    root.mkdir(parents=True,exist_ok=True)
    temporal,empty=ARMS[a.arm]
    report=dict(schema="r1_temporal_authority_comparison_v1",status="running",lineage=a.seed,arm=a.arm,
        temporal_neighbors=temporal,separate_empty_gate=empty,initialization_seed=INIT[a.seed],
        hashes=audited["hashes"],archived_mixed_sha256=MIXED_HASH[a.seed],
        validation_accessed=False,release_accessed=False,rounds=[],suites={})
    write(root/"result.json",report)
    try:
        subprocess.run([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],
            cwd=ROOT,check=True,timeout=180)
        doctor=read(root/"doctor.json")
        check(doctor["smoke_test"]=="passed" and doctor["real_steps_executed"]>0 and
              doctor["metadrive"]["source_version"]==doctor["metadrive"]["assets_version"]=="0.4.3","real simulator required")
        torch.set_num_threads(2)
        torch.manual_seed(INIT[a.seed])
        model=None
        for i,(data,digest) in enumerate(frozen_rounds(mixed,a.seed)):
            if model is None:
                model=R1TemporalAuthorityAdapter(R1AuthorityConfig(state_dim=data["state"].shape[1],
                    temporal_neighbors=temporal,separate_empty_gate=empty))
            fit=_fit(model,data,40,3e-4,512,INIT[a.seed]+i,.25)
            check(fit["diagnostic_holdout"]["steering_passthrough_max_abs_error"]==0,"steering changed")
            report["rounds"].append(dict(iteration=i,samples=len(data["state"]),dataset_sha256=digest,fit=fit))
            write(root/"result.json",report)
        check(len(report["rounds"])==3,"all three rounds required")
        adapter=root/"adapter.pt"
        artifact=save_r1_adapter(adapter,model,base,lateral,
            dict(algorithm="r1_matched_frozen_data_refit",lineage=a.seed,arm=a.arm,initialization_seed=INIT[a.seed]),data)
        check(artifact["dataset_sha256"]==report["rounds"][-1]["dataset_sha256"],"model data mismatch")
        report["artifact"]=artifact
        for suite in STAGES:
            evaluate_suite(root,suite,base,lateral,adapter)
            old,bm=read_candidate(mixed,suite,audited["hashes"],MIXED_HASH[a.seed])
            new,cm=read_candidate(root,suite,audited["hashes"],artifact["sha256"])
            check(set(old)==set(new),"paired scenario mismatch")
            report["suites"][suite]={"archived_mixed":bm,"candidate":cm,
                "failure_to_success":sum(not old[k]["success"] and new[k]["success"] for k in new),
                "success_to_failure":sum(old[k]["success"] and not new[k]["success"] for k in new)}
            write(root/"result.json",report)
        report["status"]="development_evaluated_not_promoted"
        write(root/"result.json",report)
        print(json.dumps({k:v for k,v in report.items() if k!="rounds"},indent=2))
    except Exception as exc:
        report.update(status="blocked_or_failed",error=str(exc))
        write(root/"result.json",report)
        raise


def summarize(paths):
    rows=[read(p) for p in paths]
    expected={(s,a) for s in PAIRS for a in ARMS}
    check(len(rows)==len(expected) and {(r["lineage"],r["arm"]) for r in rows}==expected,"all twelve arms required")
    for r in rows:
        check(r["status"]=="development_evaluated_not_promoted" and r["validation_accessed"] is False and r["release_accessed"] is False and
              (r["temporal_neighbors"],r["separate_empty_gate"])==ARMS[r["arm"]] and r["initialization_seed"]==INIT[r["lineage"]] and
              (r["hashes"]["base"],r["hashes"]["lateral"])==PAIRS[r["lineage"]] and len(r["rounds"])==3,"incomplete arm")
    for seed in PAIRS:
        matched=[r for r in rows if r["lineage"]==seed]
        check(len({tuple(rd["dataset_sha256"] for rd in r["rounds"]) for r in matched})==1,"unmatched training data")
    agg={}
    for arm in ARMS:
        agg[arm]={suite:{k:sum(r["suites"][suite]["candidate"][k] for r in rows if r["arm"]==arm)
            for k in ("episodes","success","collision","offroad","catastrophic","world_steps")} for suite in STAGES}
    return dict(status="development_comparison_complete",arms=rows,aggregate=agg,holdout_accessed=False,
        claim_boundary="same archived collection data, 27 development scenarios, no promotion")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline");p.add_argument("--mixed")
    p.add_argument("--seed",type=int,choices=PAIRS);p.add_argument("--arm",choices=ARMS)
    p.add_argument("--output",required=True);p.add_argument("--summarize",nargs="+")
    p.add_argument("--worker-spec");p.add_argument("--base");p.add_argument("--lateral");p.add_argument("--adapter")
    a=p.parse_args()
    if a.worker_spec:
        worker(a)
    elif a.summarize:
        r=summarize(a.summarize);write(a.output,r);print(json.dumps(r["aggregate"],indent=2))
    else:
        run(a)


if __name__=="__main__":
    main()
