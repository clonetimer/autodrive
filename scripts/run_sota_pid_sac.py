"""SOTA-R1/03: multi-cost SAC-Lag vs OmniSafe-style SAC-PID."""
from __future__ import annotations
import argparse,json,os,subprocess,sys,time,statistics
from pathlib import Path
import numpy as np
from run_r1_rebuild import read,write
from r1_authority_audit import sha
from run_sota_sb3 import ROOT,SEEDS,SEGMENT_STEPS,profile_plan,eval_specs,config,verify_eval,verify_r1
from run_sota_imitation import STAGE01_JSON_SHA
from summarize_r1_rebuild import check,score,STAGES

METHODS=("sac_lag","sac_pid")
LIMITS=np.array([.05,.05,.04],np.float64)
BUDGET=32000
BUDGETS=(32000,100000,200000)
COST_NAMES=("collision","offroad","near_conflict")
COST_CONTROLLER=dict(kp=.1,ki=.01,kd=.01,delay=15,alpha_p=.95,alpha_d=.9,maximum=100.)
LAGRANGE_LR=.035


def configure_budget(budget):
    """Select a predeclared independent rung and synchronize shared profile plans."""
    import run_sota_sb3 as shared
    global BUDGET, SEGMENT_STEPS
    check(budget in BUDGETS,"unregistered safe RL budget")
    shared.configure_budget(budget)
    BUDGET, SEGMENT_STEPS = shared.BUDGET, shared.SEGMENT_STEPS
    check(10*SEGMENT_STEPS==BUDGET,"incorrect profile allocation")


def protocol():
    p = dict(schema="sota_r1_pid_sac_v1",methods=list(METHODS),seeds=list(SEEDS),
        sb3="2.7.1",metadrive="0.4.3",state_schema=4,state_dim=62,action_dim=2,dt=.1,substeps=5,
        train_domain=[61000,63999],dev_domain=[64000,64026],final_reserved=[65000,65314],
        planned_budget=BUDGET,planned_budget_ladder=[32000,100000,200000],
        profile_order=[0,5,1,6,2,7,3,8,4,9],
        train_plans={str(s):[profile_plan(s,j) for j in range(10)] for s in SEEDS},
        reward="10*route_progress + 2*success - 2*first_collision - 2*first_offroad - .002/step",
        cost_names=list(COST_NAMES),cost_budgets=LIMITS.tolist(),cost_definition="first collision, first offroad, near conflict step/800",
        controller=dict(pid=COST_CONTROLLER,integral_lr=LAGRANGE_LR,update="once per completed non-budget-truncated episode"),
        network=[128,128],learning_rate=.0003,gamma=.99,
        sac=dict(buffer_size=200000,learning_starts=1000,batch_size=128,train_freq=1,gradient_steps=1,tau=.005),
        teacher_calls=0,runtime_assists=False,prior_matrix_sha256=STAGE01_JSON_SHA,
        final_accessed=False,r1_holdout_accessed=False)
    if BUDGET != 32000:
        p.update(schema="sota_r1_pid_sac_budget_v2",
            final_reserved=[65000,65599], initialization="independent from scratch at each rung",
            train_plans={str(seed):[profile_plan(seed,j) for j in range(10)] for seed in SEEDS},
            segment_steps=SEGMENT_STEPS, planned_budget_ladder=list(BUDGETS),
            prior_comparison="historical 32k reference only; not matched-budget evidence")
    return p


class Controller:
    def __init__(self,method):
        from src.agents.sota_pid_sac import IntegralLagrange,PIDLagrange
        self.impl=IntegralLagrange(LIMITS,lr=LAGRANGE_LR) if method=="sac_lag" else PIDLagrange(LIMITS,**COST_CONTROLLER)
    @property
    def multipliers(self):return self.impl.multipliers.copy()
    def update(self,cost):return self.impl.update(cost)


def worker_eval(a):
    import _bootstrap
    from src.agents.sota_pid_sac import CostAwareSAC
    from src.evaluation.learned_adapter_evaluator import evaluate
    from src.evaluation.safety_suite import SafetySuiteSpec
    payload=json.loads(a.eval_spec)
    check(payload in [s.to_dict() for v in eval_specs().values() for s in v],"unregistered evaluation cases")
    check(sha(a.model)==a.model_sha,"checkpoint hash mismatch")
    model=CostAwareSAC.load(a.model,device="cpu")
    class Agent:
        policy=model.policy
        fingerprint=a.model_sha
        def reset(self):pass
        def predict(self,obs,deterministic=True):
            action,_=model.predict(obs,deterministic=deterministic)
            return np.asarray(action,np.float32)
    spec=SafetySuiteSpec(**{**payload,"seeds":tuple(payload["seeds"])})
    e=config(a.seed,spec.metadrive_map,spec.traffic_density,spec.target_speed,spec.max_steps)
    evaluate(lambda name,seed:Agent(),e,list(spec.seeds),output=a.output,label="sota_pid:"+a.method)
    sys.stdout.flush();sys.stderr.flush();os._exit(0)


def run(a):
    import _bootstrap
    import torch
    from stable_baselines3.common.vec_env import DummyVecEnv
    from src.agents.sota_env import SotaGymEnv
    from src.agents.sota_pid_sac import CostAwareSAC,CostReplayBuffer
    check(a.seed in SEEDS and a.method in METHODS,"invalid SOTA PID arm")
    models=Path(a.models).resolve()
    base,curve,longitudinal=verify_r1(models,a.seed)
    root=Path(a.output).resolve()
    check(not root.exists() or not any(root.iterdir()),"choose an empty experiment directory")
    root.mkdir(parents=True,exist_ok=True)
    result=dict(schema="sota_r1_pid_sac_arm_v1",status="running",method=a.method,seed=a.seed,
        protocol=protocol(),frozen_r1_hashes=[sha(base),sha(curve),sha(longitudinal)],
        segments=[],suites={},actual_training_steps=0,teacher_calls=0,
        final_accessed=False,r1_holdout_accessed=False)
    write(root/"result.json",result)
    controller=Controller(a.method);previous=None
    try:
        subprocess.run([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],
            cwd=ROOT,check=True,timeout=180)
        d=read(root/"doctor.json")
        check(d["smoke_test"]=="passed" and d["real_steps_executed"]>0 and
              d["metadrive"]["source_version"]==d["metadrive"]["assets_version"]=="0.4.3","real MetaDrive 0.4.3 required")
        torch.set_num_threads(1)
        for j in range(10):
            p=profile_plan(a.seed,j);rng_seed=a.seed+10000*j
            torch.manual_seed(rng_seed);np.random.seed(rng_seed)
            raw=SotaGymEnv(config(a.seed,p["map"],p["density"],p["speed"],p["horizon"]),
                p["seed_pool"],SEGMENT_STEPS)
            env=DummyVecEnv([lambda raw=raw:raw])
            out=root/f"segment_{j:02d}";out.mkdir()
            try:
                if previous is None:
                    model=CostAwareSAC("MlpPolicy",env,device="cpu",seed=rng_seed,learning_rate=3e-4,
                        gamma=.99,policy_kwargs=dict(net_arch=[128,128],activation_fn=torch.nn.ReLU),
                        buffer_size=200000,learning_starts=1000,batch_size=128,train_freq=(1,"step"),
                        gradient_steps=1,tau=.005,verbose=0,replay_buffer_class=CostReplayBuffer)
                else:
                    prev=Path(previous);receipt=read(prev/"result.json")
                    check(receipt["method"]==a.method and receipt["seed"]==a.seed and receipt["segment"]==j-1
                        and receipt["status"]=="complete" and receipt["model_sha256"]==sha(prev/"model.zip")
                        and receipt["replay_sha256"]==sha(prev/"replay.pkl"),"previous segment identity mismatch")
                    model=CostAwareSAC.load(prev/"model.zip",env=env,device="cpu")
                    model.load_replay_buffer(prev/"replay.pkl")
                    check(isinstance(model.replay_buffer,CostReplayBuffer)
                        and model.replay_buffer.size()==receipt["cumulative_steps"]
                        and np.isfinite(model.replay_buffer.costs).all(),"cost replay buffer not restored")
                    model.set_random_seed(rng_seed)
                model.set_cost_multipliers(controller.multipliers)
                check(model.num_timesteps==j*SEGMENT_STEPS,"SB3 cumulative timestep mismatch")
                actor_before={k:v.detach().clone() for k,v in model.actor.state_dict().items()}
                cost_before={k:v.detach().clone() for k,v in model.cost_critic.state_dict().items()}
                updates_before=model._n_updates
                start=time.monotonic()
                model.learn(total_timesteps=SEGMENT_STEPS,reset_num_timesteps=False,progress_bar=False)
                elapsed=time.monotonic()-start
                check(model.num_timesteps-(j*SEGMENT_STEPS)==raw.world_steps==SEGMENT_STEPS,
                    "actual MetaDrive transition budget mismatch")
                actor_change=sum(float((v-actor_before[k]).abs().sum()) for k,v in model.actor.state_dict().items())
                cost_change=sum(float((v-cost_before[k]).abs().sum()) for k,v in model.cost_critic.state_dict().items())
                check(actor_change>0 and cost_change>0 and model._n_updates>updates_before,
                    "actor or cost critics did not train")
                # Update the controller on complete episodes only; the exact
                # segment-budget truncated tail is not treated as a full episode.
                complete=[e for e in raw.episodes if not e["budget_truncated"]]
                lambda_trace=[]
                for ep in complete:
                    lambda_trace.append(controller.update(ep["costs"]))
                model.set_cost_multipliers(controller.multipliers)
                model.save(out/"model.zip");model.save_replay_buffer(out/"replay.pkl")
                r=dict(status="complete",method=a.method,seed=a.seed,segment=j,profile=p,
                    rng_seed=rng_seed,world_steps=raw.world_steps,cumulative_steps=model.num_timesteps,
                    optimizer_updates=model._n_updates-updates_before,cumulative_optimizer_updates=model._n_updates,
                    actor_change_l1=actor_change,cost_critic_change_l1=cost_change,
                    complete_episodes=complete,partial_budget_episode_count=sum(e["budget_truncated"] for e in raw.episodes),
                    controller_updates=len(lambda_trace),lambda_before=result["segments"][-1]["lambda_after"] if result["segments"] else [0.,0.,0.],
                    lambda_trace=lambda_trace,lambda_after=controller.multipliers.tolist(),
                    elapsed_seconds=elapsed,model_sha256=sha(out/"model.zip"),
                    replay_sha256=sha(out/"replay.pkl"),replay_size=model.replay_buffer.size())
                check(r["world_steps"]==SEGMENT_STEPS and r["replay_size"]==r["cumulative_steps"],
                    "segment/replay size mismatch")
                result["segments"].append(r);result["actual_training_steps"]+=raw.world_steps
                write(out/"result.json",r);write(root/"result.json",result);previous=out
            finally:
                env.close()
        final=Path(previous)/"model.zip"
        result.update(model_sha256=sha(final),actual_optimizer_updates=sum(x["optimizer_updates"] for x in result["segments"]),
            final_cost_multipliers=controller.multipliers.tolist(),budget_matched=True)
        check(result["actual_training_steps"]==BUDGET,"actual training budget mismatch")
        for suite,specs in eval_specs().items():
            episodes=[];receipts=[]
            for spec in specs:
                out=root/suite/spec.name;out.mkdir(parents=True)
                h=sha(final)
                write(out/"request.json",dict(spec=spec.to_dict(),method=a.method,seed=a.seed,model_sha256=h))
                cmd=[sys.executable,str(Path(__file__).resolve()),"--eval-spec",json.dumps(spec.to_dict()),
                    "--method",a.method,"--seed",str(a.seed),"--model",str(final),"--model-sha",h,"--output",str(out)]
                with (out/"worker.log").open("w",encoding="utf-8") as log:
                    proc=subprocess.Popen(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,
                        env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
                    started=time.monotonic()
                    try:
                        while proc.poll() is None and time.monotonic()-started<300:
                            if (out/"evaluation.complete.json").is_file():break
                            time.sleep(.2)
                    finally:
                        if proc.poll() is None:
                            from evaluate_learned_route_suite import _terminate
                            _terminate(proc,grace=.5)
                episodes.extend(verify_eval(out,spec))
                receipts.append(dict(stage=spec.name,evaluation_sha256=sha(out/"evaluation.json"),
                    failure_sha256=sha(out/"failure_traces.json")))
            result["suites"][suite]=dict(episodes=episodes,metrics=score(episodes),receipts=receipts)
            write(root/"result.json",result)
        result["status"]="development_comparison_complete"
        write(root/"result.json",result)
        print(json.dumps({s:v["metrics"] for s,v in result["suites"].items()},indent=2))
    except Exception as exc:
        result.update(status="blocked_or_failed",error=str(exc));write(root/"result.json",result);raise


def summarize(paths,prior):
    check(sha(prior)==STAGE01_JSON_SHA,"SOTA-01 matrix identity mismatch")
    baseline=read(prior)
    check(baseline["status"]=="development_matrix_complete" and baseline["total_new_training_steps"]==288000
        and baseline["rollouts"]==324 and baseline["final_accessed"] is False,"incomplete SOTA-01 matrix")
    rows=[read(p) for p in paths]
    check(len(rows)==6 and {(r["method"],r["seed"]) for r in rows}=={(m,s) for m in METHODS for s in SEEDS},
        "all six PID-SAC arms required")
    for r in rows:
        check(r["status"]=="development_comparison_complete" and r["protocol"]==protocol()
            and r["actual_training_steps"]==BUDGET and r["teacher_calls"]==0
            and len(r["segments"])==10 and not r["final_accessed"] and not r["r1_holdout_accessed"],
            "incomplete or contaminated PID-SAC arm")
        for j,seg in enumerate(r["segments"]):
            check(seg["world_steps"]==SEGMENT_STEPS and seg["cumulative_steps"]==(j+1)*SEGMENT_STEPS
                and seg["profile"]==profile_plan(r["seed"],j) and seg["replay_size"]==seg["cumulative_steps"]
                and seg["optimizer_updates"]>0 and seg["model_sha256"] and seg["replay_sha256"] and seg["actor_change_l1"]>0
                and seg["cost_critic_change_l1"]>0,"segment training evidence invalid")
        for suite in STAGES:
            ep=r["suites"][suite]["episodes"];start,n=(64000,15) if suite=="capability" else (64015,12)
            check(len(ep)==n and {x["seed"] for x in ep}==set(range(start,start+n))
                and score(ep)==r["suites"][suite]["metrics"],"wrong evaluation set")
    agg={"stage01":baseline["aggregate"]}
    for m in METHODS:
        agg[m]={}
        for suite in STAGES:
            ep=[e for r in rows if r["method"]==m for e in r["suites"][suite]["episodes"]]
            agg[m][suite]=score(ep)
    return dict(status="development_pid_lagrangian_matrix_complete",aggregate=agg,arms=rows,
        prior_matrix_sha256=STAGE01_JSON_SHA,unique_development_scenarios=27,new_rollouts=162,
        new_training_steps=6*BUDGET,final_accessed=False,
        claim_boundary="three-cost extension of OmniSafe SACPID/SACLag with SB3 2.7.1; development only, not exact scalar-cost benchmark reproduction")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--method",choices=METHODS);p.add_argument("--seed",type=int,choices=SEEDS)
    p.add_argument("--models");p.add_argument("--output",required=True)
    p.add_argument("--eval-spec");p.add_argument("--model");p.add_argument("--model-sha")
    p.add_argument("--plan-only",action="store_true");p.add_argument("--summarize",nargs="+");p.add_argument("--prior")
    p.add_argument("--budget",type=int,choices=BUDGETS,default=32000)
    a=p.parse_args()
    configure_budget(a.budget)
    if a.plan_only:write(a.output,protocol())
    elif a.eval_spec:worker_eval(a)
    elif a.summarize:
        r=summarize(a.summarize,a.prior);write(a.output,r);print(json.dumps(r["aggregate"],indent=2))
    else:run(a)


if __name__=="__main__":main()
