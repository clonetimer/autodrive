"""SOTA-R1/02 — full-action BC, DAgger and archive-matched imitation.

BC/DAgger receive equal 32k actual simulator steps and labels from the same
frozen lateral+SafetySupervisor teacher. Archive refit reuses exactly the
historical mixed300 collection: no new interaction or teacher query.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
import numpy as np
from run_r1_rebuild import read,write
from r1_authority_audit import sha
from run_r1_curriculum import round_specs,batches
from run_r1_curriculum_comparison import PAIRS
from run_r1_frozen_validation import FROZEN,audit_candidate
from run_sota_sb3 import SEEDS,profile_plan,eval_specs,config,verify_eval,verify_r1
from summarize_r1_rebuild import check,score,STAGES

ROOT=Path(__file__).resolve().parents[1]
METHODS=("bc","dagger","archive300")
ROUNDS=3
BUDGET=32000
STEPS=(1000,1000,1200)
BUDGET_ROUNDS={32000:STEPS,100000:(3125,3125,3750),200000:(6250,6250,7500)}


def active_methods(budget):
    check(budget in BUDGET_ROUNDS,"unregistered imitation budget")
    return METHODS if budget==BUDGET else METHODS[:2]
BETA=(1.,.5,.2)
ARCHIVED_STEPS={101:133501,202:131361,303:131244}
STAGE01_JSON_SHA="ce9d1689636d45c6c2fd7f7193a938a60a5094279289152d0a6bb25b0f5285c6"


def plan(seed,rnd,profile,budget=BUDGET):
    active_methods(budget)
    check(seed in SEEDS and rnd in range(3) and profile in range(10),"unregistered collection arm")
    p=profile_plan(seed,profile)
    pool=p["seed_pool"]
    lo,hi=((0,30),(30,60),(60,100))[rnd]
    return {**p,"seed_pool":pool[lo:hi],"steps":BUDGET_ROUNDS[budget][rnd],"round":rnd,"profile":profile}


def beta_for(method,rnd):
    check(method in METHODS[:2] and rnd in range(3),"invalid online imitation method")
    return 1. if method=="bc" else BETA[rnd]


def protocol(budget=BUDGET):
    p=dict(schema="sota_r1_imitation_v1",methods=list(active_methods(budget)),seeds=list(SEEDS),
        teacher="frozen rebuilt base+curve, pre-step stateful SafetySupervisor (ttc=1.8,risk=.68)",
        teacher_hashes={str(k):list(v) for k,v in PAIRS.items()},state_dim=62,
        train_domain=[61000,63999],dev_domain=[64000,64026],final_reserved=[65000,65314],
        rounds=3,round_steps=list(BUDGET_ROUNDS[budget]),bc_beta=[1.,1.,1.],dagger_beta=list(BETA),
        dagger_mixture="Bernoulli teacher/learner full-action selection per step",
        budget_world_steps=budget,teacher_calls_per_online_arm=budget,
        network=[128,128],epochs_per_round=40,batch_size=512,lr=.0003,
        archive300_source_run=46142768852,archive300_transition_counts={str(k):v for k,v in ARCHIVED_STEPS.items()},
        archive300_fit_split="same seed-disjoint _split_indices as GPL",new_teacher_calls_archive300=0,
        prior_matrix_sha256=STAGE01_JSON_SHA,final_accessed=False,r1_holdout_accessed=False)
    if budget!=BUDGET:
        for key in ("archive300_source_run","archive300_transition_counts","archive300_fit_split","new_teacher_calls_archive300","prior_matrix_sha256"):
            p.pop(key)
        p.update(schema="sota_r1_imitation_budget_v2",final_reserved=[65000,65599],
            initialization="independent from scratch per budget",archive_refit="reuse previous receipt, do not retrain",
            fit_budget="fixed 40 epochs per round; gradient updates scale with labels and are recorded")
    return p


def dataset_digest(arrays):
    h=hashlib.sha256()
    for k in sorted(arrays):
        a=np.ascontiguousarray(arrays[k])
        h.update(k.encode());h.update(str(a.shape).encode());h.update(str(a.dtype).encode());h.update(a.tobytes())
    return h.hexdigest()


def validate_data(d,p,method):
    n=p["steps"]
    for key,shape in (("state",(n,62)),("target",(n,2)),("student",(n,2)),("executed",(n,2)),
                      ("seed",(n,)),("episode",(n,)),("step",(n,)),("used_teacher",(n,)),("intervened",(n,))):
        check(key in d and d[key].shape==shape and np.isfinite(d[key]).all(),"missing or invalid collection array "+key)
    check(set(d["seed"].tolist()).issubset(p["seed_pool"]),"training seed contamination")
    check(d["used_teacher"].dtype==np.bool_ and d["intervened"].dtype==np.bool_,"invalid label flags")
    mask=d["used_teacher"]
    check(np.array_equal(d["executed"][mask],d["target"][mask])
          and np.array_equal(d["executed"][~mask],d["student"][~mask]),"executed action provenance mismatch")
    check((np.abs(d["executed"])<=1.000001).all() and (np.abs(d["target"])<=1.000001).all(),"unbounded action")
    if beta_for(method,p["round"])==1.:check(bool(mask.all()),"teacher-only round mismatch")
    ids=np.unique(d["episode"])
    check(np.array_equal(ids,np.arange(len(ids))),"episode index gap")
    for e in ids:
        ix=d["episode"]==e
        check(len(set(d["seed"][ix].tolist()))==1 and np.array_equal(d["step"][ix],np.arange(ix.sum())),
              "incomplete/duplicate episode steps")
    return len(ids)


def collect(a):
    import _bootstrap
    import torch
    from src.agents.sota_env import SotaGymEnv
    from src.navigation.learned_route_adapter import LearnedRouteAdapterAgent
    from src.navigation.sota_imitation import ImitationActor,load_actor
    from src.safety.supervisor import SafetySupervisor
    p=plan(a.seed,a.round,a.profile,a.budget);beta=beta_for(a.method,a.round)
    base,lateral,_=verify_r1(a.models,a.seed)
    torch.set_num_threads(1);torch.manual_seed(30000+a.seed)
    if a.round==0:
        check(a.previous is None,"initial round must start fresh")
        student=ImitationActor();student.eval()
    else:
        student,_=load_actor(a.previous,a.seed,a.method,PAIRS[a.seed],a.round-1)
    teacher=LearnedRouteAdapterAgent(base,lateral)
    safety=SafetySupervisor(ttc_threshold_s=1.8,risk_threshold=.68)
    e=config(a.seed,p["map"],p["density"],p["speed"],p["horizon"])
    env=SotaGymEnv(e,p["seed_pool"],p["steps"])
    rng=np.random.default_rng(a.seed+10000*a.round+100*a.profile)
    rows={k:[] for k in ("state","target","student","executed","seed","episode","step","used_teacher","intervened")}
    try:
        state,info=env.reset();teacher.reset();safety.reset()
        episode=0;step=0
        while env.world_steps<p["steps"]:
            lateral_action=teacher.predict(state,deterministic=True)
            decision=safety.decide(lateral_action,env.env._last_snapshots["agent0"])
            target=np.asarray(decision.applied,np.float32)
            check(target[0]==lateral_action[0],"teacher changed frozen steering")
            proposed=student.predict(state)
            use=bool(rng.random()<beta)
            action=target if use else proposed
            for k,v in zip(rows,(state.copy(),target.copy(),proposed.copy(),action.copy(),
                    info["scenario_seed"],episode,step,use,bool(decision.intervened))):
                rows[k].append(v)
            state,_,term,trunc,info=env.step(action)
            step+=1
            if (term or trunc) and env.world_steps<p["steps"]:
                state,info=env.reset();teacher.reset();safety.reset()
                episode+=1;step=0
        d={k:np.asarray(v,dtype=np.bool_ if k in ("used_teacher","intervened") else np.int64 if k in ("seed","episode","step") else np.float32) for k,v in rows.items()}
        count=validate_data(d,p,a.method)
        check(env.world_steps==p["steps"] and len(env.episodes)==count
              and sum(x["steps"] for x in env.episodes)==p["steps"],"actual simulator count mismatch")
        path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True)
        np.savez_compressed(path,**d)
        write(path.with_suffix(".json"),dict(status="complete",plan=p,lineage=a.seed,method=a.method,beta=beta,
            teacher_hashes=list(PAIRS[a.seed]),previous_sha256=sha(a.previous) if a.previous else None,
            samples=len(d["state"]),teacher_calls=len(d["target"]),teacher_executed_steps=int(d["used_teacher"].sum()),
            teacher_interventions=int(d["intervened"].sum()),world_steps=env.world_steps,
            episodes=env.episodes,data_sha256=sha(path)))
        sys.stdout.flush();sys.stderr.flush();os._exit(0)
    finally:env.close()


def eval_worker(a):
    import _bootstrap
    from src.navigation.sota_imitation import load_actor
    from src.evaluation.learned_adapter_evaluator import evaluate
    from src.evaluation.safety_suite import SafetySuiteSpec
    payload=json.loads(a.eval_spec)
    check(payload in [s.to_dict() for v in eval_specs().values() for s in v],"unregistered evaluation cases")
    check(sha(a.model)==a.model_sha,"student evaluation checkpoint mismatch")
    agent,_=load_actor(a.model,a.seed,a.method,PAIRS[a.seed],2)
    agent.policy=agent.net;agent.fingerprint=a.model_sha
    spec=SafetySuiteSpec(**{**payload,"seeds":tuple(payload["seeds"])})
    cfg=config(a.seed,spec.metadrive_map,spec.traffic_density,spec.target_speed,spec.max_steps)
    evaluate(lambda name,seed:agent,cfg,list(spec.seeds),output=a.output,label="sota_imitation:"+a.method)
    sys.stdout.flush();sys.stderr.flush();os._exit(0)


def evaluate_student(root,a,path,report):
    from evaluate_learned_route_suite import _terminate
    for suite,specs in eval_specs().items():
        rows=[];receipts=[]
        for spec in specs:
            out=root/suite/spec.name;out.mkdir(parents=True)
            h=sha(path)
            write(out/"request.json",dict(spec=spec.to_dict(),model_sha256=h,lineage=a.seed,method=a.method))
            cmd=[sys.executable,str(Path(__file__).resolve()),"--eval-spec",json.dumps(spec.to_dict()),
                 "--seed",str(a.seed),"--method",a.method,"--model",str(path),"--model-sha",h,"--output",str(out)]
            with (out/"worker.log").open("w",encoding="utf-8") as log:
                proc=subprocess.Popen(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,
                    env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
                started=time.monotonic()
                try:
                    while proc.poll() is None and time.monotonic()-started<300:
                        if (out/"evaluation.complete.json").is_file():break
                        time.sleep(.2)
                finally:
                    if proc.poll() is None:_terminate(proc,grace=.5)
            rows.extend(verify_eval(out,spec))
            receipts.append(dict(stage=spec.name,evaluation_sha256=sha(out/"evaluation.json"),
                failure_sha256=sha(out/"failure_traces.json")))
        report["suites"][suite]=dict(episodes=rows,metrics=score(rows),receipts=receipts)
        write(root/"result.json",report)


def run(a):
    import _bootstrap
    import torch
    from src.navigation.sota_imitation import ImitationActor,fit_actor,save_actor
    from train_gated_longitudinal_adapter import _concat,_split_indices
    from src.navigation.gated_longitudinal_adapter import _dataset_fingerprint
    base,lateral,candidate=verify_r1(a.models,a.seed)
    root=Path(a.output).resolve()
    check(not root.exists() or not any(root.iterdir()),"choose empty output")
    root.mkdir(parents=True,exist_ok=True)
    report=dict(schema="sota_r1_imitation_arm_v1",status="running",lineage=a.seed,method=a.method,
        protocol=protocol(a.budget),teacher_hashes=list(PAIRS[a.seed]),rounds=[],suites={},
        final_accessed=False,r1_holdout_accessed=False,actual_training_steps=0,new_teacher_calls=0)
    write(root/"result.json",report)
    try:
        subprocess.run([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],cwd=ROOT,check=True,timeout=180)
        doc=read(root/"doctor.json")
        check(doc["smoke_test"]=="passed" and doc["real_steps_executed"]>0
              and doc["metadrive"]["source_version"]==doc["metadrive"]["assets_version"]=="0.4.3","real simulator required")
        torch.set_num_threads(2);torch.manual_seed(30000+a.seed)
        student=ImitationActor();path=None;parts=[];archive_paths=[]
        if a.method=="archive300":
            scale=Path(a.scale).resolve()
            source=read(scale/"comparison.json")
            audit_candidate(scale,a.seed,base,lateral,source["hashes"])
            check(source["adapter_sha256"]==FROZEN[a.seed] and sha(candidate)==FROZEN[a.seed],"wrong archive candidate")
        for rnd in range(3):
            out=root/f"round_{rnd}";out.mkdir()
            collection=[]
            if a.method=="archive300":
                for name,spec in batches(round_specs(300,"mixed",rnd)):
                    archive_paths.append(scale/"train"/f"iteration_{rnd}"/f"{name}.npz")
                arrays=_concat(archive_paths)
                digest=_dataset_fingerprint(arrays)
                check(digest==source["rounds"][rnd]["dataset_sha256"],"archive dataset identity mismatch")
                x=arrays["state"]
                y=np.column_stack((arrays["lateral_action"][:,0],arrays["teacher_longitudinal"])).astype(np.float32)
                train,diagnostic,holdout=_split_indices(arrays["seed"])
                count=len(x);new_steps=0;calls=0
            else:
                for profile in range(10):
                    npz=out/f"profile_{profile}.npz"
                    cmd=[sys.executable,str(Path(__file__).resolve()),"--collect","--seed",str(a.seed),
                         "--method",a.method,"--round",str(rnd),"--profile",str(profile),
                         "--models",str(Path(a.models).resolve()),"--output",str(npz),"--budget",str(a.budget)]
                    if path:cmd+=["--previous",str(path)]
                    with npz.with_suffix(".log").open("w",encoding="utf-8") as log:
                        subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=max(360,360*a.budget//BUDGET),
                            env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
                    r=read(npz.with_suffix(".json"));p=plan(a.seed,rnd,profile,a.budget)
                    check(r["status"]=="complete" and r["plan"]==p and r["lineage"]==a.seed and r["method"]==a.method
                          and r["beta"]==beta_for(a.method,rnd) and r["teacher_hashes"]==list(PAIRS[a.seed])
                          and r["data_sha256"]==sha(npz) and r["previous_sha256"]==(sha(path) if path else None)
                          and r["world_steps"]==r["teacher_calls"]==r["samples"]==p["steps"],"collection evidence mismatch")
                    with np.load(npz,allow_pickle=False) as data:d={k:data[k] for k in data.files}
                    check(validate_data(d,p,a.method)==len(r["episodes"])
                          and sum(e["steps"] for e in r["episodes"])==p["steps"]
                          and r["teacher_executed_steps"]==int(d["used_teacher"].sum())
                          and r["teacher_interventions"]==int(d["intervened"].sum()),"collection count mismatch")
                    parts.append(d);collection.append(r)
                arrays={k:np.concatenate([p[k] for p in parts]) for k in parts[0]}
                digest=dataset_digest(arrays);x=arrays["state"];y=arrays["target"];count=len(x)
                train=np.arange(count);diagnostic=np.array([],np.int64);holdout=[]
                new_steps=sum(p["world_steps"] for p in collection);calls=sum(p["teacher_calls"] for p in collection)
            fit,metrics=fit_actor(student,x,y,train,30000+a.seed+rnd,40)
            diagnostic_metrics=metrics(diagnostic)
            path=out/"student.pt"
            save_actor(path,student,a.seed,a.method,rnd,PAIRS[a.seed],digest)
            report["rounds"].append(dict(round=rnd,cumulative_labels=count,fit_samples=len(train),
                diagnostic_samples=len(diagnostic),diagnostic_seeds=[int(s) for s in holdout],
                dataset_sha256=digest,student_sha256=sha(path),fit=fit,diagnostic=diagnostic_metrics,
                new_world_steps=new_steps,new_teacher_calls=calls,collection=collection))
            report["actual_training_steps"]+=new_steps;report["new_teacher_calls"]+=calls
            write(root/"result.json",report)
            del arrays,x,y
        report["model_sha256"]=sha(path)
        report["training_labels"]=report["rounds"][-1]["cumulative_labels"]
        if a.method=="archive300":
            check(report["training_labels"]==ARCHIVED_STEPS[a.seed] and report["actual_training_steps"]==report["new_teacher_calls"]==0,
                  "archive exposure mismatch")
        else:
            check(report["actual_training_steps"]==report["new_teacher_calls"]==report["training_labels"]==a.budget,"budget mismatch")
        evaluate_student(root,a,path,report)
        report["status"]="development_evaluated_not_promoted"
        write(root/"result.json",report)
        print(json.dumps({k:v for k,v in report.items() if k not in ("protocol","rounds")},indent=2))
    except Exception as exc:
        report.update(status="blocked_or_failed",error=str(exc));write(root/"result.json",report);raise


def summarize(paths,prior,budget=BUDGET):
    if budget!=BUDGET:
        return summarize_budget(paths,budget)
    check(sha(prior)==STAGE01_JSON_SHA,"previous matrix identity mismatch")
    baseline=read(prior)
    check(baseline["status"]=="development_matrix_complete" and baseline["total_new_training_steps"]==288000
          and baseline["rollouts"]==324 and baseline["final_accessed"] is False,"incomplete prior comparison")
    rows=[read(p) for p in paths]
    check(len(rows)==9 and {(r["lineage"],r["method"]) for r in rows}=={(s,m) for s in SEEDS for m in METHODS},"all nine imitation arms required")
    for r in rows:
        check(r["status"]=="development_evaluated_not_promoted" and r["protocol"]==protocol()
              and r["teacher_hashes"]==list(PAIRS[r["lineage"]]) and not r["final_accessed"] and not r["r1_holdout_accessed"]
              and len(r["rounds"])==3,"incomplete or contaminated arm")
        expected=0 if r["method"]=="archive300" else BUDGET
        check(r["actual_training_steps"]==r["new_teacher_calls"]==expected
              and r["training_labels"]==(ARCHIVED_STEPS[r["lineage"]] if r["method"]=="archive300" else BUDGET),"wrong training resources")
        for suite in STAGES:
            eps=r["suites"][suite]["episodes"];start,n=(64000,15) if suite=="capability" else (64015,12)
            check(len(eps)==n and {e["seed"] for e in eps}==set(range(start,start+n))
                  and score(eps)==r["suites"][suite]["metrics"],"incorrect evaluation set")
    agg=dict(baseline["aggregate"])
    for m in METHODS:
        agg[m]={}
        for suite in STAGES:
            ep=[e for r in rows if r["method"]==m for e in r["suites"][suite]["episodes"]]
            agg[m][suite]=score(ep)
            for key in ("jerk_rms_mps3","stall_time_fraction","inference_p95_ms"):
                agg[m][suite]["mean_episode_"+key]=statistics.fmean(e[key] for e in ep)
    return dict(status="development_imitation_matrix_complete",aggregate=agg,arms=rows,
        previous_matrix_sha256=STAGE01_JSON_SHA,unique_development_scenarios=27,new_rollouts=243,
        total_new_training_steps=6*BUDGET,new_teacher_calls=6*BUDGET,
        archived_label_exposure=sum(ARCHIVED_STEPS.values()),final_accessed=False,
        claim_boundary="BC/DAgger equal new interaction and expert queries; archive300 matches R1 longitudinal collection labels/split but not architecture/other historical exposure; development only")


def summarize_budget(paths,budget):
    methods=active_methods(budget)
    check(budget!=BUDGET,"use legacy summary for 32k")
    rows=[read(p) for p in paths]
    check(len(rows)==6 and {(r["lineage"],r["method"]) for r in rows}=={(s,m) for s in SEEDS for m in methods},"all six online arms required")
    agg={}
    for r in rows:
        check(r["status"]=="development_evaluated_not_promoted" and r["protocol"]==protocol(budget)
              and r["teacher_hashes"]==list(PAIRS[r["lineage"]]) and r["final_accessed"] is False and r["r1_holdout_accessed"] is False,"invalid arm")
        check(r["actual_training_steps"]==r["new_teacher_calls"]==r["training_labels"]==budget,"incorrect resources")
        check(len(r["rounds"])==3,"missing rounds")
        cumulative=0
        for i,rd in enumerate(r["rounds"]):
            expected=10*BUDGET_ROUNDS[budget][i];cumulative+=expected
            check(rd["round"]==i and rd["new_world_steps"]==rd["new_teacher_calls"]==expected
                  and rd["cumulative_labels"]==rd["fit_samples"]==cumulative and len(rd["collection"])==10,"incorrect round resources")
            for j,receipt in enumerate(rd["collection"]):
                p=plan(r["lineage"],i,j,budget)
                check(receipt["status"]=="complete" and receipt["plan"]==p and receipt["method"]==r["method"]
                      and receipt["lineage"]==r["lineage"] and receipt["teacher_hashes"]==r["teacher_hashes"]
                      and receipt["world_steps"]==receipt["teacher_calls"]==receipt["samples"]==p["steps"],"invalid profile receipt")
        for suite in STAGES:
            eps=r["suites"][suite]["episodes"];start,n=(64000,15) if suite=="capability" else (64015,12)
            check(len(eps)==n and {e["seed"] for e in eps}==set(range(start,start+n)) and score(eps)==r["suites"][suite]["metrics"],"incorrect evaluation set")
    for m in methods:
        agg[m]={}
        for suite in STAGES:
            ep=[e for r in rows if r["method"]==m for e in r["suites"][suite]["episodes"]]
            agg[m][suite]=score(ep)
            for key in ("jerk_rms_mps3","stall_time_fraction","inference_p95_ms"):
                agg[m][suite]["mean_episode_"+key]=statistics.fmean(e[key] for e in ep)
    return dict(status="development_imitation_budget_complete",budget=budget,aggregate=agg,arms=rows,
        unique_development_scenarios=27,new_rollouts=162,total_new_training_steps=6*budget,new_teacher_calls=6*budget,
        final_accessed=False,r1_holdout_accessed=False,claim_boundary="matched BC/DAgger new world steps and teacher labels; development only")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed",type=int,choices=SEEDS);p.add_argument("--method",choices=METHODS)
    p.add_argument("--models");p.add_argument("--scale");p.add_argument("--output",required=True)
    p.add_argument("--collect",action="store_true");p.add_argument("--round",type=int);p.add_argument("--profile",type=int)
    p.add_argument("--previous");p.add_argument("--eval-spec");p.add_argument("--model");p.add_argument("--model-sha")
    p.add_argument("--plan-only",action="store_true");p.add_argument("--summarize",nargs="+");p.add_argument("--prior")
    p.add_argument("--budget",type=int,choices=tuple(BUDGET_ROUNDS),default=BUDGET)
    a=p.parse_args()
    if a.method and a.method not in active_methods(a.budget):p.error("archive300 is only part of the original 32k protocol")
    if a.plan_only:write(a.output,protocol(a.budget))
    elif a.collect:collect(a)
    elif a.eval_spec:eval_worker(a)
    elif a.summarize:
        r=summarize(a.summarize,a.prior,a.budget);write(a.output,r);print(json.dumps(r["aggregate"],indent=2))
    else:run(a)


if __name__=="__main__":main()
