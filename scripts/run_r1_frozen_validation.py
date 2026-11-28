"""R1 closeout: frozen candidate/control validation; no fitting or release access."""
from __future__ import annotations
import argparse
from dataclasses import replace
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time
from r1_authority_audit import sha
from run_r1_rebuild import read,write
from run_r1_curriculum_comparison import PAIRS,INIT,read_candidate
from run_r1_constrained_ppo import anchor_audit,C0_HASH
from summarize_r1_rebuild import check,score,STAGES
from run_r1_scale import audit_collection,paired

ROOT=Path(__file__).resolve().parents[1]
FROZEN={
    101:"4b1db33b831b4840c9f5ce7e63adc1915da08568b12698de67112aa8e7985422",
    202:"74ebb6157f89f4467745587429e3e4d75351b158108139677274df90accf1555",
    303:"58862f526b5bf94f034abbe50bc1a383704e30bc19a379ef495fdf43ee4f7c39",
}
CANONICAL=101
ARMS=("c0","mixed300")
PER_STAGE=20
BATCH=5
# Explicitly separated from the default interaction offset 50.
VALIDATION_DOMAIN=(53000,53179)
RELEASE_RESERVED=(54000,54314)


def protocol():
    return dict(schema="r1_frozen_validation_v1",candidate="mixed300_GPL",canonical_lineage=CANONICAL,
        lineages=list(FROZEN),candidate_sha256={str(k):v for k,v in FROZEN.items()},
        c0_sha256={str(k):v for k,v in C0_HASH.items()},validation_domain=list(VALIDATION_DOMAIN),
        release_reserved=list(RELEASE_RESERVED),per_stage=PER_STAGE,worker_batch=BATCH,
        release_per_stage=35,release_unique_scenarios=315,release_auto_execute=False,
        training_allowed=False,assists_allowed=False,
        gates=dict(standard_success=.98,interaction_success=.85,interaction_catastrophic=.05,
                   curve_success=.95,standard_route_completion=.98,interaction_route_completion=.98,
                   standard_lane_abs_error_m=.15,interaction_lane_abs_error_m=.15,
                   min_relative_speed=.90),
        requirement="all pooled and canonical absolute gates and matched nonregression; no best-seed selection")


def specs():
    import _bootstrap
    from src.evaluation.capability_suite import standard_capability_suite
    from src.evaluation.interaction_suite import interaction_stress_suite
    d={"capability":standard_capability_suite("r1_validation",PER_STAGE),
       "interaction":interaction_stress_suite("r1_validation",PER_STAGE,seed_offset=5*PER_STAGE)}
    seeds=[s for suite in d.values() for p in suite for s in p.seeds]
    check(seeds==list(range(VALIDATION_DOMAIN[0],VALIDATION_DOMAIN[1]+1)),"frozen validation domain mismatch")
    return d


def chunks(spec):
    for i in range(0,len(spec.seeds),BATCH):
        yield replace(spec,seeds=tuple(spec.seeds[i:i+BATCH]))


def audit_candidate(scale,seed,base,lateral,hashes):
    scale=Path(scale)
    r=read(scale/"comparison.json")
    p=scale/"train/iteration_2/adapter.pt"
    check(r["status"]=="development_evaluated_not_promoted" and r["lineage"]==seed and
          r["mode"]=="mixed" and r["budget"]==300 and r["initialization_seed"]==INIT[seed] and
          r["hashes"]==hashes and r["validation_accessed"] is False and r["release_accessed"] is False and
          r["adapter_sha256"]==sha(p)==FROZEN[seed],"wrong frozen candidate")
    training=read(scale/"train/result.json")
    audit=audit_collection(scale/"train",training,seed,"mixed",300,hashes)
    check(audit==r["rounds"] and audit[-1]["adapter_sha256"]==FROZEN[seed],"candidate collection mismatch")
    for suite in STAGES:
        _,m=read_candidate(scale,suite,hashes,FROZEN[seed])
        check(m==r["suites"][suite],"candidate development metrics mismatch")
    return p


def worker(a):
    import _bootstrap
    from src.evaluation.safety_suite import SafetySuiteSpec
    from evaluate_learned_route_suite import _env_for_model
    from src.navigation.r1_temporal_authority import R1TemporalDrivingAgent
    from src.navigation.gated_longitudinal_adapter import GatedFactorizedDrivingAgent
    from src.evaluation.learned_adapter_evaluator import evaluate
    check(a.seed in FROZEN and a.arm in ARMS and (sha(a.base),sha(a.lateral))==PAIRS[a.seed],
          "wrong frozen model pair")
    expected=C0_HASH[a.seed] if a.arm=="c0" else FROZEN[a.seed]
    check(sha(a.adapter)==expected,"wrong frozen adapter")
    payload=json.loads(a.worker_spec)
    allowed=[c.to_dict() for suite in specs().values() for s in suite for c in chunks(s)]
    check(payload in allowed,"only registered validation batches permitted")
    spec=SafetySuiteSpec(**{**payload,"seeds":tuple(payload["seeds"])})
    cfg=spec.env(_env_for_model(a.base,False,1.8,.68,False))
    check(not cfg.dataset and not cfg.safety_supervisor and not cfg.route_assist,"raw procedural validation required")
    cls=R1TemporalDrivingAgent if a.arm=="c0" else GatedFactorizedDrivingAgent
    agent=cls(a.base,a.lateral,a.adapter)
    evaluate(lambda name,seed:agent,cfg,list(spec.seeds),output=a.output,label="r1_frozen:"+a.arm)
    sys.stdout.flush();sys.stderr.flush();os._exit(0)


def verify_batch(out,spec,hashes,adapter_hash):
    from summarize_r1_rebuild import audit_episode
    request=read(out/"stage_request.json");complete=read(out/"evaluation.complete.json")
    r=read(out/"evaluation.json");e=r["env_config"]
    check(request["spec"]==spec.to_dict() and request["model_sha256"]==hashes["base"]
          and request["lateral_adapter_sha256"]==hashes["lateral"]
          and request["longitudinal_adapter_sha256"]==adapter_hash
          and request["steering_adapter_sha256"] is None and request["route_assist"] is False
          and request["supervised"] is False,"wrong stage request")
    check(complete["status"]=="complete" and complete["episodes"]==len(spec.seeds) and
          r["backend"]=="metadrive" and r["observation"]=="state" and e["route_assist"] is False and
          e["safety_supervisor"] is False and not e["dataset"] and r["seeds"]==list(spec.seeds) and
          e["metadrive_map"]==spec.metadrive_map and e["target_speed"]==spec.target_speed and
          e["metadrive_traffic_density"]==spec.traffic_density and e["max_steps"]==spec.max_steps,
          "wrong actual environment or incomplete evaluation")
    episodes=r["episodes"]
    check(len(episodes)==len(spec.seeds) and {x["seed"] for x in episodes}==set(spec.seeds)
          and sum(x["steps"] for x in episodes)==r["world_steps"]==complete["world_steps"],
          "missing/duplicate episodes or steps")
    for ep in episodes:
        audit_episode(ep)
        for key in ("jerk_rms_mps3","stall_time_fraction","inference_p95_ms"):
            check(isinstance(ep[key],(int,float)) and math.isfinite(ep[key]),"missing comfort/efficiency metric")
    return [{**ep,"suite_stage":spec.name} for ep in episodes]


def run(a):
    import _bootstrap
    from evaluate_learned_route_suite import _stage_request,_stage_committed,_terminate
    check(a.seed in FROZEN and a.arm in ARMS,"invalid arm")
    baseline=Path(a.baseline).resolve();c0_root=Path(a.c0_root).resolve()
    base,lateral,c0,hashes=anchor_audit(baseline,c0_root,a.seed)
    candidate=audit_candidate(a.scale,a.seed,base,lateral,hashes)
    adapter=c0 if a.arm=="c0" else candidate
    root=Path(a.output).resolve()
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("choose an empty validation output")
    root.mkdir(parents=True,exist_ok=True)
    report=dict(schema="r1_frozen_validation_arm_v1",status="running",lineage=a.seed,arm=a.arm,
        protocol=protocol(),hashes=hashes,adapter_sha256=sha(adapter),validation_accessed=False,
        release_accessed=False,training_performed=False,suites={},batches=[])
    write(root/"result.json",report)
    try:
        subprocess.run([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],
                       cwd=ROOT,check=True,timeout=180)
        d=read(root/"doctor.json")
        check(d["smoke_test"]=="passed" and d["real_steps_executed"]>0 and
              d["metadrive"]["source_version"]==d["metadrive"]["assets_version"]=="0.4.3","real simulator required")
        # Copy only the frozen runtime stack, not raw training data. This
        # portable archive is a research candidate, not an offline installer.
        models=root/"models"
        models.mkdir()
        for path,name in ((base,"base.pt"),(lateral,"curve.pt"),(adapter,"longitudinal.pt")):
            shutil.copyfile(path,models/name)
            check(sha(path)==sha(models/name),"exported checkpoint mismatch")
        report["validation_accessed"]=True
        write(root/"result.json",report)
        for suite,all_specs in specs().items():
            episodes=[]
            for full in all_specs:
                for j,spec in enumerate(chunks(full)):
                    out=root/suite/full.name/f"batch_{j}"
                    out.mkdir(parents=True)
                    request=_stage_request(str(base),spec,False,1.8,.68,False,lateral_adapter=str(lateral),longitudinal_adapter=str(adapter))
                    write(out/"stage_request.json",request)
                    command=[sys.executable,str(Path(__file__).resolve()),"--worker-spec",json.dumps(spec.to_dict()),
                             "--seed",str(a.seed),"--arm",a.arm,"--base",str(base),"--lateral",str(lateral),
                             "--adapter",str(adapter),"--output",str(out)]
                    start=time.monotonic()
                    with (out/"worker.log").open("w",encoding="utf-8") as log:
                        proc=subprocess.Popen(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,
                            env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"},start_new_session=True)
                        try:
                            while proc.poll() is None and time.monotonic()-start<300:
                                if _stage_committed(out,request):break
                                time.sleep(.2)
                        finally:
                            if proc.poll() is None:_terminate(proc,grace=.5)
                    check(_stage_committed(out,request),"incomplete validation batch "+str(out))
                    episodes.extend(verify_batch(out,spec,hashes,sha(adapter)))
                    report["batches"].append(dict(path=str(out.relative_to(root)),elapsed_seconds=time.monotonic()-start,
                        evaluation_sha256=sha(out/"evaluation.json"),failure_trace_sha256=sha(out/"failure_traces.json")))
                    write(root/"result.json",report)
            report["suites"][suite]=dict(episodes=episodes,metrics=score(episodes))
            write(root/"result.json",report)
        check(sum(len(x["episodes"]) for x in report["suites"].values())==180,"validation budget mismatch")
        report["status"]="validation_evaluated_not_promoted"
        write(root/"result.json",report)
        print(json.dumps({s:v["metrics"] for s,v in report["suites"].items()},indent=2))
    except Exception as exc:
        report.update(status="blocked_or_failed",error=str(exc));write(root/"result.json",report);raise


def decision(control,candidate):
    """Matched aggregate or canonical gate; exact integer counts, no rounding."""
    gates=protocol()["gates"];checks={}
    cm={s:score(candidate[s]) for s in STAGES}
    bm={s:score(control[s]) for s in STAGES}
    for suite in STAGES:
        q=cm[suite];b=bm[suite];n=q["episodes"]
        checks[suite+"_absolute_success"]=q["success"]/n>=gates["standard_success" if suite=="capability" else "interaction_success"]
        checks[suite+"_success_nonregression"]=q["success"]>=b["success"]
        checks[suite+"_catastrophic_nonregression"]=q["catastrophic"]<=b["catastrophic"]
        checks[suite+"_route_completion"]=q["mean_route_completion"]>=gates["standard_route_completion" if suite=="capability" else "interaction_route_completion"]
        checks[suite+"_lane_error"]=q["mean_lane_abs_error_m"]<=gates["standard_lane_abs_error_m" if suite=="capability" else "interaction_lane_abs_error_m"]
        checks[suite+"_speed_floor"]=q["mean_avg_speed_mps"]>=gates["min_relative_speed"]*b["mean_avg_speed_mps"]
    q=cm["interaction"]
    checks["interaction_absolute_catastrophic"]=q["catastrophic"]/q["episodes"]<=gates["interaction_catastrophic"]
    curve=[r for r in candidate["capability"] if r["suite_stage"]=="curve_tracking"]
    checks["curve_absolute_success"]=bool(curve) and sum(r["success"] for r in curve)/len(curve)>=gates["curve_success"]
    checks["standard_zero_curve_catastrophic"]=not any(r["collision"] or r["out_of_road"] for r in curve)
    return dict(passed=all(checks.values()),checks=checks,candidate=cm,control=bm)


def summarize(paths):
    rows=[read(p) for p in paths]
    check(len(rows)==6 and {(r["lineage"],r["arm"]) for r in rows}=={(s,a) for s in FROZEN for a in ARMS},
          "all six frozen arms required")
    expected={s:set(range(53000,53100)) if s=="capability" else set(range(53100,53180)) for s in STAGES}
    results={}
    for r,path in zip(rows,paths):
        seed,arm=r["lineage"],r["arm"]
        h=C0_HASH[seed] if arm=="c0" else FROZEN[seed]
        check(r["status"]=="validation_evaluated_not_promoted" and r["protocol"]==protocol()
              and r["validation_accessed"] is True and r["release_accessed"] is False and
              r["training_performed"] is False and r["adapter_sha256"]==h
              and (r["hashes"]["base"],r["hashes"]["lateral"])==PAIRS[seed],"wrong frozen validation record")
        root=Path(path).parent
        check(len(r["batches"])==36 and len({b["path"] for b in r["batches"]})==36,"missing or repeated validation batch")
        for b in r["batches"]:
            p=(root/b["path"]).resolve()
            check(p.is_relative_to(root.resolve()) and sha(p/"evaluation.json")==b["evaluation_sha256"]
                  and sha(p/"failure_traces.json")==b["failure_trace_sha256"],"batch evidence mismatch")
        for suite in STAGES:
            ep=r["suites"][suite]["episodes"]
            check(len(ep)==len(expected[suite]) and {x["seed"] for x in ep}==expected[suite]
                  and score(ep)==r["suites"][suite]["metrics"],"wrong validation episode set")
            for i,stage in enumerate(STAGES[suite]):
                first=(53000 if suite=="capability" else 53100)+i*PER_STAGE
                check({x["seed"] for x in ep if x["suite_stage"]==stage}==set(range(first,first+PER_STAGE)),
                      "wrong validation stage")
        results[seed,arm]=r
    per_lineage={}
    for seed in FROZEN:
        old={s:results[seed,"c0"]["suites"][s]["episodes"] for s in STAGES}
        new={s:results[seed,"mixed300"]["suites"][s]["episodes"] for s in STAGES}
        per_lineage[str(seed)]=decision(old,new)
        per_lineage[str(seed)]["paired"]={s:paired({(e["suite_stage"],e["seed"]):e for e in old[s]},
                                                   {(e["suite_stage"],e["seed"]):e for e in new[s]}) for s in STAGES}
    all_old={s:[e for seed in FROZEN for e in results[seed,"c0"]["suites"][s]["episodes"]] for s in STAGES}
    all_new={s:[e for seed in FROZEN for e in results[seed,"mixed300"]["suites"][s]["episodes"]] for s in STAGES}
    pooled=decision(all_old,all_new)
    # 180 unique scene IDs, 540 per policy; do not treat repeated lineages
    # as independent scene draws. Bootstrap scenario clusters, paired by seed.
    import random
    rng=random.Random(20261128)
    paired_ci={}
    for suite in STAGES:
        ids=sorted(expected[suite])
        delta={s:statistics.fmean(int(next(e["success"] for e in results[k,"mixed300"]["suites"][suite]["episodes"] if e["seed"]==s))-
            int(next(e["success"] for e in results[k,"c0"]["suites"][suite]["episodes"] if e["seed"]==s)) for k in FROZEN) for s in ids}
        boot=sorted(statistics.fmean(delta[s] for s in rng.choices(ids,k=len(ids))) for _ in range(2000))
        paired_ci[suite]=dict(mean_success_difference=statistics.fmean(delta.values()),cluster_bootstrap_ci95=[boot[49],boot[1949]],clusters=len(ids))
    passed=pooled["passed"] and per_lineage[str(CANONICAL)]["passed"]
    return dict(status="validation_complete",protocol=protocol(),pooled=pooled,per_lineage=per_lineage,
        paired_scenario_cluster_ci95=paired_ci,validation_unique_scenarios=180,
        total_rollouts=1080,eligible_for_separately_frozen_release=passed,
        release_accessed=False,release_started=False,
        claim_boundary="paired procedural validation; not release certification; no retuning on these scenes",
        arms=rows)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline");p.add_argument("--c0-root");p.add_argument("--scale")
    p.add_argument("--seed",type=int,choices=FROZEN);p.add_argument("--arm",choices=ARMS)
    p.add_argument("--output",required=True);p.add_argument("--summarize",nargs="+")
    p.add_argument("--worker-spec");p.add_argument("--base");p.add_argument("--lateral");p.add_argument("--adapter")
    p.add_argument("--plan-only",action="store_true")
    a=p.parse_args()
    if a.plan_only:write(a.output,protocol());print(json.dumps(protocol(),indent=2))
    elif a.worker_spec:worker(a)
    elif a.summarize:
        r=summarize(a.summarize);write(a.output,r)
        print(json.dumps({k:v for k,v in r.items() if k!="arms"},indent=2))
    else:run(a)


if __name__=="__main__":
    main()
