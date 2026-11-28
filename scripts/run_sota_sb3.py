"""SOTA-R1/01: official SB3 PPO/SAC/TD3 versus frozen R1, development only."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import statistics

from r1_authority_audit import sha
from run_r1_rebuild import read,write
from run_r1_curriculum import PROFILES
from run_r1_curriculum_comparison import PAIRS
from run_r1_frozen_validation import FROZEN
from summarize_r1_rebuild import check,score,STAGES

ROOT=Path(__file__).resolve().parents[1]
METHODS=("ppo","sac","td3","r1")
SEEDS=(101,202,303)
ORDER=(0,5,1,6,2,7,3,8,4,9)
SEGMENT_STEPS=3200
BUDGET=32000
BUDGETS=(32000,100000,200000)


def configure_budget(budget):
    """Independent from-scratch budget arms; the legacy 32k receipt stays unchanged."""
    global BUDGET,SEGMENT_STEPS
    check(budget in BUDGETS,"unregistered training budget")
    BUDGET=budget
    SEGMENT_STEPS=budget//len(ORDER)
    check(SEGMENT_STEPS*len(ORDER)==budget and SEGMENT_STEPS%200==0,"invalid PPO rollout budget")


def active_methods():
    return METHODS if BUDGET==32000 else METHODS[:-1]

# Count actual archived collections once; these are not matched-budget runs.
R1_EXPOSURE={101:[32768,8577,4962,133501],202:[32768,8577,4971,131361],303:[32768,8577,5024,131244]}


def profile_plan(seed,j):
    check(seed in SEEDS and j in range(len(ORDER)),"unregistered training profile")
    k=ORDER[j]
    name,road,density,speed,horizon=PROFILES[k]
    start=61000+1000*SEEDS.index(seed)+100*k
    return dict(name=name,map=road,density=density,speed=speed,horizon=horizon,
                seed_pool=list(range(start,start+100)),steps=SEGMENT_STEPS)


def protocol():
    p=dict(schema="sota_r1_sb3_v1",methods=list(active_methods()),seeds=list(SEEDS),sb3="2.7.1",
        state_schema=4,state_dim=62,action_dim=2,dt=.1,substeps=5,
        train_domain=[61000,63999],dev_domain=[64000,64026],
        final_reserved=[65000,65314],final_accessed=False,
        planned_budget=BUDGET,planned_budget_ladder=[32000,100000,200000],
        profile_order=list(ORDER),train_plans={str(s):[profile_plan(s,i) for i in range(10)] for s in SEEDS},
        reward="10*route_progress + 2*success - 2*first_collision - 2*first_offroad - .002/step",
        costs=["first_collision","first_offroad","near_conflict_step/800"],
        runtime_assists=False,teacher_calls=0,
        r1_exposure_labels=["ppo_world_steps","bc_collection","curve_collection","mixed300_collection"],
        r1_historical_exposure={str(k):v for k,v in R1_EXPOSURE.items()},
        r1_comparison="frozen external-budget reference; not equal-budget training",
        optimizer=dict(network=[128,128],activation="ReLU",learning_rate=.0003,gamma=.99,
            ppo=dict(n_steps=200,batch_size=100,n_epochs=5),
            offpolicy=dict(buffer_size=200000,learning_starts=1000,batch_size=128,train_freq=1,gradient_steps=1,tau=.005),
            td3_action_noise_std=.1))
    if BUDGET!=32000:
        p.update(schema="sota_r1_sb3_budget_v2",dev_domain=[64000,64399],dev_scenarios_used=[64000,64026],
            final_reserved=[65000,65599],initialization="independent from scratch at each budget; not a continuation of 32k",
            r1_comparison="reuse prior frozen reference receipt, no duplicate evaluation")
    return p


def eval_specs():
    import _bootstrap
    from src.evaluation.capability_suite import standard_capability_suite
    from src.evaluation.interaction_suite import interaction_stress_suite
    d={"capability":standard_capability_suite("sota_dev",3),
       "interaction":interaction_stress_suite("sota_dev",3,seed_offset=15)}
    check([s for v in d.values() for p in v for s in p.seeds]==list(range(64000,64027)),"development split mismatch")
    return d


def config(seed,road,density,speed,horizon):
    import _bootstrap
    from src.utils.config import EnvConfig
    return EnvConfig(backend="metadrive",num_agents=1,observation="state",state_schema_version=4,neighbors=6,
        dt=.1,substeps=5,seed=seed,metadrive_map=road,metadrive_traffic_density=density,
        target_speed=speed,max_steps=horizon,observation_noise=0.,route_assist=False,safety_supervisor=False)


def verify_r1(models,seed):
    p=Path(models)
    files=(p/"base.pt",p/"curve.pt",p/"longitudinal.pt")
    check(tuple(sha(x) for x in files)==(*PAIRS[seed],FROZEN[seed]),"frozen R1 model mismatch")
    return files


def model_class(method):
    import stable_baselines3 as sb3
    check(sb3.__version__=="2.7.1","pinned SB3 version required")
    return {"ppo":sb3.PPO,"sac":sb3.SAC,"td3":sb3.TD3}[method]


def actor_weights(model,method):
    sd=(model.policy.state_dict() if method=="ppo" else model.actor.state_dict())
    return {k:v.detach().cpu().clone() for k,v in sd.items()
            if method!="ppo" or k.startswith(("mlp_extractor.policy_net","action_net","log_std"))}


def train_worker(a):
    import _bootstrap
    import numpy as np
    import torch
    from src.agents.sota_env import SotaGymEnv
    from stable_baselines3.common.noise import NormalActionNoise
    plan=profile_plan(a.seed,a.segment)
    check(a.method in METHODS[:-1],"invalid training method")
    out=Path(a.output);check(not out.exists(),"existing segment directory");out.mkdir(parents=True)
    start=time.monotonic()
    torch.set_num_threads(1)
    rng_seed=a.seed+10000*a.segment
    torch.manual_seed(rng_seed);np.random.seed(rng_seed)
    e=config(a.seed,plan["map"],plan["density"],plan["speed"],plan["horizon"])
    env=SotaGymEnv(e,plan["seed_pool"],plan["steps"])
    cls=model_class(a.method)
    off=a.method!="ppo"
    try:
        if a.segment==0:
            check(a.previous is None,"fresh initialization required")
            common=dict(policy="MlpPolicy",env=env,device="cpu",seed=rng_seed,learning_rate=3e-4,
                gamma=.99,policy_kwargs=dict(net_arch=[128,128],activation_fn=torch.nn.ReLU),verbose=0)
            if not off:model=cls(**common,n_steps=200,batch_size=100,n_epochs=5)
            else:
                opts=dict(buffer_size=200000,learning_starts=1000,batch_size=128,train_freq=(1,"step"),
                    gradient_steps=1,tau=.005)
                if a.method=="td3":opts["action_noise"]=NormalActionNoise(np.zeros(2),np.full(2,.1))
                model=cls(**common,**opts)
        else:
            prev=Path(a.previous);receipt=read(prev/"result.json")
            check(receipt["method"]==a.method and receipt["seed"]==a.seed and receipt["segment"]==a.segment-1
                  and receipt["status"]=="complete" and receipt["model_sha256"]==sha(prev/"model.zip"),
                  "previous model identity mismatch")
            model=cls.load(prev/"model.zip",env=env,device="cpu",force_reset=True)
            if off:
                check(receipt["replay_sha256"]==sha(prev/"replay.pkl"),"previous replay hash mismatch")
                model.load_replay_buffer(prev/"replay.pkl")
                check(model.replay_buffer.size()==receipt["replay_size"],"replay size mismatch")
            model.set_random_seed(rng_seed)
        before=model.num_timesteps;updates_before=model._n_updates
        check(before==a.segment*SEGMENT_STEPS,"SB3 timestep chain mismatch")
        initial=actor_weights(model,a.method)
        check(bool(initial),"actor parameter audit empty")
        model.learn(total_timesteps=SEGMENT_STEPS,reset_num_timesteps=False,progress_bar=False)
        check(model.num_timesteps-before==env.world_steps==SEGMENT_STEPS
              and sum(e["steps"] for e in env.episodes)==SEGMENT_STEPS,"actual transition budget mismatch")
        changed=sum(float((v-initial[k]).abs().sum()) for k,v in actor_weights(model,a.method).items())
        check(changed>0 and model._n_updates>updates_before,"actor or optimizer did not update")
        model.save(out/"model.zip")
        result=dict(status="complete",method=a.method,seed=a.seed,segment=a.segment,plan=plan,
            rng_seed=rng_seed,world_steps=env.world_steps,cumulative_steps=model.num_timesteps,
            optimizer_updates=model._n_updates-updates_before,cumulative_optimizer_updates=model._n_updates,
            actor_change_l1=changed,episodes=env.episodes,reset_count=env.reset_count,
            teacher_calls=0,model_sha256=sha(out/"model.zip"),elapsed_seconds=time.monotonic()-start)
        if off:
            model.save_replay_buffer(out/"replay.pkl")
            result.update(replay_sha256=sha(out/"replay.pkl"),replay_size=model.replay_buffer.size())
        write(out/"result.json",result)
        print(json.dumps({k:v for k,v in result.items() if k!="episodes"},indent=2))
        sys.stdout.flush();sys.stderr.flush();os._exit(0)
    finally:env.close()


def eval_worker(a):
    import _bootstrap
    import numpy as np
    from src.evaluation.safety_suite import SafetySuiteSpec
    from src.evaluation.learned_adapter_evaluator import evaluate
    from src.navigation.gated_longitudinal_adapter import GatedFactorizedDrivingAgent
    payload=json.loads(a.eval_spec)
    check(payload in [s.to_dict() for specs in eval_specs().values() for s in specs],"unregistered evaluation scenario")
    spec=SafetySuiteSpec(**{**payload,"seeds":tuple(payload["seeds"])})
    cfg=config(a.seed,spec.metadrive_map,spec.traffic_density,spec.target_speed,spec.max_steps)
    if a.method=="r1":
        agent=GatedFactorizedDrivingAgent(*verify_r1(a.models,a.seed))
    else:
        check(sha(a.model)==a.model_sha,"evaluation model hash mismatch")
        model=model_class(a.method).load(a.model,device="cpu")
        class Agent:
            policy=model.policy
            fingerprint=a.model_sha
            def reset(self):pass
            def predict(self,obs,deterministic=True):
                u,_=model.predict(obs,deterministic=deterministic)
                return np.asarray(u,np.float32)
        agent=Agent()
    evaluate(lambda name,seed:agent,cfg,list(spec.seeds),output=a.output,label="sota:"+a.method)
    sys.stdout.flush();sys.stderr.flush();os._exit(0)


def verify_eval(out,spec):
    r=read(out/"evaluation.json");c=read(out/"evaluation.complete.json");e=r["env_config"]
    check(c["status"]=="complete" and c["episodes"]==3 and r["backend"]=="metadrive"
          and r["observation"]=="state" and e["state_schema_version"]==4 and e["neighbors"]==6
          and not e["dataset"] and e["safety_supervisor"] is False and e["route_assist"] is False
          and e["metadrive_map"]==spec.metadrive_map and e["target_speed"]==spec.target_speed
          and e["metadrive_traffic_density"]==spec.traffic_density and e["max_steps"]==spec.max_steps,
          "wrong actual evaluation environment")
    rows=r["episodes"]
    check(len(rows)==3 and {x["seed"] for x in rows}==set(spec.seeds)
          and sum(x["steps"] for x in rows)==c["world_steps"]==r["world_steps"],"episode evidence mismatch")
    score(rows)
    return [dict(x,suite_stage=spec.name) for x in rows]


def run(a):
    import _bootstrap
    from evaluate_learned_route_suite import _terminate
    check(a.seed in SEEDS and a.method in active_methods(),"invalid arm")
    root=Path(a.output).resolve()
    check(not root.exists() or not any(root.iterdir()),"choose empty output")
    root.mkdir(parents=True,exist_ok=True)
    result=dict(schema="sota_r1_arm_v1",status="running",method=a.method,seed=a.seed,
        protocol=protocol(),segments=[],suites={},final_accessed=False,r1_holdout_accessed=False)
    write(root/"result.json",result)
    try:
        subprocess.run([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],
                       cwd=ROOT,check=True,timeout=180)
        d=read(root/"doctor.json")
        check(d["smoke_test"]=="passed" and d["real_steps_executed"]>0
              and d["metadrive"]["source_version"]==d["metadrive"]["assets_version"]=="0.4.3","real runtime required")
        previous=None
        if a.method=="r1":
            verify_r1(a.models,a.seed)
            result.update(model_sha256=FROZEN[a.seed],actual_training_steps=0,
                historical_training_exposure=dict(zip(protocol()["r1_exposure_labels"],R1_EXPOSURE[a.seed])),
                teacher_calls=None,budget_matched=False)
        else:
            for j in range(10):
                out=root/f"segment_{j:02d}"
                cmd=[sys.executable,str(Path(__file__).resolve()),"--train-worker","--seed",str(a.seed),
                    "--method",a.method,"--segment",str(j),"--output",str(out),"--budget",str(BUDGET)]
                if previous:cmd+=["--previous",str(previous)]
                with (root/f"segment_{j:02d}.log").open("w",encoding="utf-8") as log:
                    subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1200)
                r=read(out/"result.json")
                check(r["status"]=="complete" and r["plan"]==profile_plan(a.seed,j)
                      and r["seed"]==a.seed and r["method"]==a.method and r["segment"]==j
                      and r["world_steps"]==SEGMENT_STEPS and r["cumulative_steps"]==(j+1)*SEGMENT_STEPS
                      and r["model_sha256"]==sha(out/"model.zip"),"segment provenance mismatch")
                if a.method!="ppo":
                    check(r["replay_sha256"]==sha(out/"replay.pkl") and r["replay_size"]==r["cumulative_steps"],"replay evidence mismatch")
                    if previous:(previous/"replay.pkl").unlink()
                result["segments"].append(r);previous=out
                write(root/"result.json",result)
            result.update(model_sha256=sha(previous/"model.zip"),
                actual_training_steps=sum(r["world_steps"] for r in result["segments"]),
                optimizer_updates=sum(r["optimizer_updates"] for r in result["segments"]),
                teacher_calls=0,budget_matched=True)
            check(result["actual_training_steps"]==BUDGET,"training budget not completed")
        write(root/"result.json",result)
        for suite,specs in eval_specs().items():
            rows=[];receipts=[]
            for spec in specs:
                out=root/suite/spec.name;out.mkdir(parents=True)
                cmd=[sys.executable,str(Path(__file__).resolve()),"--eval-spec",json.dumps(spec.to_dict()),
                    "--seed",str(a.seed),"--method",a.method,"--output",str(out)]
                if a.method=="r1":cmd+=["--models",str(Path(a.models).resolve())]
                else:cmd+=["--model",str(previous/"model.zip"),"--model-sha",result["model_sha256"]]
                write(out/"request.json",dict(spec=spec.to_dict(),model_sha256=result["model_sha256"],method=a.method,seed=a.seed))
                with (out/"worker.log").open("w",encoding="utf-8") as log:
                    p=subprocess.Popen(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,
                        env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
                    start=time.monotonic()
                    try:
                        while p.poll() is None and time.monotonic()-start<300:
                            if (out/"evaluation.complete.json").is_file():break
                            time.sleep(.2)
                    finally:
                        if p.poll() is None:_terminate(p,grace=.5)
                rows.extend(verify_eval(out,spec))
                receipts.append(dict(stage=spec.name,evaluation_sha256=sha(out/"evaluation.json"),
                    failure_sha256=sha(out/"failure_traces.json")))
            result["suites"][suite]=dict(episodes=rows,metrics=score(rows),receipts=receipts)
            write(root/"result.json",result)
        result["status"]="development_comparison_complete"
        write(root/"result.json",result)
        print(json.dumps({s:v["metrics"] for s,v in result["suites"].items()},indent=2))
    except Exception as exc:
        result.update(status="blocked_or_failed",error=str(exc));write(root/"result.json",result);raise


def summarize(paths):
    rows=[read(p) for p in paths]
    methods=active_methods()
    expected=len(methods)*len(SEEDS)
    check(len(rows)==expected and {(r["method"],r["seed"]) for r in rows}=={(m,s) for m in methods for s in SEEDS},f"all {expected} arms required")
    for r in rows:
        check(r["status"]=="development_comparison_complete" and r["protocol"]==protocol()
              and not r["final_accessed"] and not r["r1_holdout_accessed"],"incomplete or contaminated arm")
        if r["method"]=="r1":
            check(r["model_sha256"]==FROZEN[r["seed"]] and r["actual_training_steps"]==0 and not r["budget_matched"],"wrong R1 reference")
        else:
            check(r["actual_training_steps"]==BUDGET and r["teacher_calls"]==0 and r["budget_matched"]
                  and len(r["segments"])==10 and r["optimizer_updates"]>0,"incorrect train budget")
        for suite in STAGES:
            eps=r["suites"][suite]["episodes"];n=15 if suite=="capability" else 12
            start=64000 if suite=="capability" else 64015
            check(len(eps)==n and {e["seed"] for e in eps}==set(range(start,start+n))
                  and score(eps)==r["suites"][suite]["metrics"],"wrong development episode set")
    agg={}
    for m in methods:
        agg[m]={}
        for s in STAGES:
            eps=[e for r in rows if r["method"]==m for e in r["suites"][s]["episodes"]]
            agg[m][s]=score(eps)
            for key in ("jerk_rms_mps3","stall_time_fraction","inference_p95_ms"):
                agg[m][s]["mean_episode_"+key]=statistics.fmean(e[key] for e in eps)
    return dict(status="development_matrix_complete",aggregate=agg,arms=rows,unique_development_scenarios=27,
        rollouts=expected*27,total_new_training_steps=9*BUDGET,final_accessed=False,
        claim_boundary=("classic RL baselines at 32k, R1 is historical-budget reference; not final SOTA comparison" if BUDGET==32000 else f"classic RL baselines at {BUDGET} from scratch; no final SOTA evaluation"))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--method",choices=METHODS);p.add_argument("--seed",type=int,choices=SEEDS)
    p.add_argument("--output",required=True);p.add_argument("--models");p.add_argument("--budget",type=int,choices=BUDGETS,default=32000)
    p.add_argument("--train-worker",action="store_true");p.add_argument("--segment",type=int)
    p.add_argument("--previous");p.add_argument("--eval-spec");p.add_argument("--model");p.add_argument("--model-sha")
    p.add_argument("--plan-only",action="store_true");p.add_argument("--summarize",nargs="+")
    a=p.parse_args()
    configure_budget(a.budget)
    if a.plan_only:write(a.output,protocol())
    elif a.train_worker:train_worker(a)
    elif a.eval_spec:eval_worker(a)
    elif a.summarize:
        r=summarize(a.summarize);write(a.output,r);print(json.dumps(r["aggregate"],indent=2))
    else:run(a)


if __name__=="__main__":main()
