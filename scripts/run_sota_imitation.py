"""SOTA-R1/02: matched full-action BC and DAgger; training-only R1 teacher."""
from __future__ import annotations
import argparse,json,os,subprocess,sys,time,statistics
from pathlib import Path
from run_sota_sb3 import (ROOT,SEEDS,BUDGET,SEGMENT_STEPS,profile_plan,eval_specs,config,
                          verify_r1,verify_eval,check,read,write,sha,score,STAGES)
METHODS=("bc","dagger")
BETAS=(1.,.5,.5,.5,.2,.2,.2,0.,0.,0.)
def beta(method,j):
    check(method in METHODS and j in range(10),"invalid arm")
    return 1. if method=="bc" else BETAS[j]

def protocol():
    return dict(schema="sota_r1_imitation_v1",methods=list(METHODS),seeds=list(SEEDS),
        train_domain=[61000,63999],dev_domain=[64000,64026],final_reserved=[65000,65314],
        final_accessed=False,budget=BUDGET,teacher_calls=BUDGET,plan={str(s):[profile_plan(s,j) for j in range(10)] for s in SEEDS},
        state_dim=62,action_dim=2,architecture=[128,128],epochs_per_segment=5,batch_size=128,
        teacher="frozen R1 base + curve adapter + counterfactual SafetySupervisor (TTC 1.8, risk .68); privileged snapshot only at training",
        teacher_pretraining_not_counted_in_new_collection=True,dagger_beta=list(BETAS),bc_beta=1.,
        mixing="per-step Bernoulli; all visited states labeled; cumulative full-action MSE",runtime_assists=False)

def network():
    import torch
    from torch import nn
    return nn.Sequential(nn.Linear(62,128),nn.ReLU(),nn.Linear(128,128),nn.ReLU(),nn.Linear(128,2),nn.Tanh())

def train_worker(a):
    import _bootstrap
    import numpy as np
    import torch
    from src.agents.sota_env import SotaGymEnv
    from src.navigation.learned_route_adapter import LearnedRouteAdapterAgent
    from src.safety.supervisor import SafetySupervisor
    torch.set_num_threads(1)
    rng_seed=a.seed+10000*a.segment
    torch.manual_seed(rng_seed);rng=np.random.default_rng(rng_seed)
    p=profile_plan(a.seed,a.segment);n=200 if a.smoke else SEGMENT_STEPS
    out=Path(a.output);out.mkdir(parents=True,exist_ok=False)
    start=time.monotonic()
    base,curve,_=verify_r1(a.models,a.seed)
    teacher=LearnedRouteAdapterAgent(base,curve)
    safety=SafetySupervisor(ttc_threshold_s=1.8,risk_threshold=.68)
    student=network()
    opt=torch.optim.Adam(student.parameters(),lr=3e-4)
    old=None
    if a.segment:
        prev=Path(a.previous);r=read(prev/"result.json")
        check(r["method"]==a.method and r["seed"]==a.seed and r["segment"]==a.segment-1 and r["smoke"]==a.smoke
            and sha(prev/"model.pt")==r["model_sha256"] and sha(prev/"labels.npz")==r["labels_sha256"],"previous identity mismatch")
        ck=torch.load(prev/"model.pt",map_location="cpu",weights_only=True)
        student.load_state_dict(ck["model"]);opt.load_state_dict(ck["optimizer"])
        with np.load(prev/"labels.npz",allow_pickle=False) as d:old={k:d[k] for k in d.files}
        check(len(old["state"])==a.segment*n,"aggregation budget mismatch")
    else:check(a.previous is None,"fresh initialization required")
    env=SotaGymEnv(config(a.seed,p["map"],p["density"],p["speed"],p["horizon"]),p["seed_pool"],n)
    states=[];labels=[];actions=[];teacher_used=[];scene_ids=[]
    try:
        obs,info=env.reset();teacher.reset();safety.reset()
        while env.world_steps<n:
            target=safety.decide(teacher.predict(obs),env.env._last_snapshots["agent0"]).applied
            with torch.no_grad():u=student(torch.as_tensor(obs)).numpy()
            use=bool(rng.random()<beta(a.method,a.segment))
            action=target if use else u
            states.append(obs.copy());labels.append(target.copy());actions.append(action.copy())
            teacher_used.append(use);scene_ids.append(info["scenario_seed"])
            obs,_,term,trunc,info=env.step(action)
            if (term or trunc) and env.world_steps<n:
                obs,info=env.reset();teacher.reset();safety.reset()
        check(env.world_steps==len(labels)==n and sum(e["steps"] for e in env.episodes)==n,"actual budget mismatch")
        data=dict(state=np.asarray(states,np.float32),target=np.asarray(labels,np.float32),
                  executed=np.asarray(actions,np.float32),teacher_used=np.asarray(teacher_used,bool),scenario=np.asarray(scene_ids))
        if old is not None:data={k:np.concatenate([old[k],v]) for k,v in data.items()}
        check(len(data["state"])==(a.segment+1)*n and np.isfinite(data["state"]).all() and np.isfinite(data["target"]).all(),"label evidence mismatch")
        before=[v.detach().clone() for v in student.parameters()]
        x=torch.from_numpy(data["state"]);y=torch.from_numpy(data["target"])
        updates=0;losses=[]
        for epoch in range(5):
            for ids in np.array_split(rng.permutation(len(x)),int(np.ceil(len(x)/128))):
                pred=student(x[ids]);loss=torch.nn.functional.mse_loss(pred,y[ids])
                opt.zero_grad();loss.backward();opt.step();updates+=1;losses.append(float(loss.detach()))
        change=sum(float((v.detach()-w).abs().sum()) for v,w in zip(student.parameters(),before))
        check(change>0 and updates>0 and np.isfinite(losses).all(),"student did not train")
        torch.save(dict(model=student.state_dict(),optimizer=opt.state_dict()),out/"model.pt")
        np.savez_compressed(out/"labels.npz",**data)
        write(out/"result.json",dict(status="complete",method=a.method,seed=a.seed,segment=a.segment,plan=p,smoke=a.smoke,
            world_steps=n,teacher_calls=n,cumulative_steps=len(x),teacher_executed=sum(teacher_used),student_executed=n-sum(teacher_used),
            beta=beta(a.method,a.segment),episodes=env.episodes,optimizer_updates=updates,actor_change_l1=change,
            loss_mean=statistics.fmean(losses),teacher_base_sha256=sha(base),teacher_curve_sha256=sha(curve),
            labels_sha256=sha(out/"labels.npz"),model_sha256=sha(out/"model.pt"),elapsed_seconds=time.monotonic()-start))
        sys.stdout.flush();sys.stderr.flush();os._exit(0)
    finally:env.close()

def eval_worker(a):
    import _bootstrap
    import torch
    from src.evaluation.safety_suite import SafetySuiteSpec
    from src.evaluation.learned_adapter_evaluator import evaluate
    d=json.loads(a.eval_spec)
    check(d in [s.to_dict() for specs in eval_specs().values() for s in specs],"unregistered evaluation scenario")
    spec=SafetySuiteSpec(**{**d,"seeds":tuple(d["seeds"])})
    check(sha(a.model)==a.model_sha,"student hash mismatch")
    model=network();model.load_state_dict(torch.load(a.model,map_location="cpu",weights_only=True)["model"]);model.eval()
    class Agent:
        policy=model
        fingerprint=a.model_sha
        def reset(self):pass
        @torch.no_grad()
        def predict(self,obs,deterministic=True):return model(torch.as_tensor(obs)).numpy()
    agent=Agent()
    evaluate(lambda name,seed:agent,config(a.seed,spec.metadrive_map,spec.traffic_density,spec.target_speed,spec.max_steps),
             list(spec.seeds),output=a.output,label="sota:"+a.method)
    sys.stdout.flush();sys.stderr.flush();os._exit(0)

def run(a):
    import _bootstrap
    from evaluate_learned_route_suite import _terminate
    root=Path(a.output).resolve();root.mkdir(parents=True,exist_ok=False)
    verify_r1(a.models,a.seed)
    r=dict(status="running",method=a.method,seed=a.seed,protocol=protocol(),smoke=a.smoke,segments=[],suites={},final_accessed=False,r1_holdout_accessed=False)
    write(root/"result.json",r)
    try:
        subprocess.run([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],cwd=ROOT,check=True,timeout=180)
        d=read(root/"doctor.json")
        check(d["smoke_test"]=="passed" and d["real_steps_executed"]>0 and d["metadrive"]["source_version"]==d["metadrive"]["assets_version"]=="0.4.3","real runtime required")
        previous=None;n=200 if a.smoke else SEGMENT_STEPS
        for j in range(2 if a.smoke else 10):
            out=root/f"segment_{j:02d}"
            cmd=[sys.executable,str(Path(__file__).resolve()),"--train-worker","--method",a.method,"--seed",str(a.seed),"--segment",str(j),"--models",str(Path(a.models).resolve()),"--output",str(out)]
            if a.smoke:cmd+=["--smoke"]
            if previous:cmd+=["--previous",str(previous)]
            with (root/f"segment_{j:02d}.log").open("w",encoding="utf-8") as log:
                subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1200)
            s=read(out/"result.json")
            check(s["status"]=="complete" and s["plan"]==profile_plan(a.seed,j) and s["segment"]==j and s["method"]==a.method and s["seed"]==a.seed and s["smoke"]==a.smoke
                  and s["world_steps"]==s["teacher_calls"]==n and s["cumulative_steps"]==(j+1)*n
                  and s["teacher_executed"]+s["student_executed"]==n and s["beta"]==beta(a.method,j)
                  and sha(out/"model.pt")==s["model_sha256"] and sha(out/"labels.npz")==s["labels_sha256"],"segment receipt mismatch")
            if a.method=="bc":check(s["student_executed"]==0,"BC student execution")
            if previous:(previous/"labels.npz").unlink()
            previous=out;r["segments"].append(s);write(root/"result.json",r)
        r.update(actual_training_steps=sum(s["world_steps"] for s in r["segments"]),teacher_calls=sum(s["teacher_calls"] for s in r["segments"]),
                 student_executed=sum(s["student_executed"] for s in r["segments"]),model_sha256=sha(previous/"model.pt"))
        if a.method=="dagger":check(r["student_executed"]>0,"DAgger never sampled learner")
        if a.smoke:
            r["status"]="smoke_complete";write(root/"result.json",r);return
        check(r["actual_training_steps"]==r["teacher_calls"]==BUDGET,"budget mismatch")
        for suite,specs in eval_specs().items():
            rows=[];receipts=[]
            for spec in specs:
                out=root/suite/spec.name;out.mkdir(parents=True)
                cmd=[sys.executable,str(Path(__file__).resolve()),"--eval-spec",json.dumps(spec.to_dict()),"--method",a.method,"--seed",str(a.seed),"--output",str(out),"--model",str(previous/"model.pt"),"--model-sha",r["model_sha256"]]
                with (out/"worker.log").open("w",encoding="utf-8") as log:
                    p=subprocess.Popen(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                    start=time.monotonic()
                    try:
                        while p.poll() is None and time.monotonic()-start<300:
                            if (out/"evaluation.complete.json").is_file():break
                            time.sleep(.2)
                    finally:
                        if p.poll() is None:_terminate(p,grace=.5)
                rows.extend(verify_eval(out,spec));receipts.append(dict(stage=spec.name,evaluation_sha256=sha(out/"evaluation.json"),failure_sha256=sha(out/"failure_traces.json")))
            r["suites"][suite]=dict(episodes=rows,metrics=score(rows),receipts=receipts);write(root/"result.json",r)
        r["status"]="development_comparison_complete";write(root/"result.json",r)
        print(json.dumps({s:v["metrics"] for s,v in r["suites"].items()},indent=2))
    except Exception as exc:
        r.update(status="blocked_or_failed",error=str(exc));write(root/"result.json",r);raise

def summarize(paths):
    rows=[read(p) for p in paths]
    check(len(rows)==6 and {(r["method"],r["seed"]) for r in rows}=={(m,s) for m in METHODS for s in SEEDS},"all six arms required")
    for r in rows:
        check(r["status"]=="development_comparison_complete" and r["protocol"]==protocol() and not r["smoke"] and not r["final_accessed"] and not r["r1_holdout_accessed"]
              and r["actual_training_steps"]==r["teacher_calls"]==BUDGET and len(r["segments"])==10,"invalid arm")
        check((r["student_executed"]==0 if r["method"]=="bc" else r["student_executed"]>0),"invalid collection mode")
        for suite in STAGES:
            eps=r["suites"][suite]["episodes"];n=15 if suite=="capability" else 12;start=64000 if suite=="capability" else 64015
            check(len(eps)==n and {e["seed"] for e in eps}==set(range(start,start+n)) and score(eps)==r["suites"][suite]["metrics"],"wrong development episode set")
    agg={}
    for m in METHODS:
        agg[m]={}
        for s in STAGES:
            eps=[e for r in rows if r["method"]==m for e in r["suites"][s]["episodes"]]
            agg[m][s]=score(eps)
            for k in ("jerk_rms_mps3","stall_time_fraction","inference_p95_ms"):
                agg[m][s]["mean_episode_"+k]=statistics.fmean(e[k] for e in eps)
    return dict(status="development_matrix_complete",aggregate=agg,arms=rows,unique_development_scenarios=27,rollouts=162,total_new_training_steps=6*BUDGET,total_teacher_calls=6*BUDGET,final_accessed=False,
                claim_boundary="BC and DAgger share teacher, new collection budget and optimizer schedule; frozen R1 has additional historical exposure")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--method",choices=METHODS);p.add_argument("--seed",type=int,choices=SEEDS);p.add_argument("--output",required=True)
    p.add_argument("--models");p.add_argument("--train-worker",action="store_true");p.add_argument("--segment",type=int);p.add_argument("--previous");p.add_argument("--smoke",action="store_true")
    p.add_argument("--eval-spec");p.add_argument("--model");p.add_argument("--model-sha");p.add_argument("--plan-only",action="store_true");p.add_argument("--summarize",nargs="+")
    a=p.parse_args()
    if a.plan_only:write(a.output,protocol())
    elif a.train_worker:train_worker(a)
    elif a.eval_spec:eval_worker(a)
    elif a.summarize:
        r=summarize(a.summarize);write(a.output,r);print(json.dumps(r["aggregate"],indent=2))
    else:run(a)
if __name__=="__main__":main()
