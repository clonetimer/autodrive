"""SOTA-R1/04: EGPO-style risk-triggered expert takeover adaptation (not exact EGPO)."""
from __future__ import annotations
import argparse,json,os,subprocess,sys,time
from pathlib import Path
import numpy as np
from run_r1_rebuild import read,write
from r1_authority_audit import sha
from run_sota_sb3 import ROOT,SEEDS,SEGMENT_STEPS,profile_plan,eval_specs,config,verify_eval
from run_r1_frozen_validation import C0_HASH,PAIRS
from run_sota_imitation import STAGE01_JSON_SHA
from summarize_r1_rebuild import check,score,STAGES

LIMITS=np.array([.05,.05,.04,2.0],np.float64)
PID_CFG=dict(kp=.1,ki=.01,kd=.01,delay=15,alpha_p=.95,alpha_d=.9,maximum=100.)
BUDGET=32000
BUDGETS=(32000,100000,200000)
ALPHA=3.0
METHOD="egpo_adapted"


def verify_c0(models,seed):
    """Bind EGPO to the predeclared C0 teacher, never the mixed300 candidate."""
    check(seed in SEEDS,"invalid teacher lineage")
    p=Path(models)
    files=(p/"base.pt",p/"curve.pt",p/"longitudinal.pt")
    check(tuple(sha(x) for x in files)==(*PAIRS[seed],C0_HASH[seed]),"frozen C0 teacher hash mismatch")
    return files

def configure_budget(budget):
    """Select a predeclared independent rung and synchronize shared profile plans."""
    import run_sota_sb3 as shared
    global BUDGET, SEGMENT_STEPS
    check(budget in BUDGETS,"unregistered safe RL budget")
    shared.configure_budget(budget)
    BUDGET, SEGMENT_STEPS = shared.BUDGET, shared.SEGMENT_STEPS
    check(10*SEGMENT_STEPS==BUDGET,"incorrect profile allocation")


def protocol():
    p = dict(schema="sota_r1_egpo_adapted_v2",method=METHOD,seeds=list(SEEDS),
        source_repository="https://github.com/decisionforce/EGPO",source_license="MIT",
        original_stack=dict(python="3.7",metadrive="0.2.3",gym="0.19.0",ray="1.0.0",tensorflow="2.3.1"),
        adaptation=dict(expert="frozen R1 C0 teacher",takeover_trigger="shadow SafetySupervisor would intervene on learner proposal",
            expert_action="frozen R1 C0 action filtered by a separate SafetySupervisor",
            takeover_cost="one per contiguous takeover start",takeover_cost_limit_per_episode=2.0,
            original_expert_gaussian_likelihood_replaced=True,conservative_alpha=ALPHA,
            takeover_data_discard=False,cost_critic="four-channel twin critic including takeover-start cost",pid=PID_CFG),
        teacher_source_run=46147803653,teacher_source_arm="c0",
        teacher_hashes={str(s):list((*PAIRS[s],C0_HASH[s])) for s in SEEDS},
        state_dim=62,action_dim=2,dt=.1,substeps=5,train_domain=[61000,63999],
        dev_domain=[64000,64399],dev_scenarios_used=[64000,64026],final_reserved=[65000,65599],budget=BUDGET,
        teacher_calls_per_arm=BUDGET,smoke_steps_per_arm=400,smoke_reuse=False,cost_names=["collision","offroad","near_conflict","takeover_start"],cost_budgets=LIMITS.tolist(),profile_order=[0,5,1,6,2,7,3,8,4,9],
        reward="10*route_progress + 2*success - 2*first_collision - 2*first_offroad - .002/step",
        runtime_teacher_or_supervisor=False,final_accessed=False,r1_holdout_accessed=False,
        prior_stage01_matrix_sha256=STAGE01_JSON_SHA)
    if BUDGET != 32000:
        p.update(schema="sota_r1_egpo_adapted_budget_v3",
            final_reserved=[65000,65599], initialization="independent from scratch at each rung",
            train_plans={str(seed):[profile_plan(seed,j) for j in range(10)] for seed in SEEDS},
            segment_steps=SEGMENT_STEPS, planned_budget_ladder=list(BUDGETS),
            prior_comparison="historical 32k reference only; not matched-budget evidence")
    return p

def eval_worker(a):
    import _bootstrap
    from src.agents.sota_pid_sac import EGPOCostAwareSAC
    from src.evaluation.learned_adapter_evaluator import evaluate
    from src.evaluation.safety_suite import SafetySuiteSpec
    payload=json.loads(a.eval_spec)
    check(payload in [s.to_dict() for v in eval_specs().values() for s in v],"unregistered eval")
    check(sha(a.model)==a.model_sha,"model hash mismatch")
    model=EGPOCostAwareSAC.load(a.model,device="cpu")
    class Agent:
        policy=model.policy
        fingerprint=a.model_sha
        def reset(self):pass
        def predict(self,obs,deterministic=True):
            action,_=model.predict(obs,deterministic=deterministic);return np.asarray(action,np.float32)
    spec=SafetySuiteSpec(**{**payload,"seeds":tuple(payload["seeds"])})
    e=config(a.seed,spec.metadrive_map,spec.traffic_density,spec.target_speed,spec.max_steps)
    evaluate(lambda name,seed:Agent(),e,list(spec.seeds),output=a.output,label="sota_egpo_adapted")
    sys.stdout.flush();sys.stderr.flush();os._exit(0)

def smoke_worker(a):
    import _bootstrap,torch
    from stable_baselines3.common.vec_env import DummyVecEnv
    from src.agents.sota_pid_sac import EGPOCostAwareSAC,EGPOCostReplayBuffer
    from src.agents.sota_egpo_env import EGPOExpertEnv
    base,lateral,c0=verify_c0(Path(a.models).resolve(),a.seed)
    p=profile_plan(a.seed,0)
    torch.set_num_threads(1)
    raw=EGPOExpertEnv(config(a.seed,p["map"],p["density"],p["speed"],p["horizon"]),
        p["seed_pool"],400,base,lateral,c0)
    env=DummyVecEnv([lambda:raw])
    try:
        model=EGPOCostAwareSAC("MlpPolicy",env,device="cpu",seed=a.seed+900000,
            learning_rate=3e-4,gamma=.99,policy_kwargs=dict(net_arch=[128,128],activation_fn=torch.nn.ReLU),
            buffer_size=1000,learning_starts=32,batch_size=32,train_freq=(1,"step"),
            gradient_steps=1,tau=.005,verbose=0,replay_buffer_class=EGPOCostReplayBuffer)
        model.set_conservative_alpha(ALPHA)
        model.learn(total_timesteps=400,progress_bar=False)
        check(model.num_timesteps==raw.world_steps==raw.teacher_calls==model.replay_buffer.size()==400
            and model._n_updates>0,"real EGPO smoke budget/update mismatch")
        write(a.output,dict(status="passed",world_steps=raw.world_steps,teacher_calls=raw.teacher_calls,
            takeovers=raw.total_takeovers,takeover_starts=raw.total_takeover_starts,
            expert_filter_interventions=raw.total_expert_filter_interventions,cost_dim=model.cost_dim,optimizer_updates=model._n_updates,
            conservative_updates=model.conservative_updates,conservative_samples=model.conservative_samples,
            reused=False))
    finally:env.close()

def run(a):
    import _bootstrap,torch
    from stable_baselines3.common.vec_env import DummyVecEnv
    from src.agents.sota_pid_sac import EGPOCostAwareSAC,EGPOCostReplayBuffer,PIDLagrange
    from src.agents.sota_egpo_env import EGPOExpertEnv
    check(a.seed in SEEDS and a.method==METHOD,"invalid arm")
    base,lateral,c0=verify_c0(Path(a.models).resolve(),a.seed)
    root=Path(a.output).resolve()
    check(not root.exists() or not any(root.iterdir()),"output must be empty")
    root.mkdir(parents=True,exist_ok=True)
    result=dict(schema="sota_r1_egpo_arm_v2",status="running",method=METHOD,seed=a.seed,
        protocol=protocol(),teacher_hashes=[sha(base),sha(lateral),sha(c0)],segments=[],suites={},
        actual_training_steps=0,teacher_calls=0,takeovers=0,takeover_starts=0,expert_filter_interventions=0,final_accessed=False,r1_holdout_accessed=False)
    write(root/"result.json",result)
    controller=PIDLagrange(LIMITS,**PID_CFG);previous=None
    try:
        subprocess.run([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],
            cwd=ROOT,check=True,timeout=180)
        d=read(root/"doctor.json")
        check(d["smoke_test"]=="passed" and d["real_steps_executed"]>0 and
            d["metadrive"]["source_version"]==d["metadrive"]["assets_version"]=="0.4.3","real simulator required")
        subprocess.run([sys.executable,str(Path(__file__).resolve()),"--smoke-run","--seed",str(a.seed),
            "--models",str(Path(a.models).resolve()),"--output",str(root/"egpo_smoke.json")],
            cwd=ROOT,check=True,timeout=600)
        smoke=read(root/"egpo_smoke.json")
        check(smoke["status"]=="passed" and smoke["world_steps"]==smoke["teacher_calls"]==400
            and smoke["cost_dim"]==4 and smoke["reused"] is False,"real EGPO smoke required")
        result["smoke"]=smoke;write(root/"result.json",result)
        torch.set_num_threads(1)
        for j in range(10):
            p=profile_plan(a.seed,j);seed=a.seed+10000*j
            torch.manual_seed(seed);np.random.seed(seed)
            raw=EGPOExpertEnv(config(a.seed,p["map"],p["density"],p["speed"],p["horizon"]),
                p["seed_pool"],SEGMENT_STEPS,base,lateral,c0)
            env=DummyVecEnv([lambda raw=raw:raw]);out=root/f"segment_{j:02d}";out.mkdir()
            try:
                if previous is None:
                    model=EGPOCostAwareSAC("MlpPolicy",env,device="cpu",seed=seed,learning_rate=3e-4,gamma=.99,
                        policy_kwargs=dict(net_arch=[128,128],activation_fn=torch.nn.ReLU),buffer_size=200000,
                        learning_starts=1000,batch_size=128,train_freq=(1,"step"),gradient_steps=1,tau=.005,
                        verbose=0,replay_buffer_class=EGPOCostReplayBuffer)
                else:
                    prev=Path(previous);old=read(prev/"result.json")
                    check(old["status"]=="complete" and old["segment"]==j-1 and
                        old["model_sha256"]==sha(prev/"model.zip") and old["replay_sha256"]==sha(prev/"replay.pkl"),
                        "previous checkpoint mismatch")
                    model=EGPOCostAwareSAC.load(prev/"model.zip",env=env,device="cpu")
                    model.load_replay_buffer(prev/"replay.pkl")
                    check(isinstance(model.replay_buffer,EGPOCostReplayBuffer) and
                        model.replay_buffer.size()==old["cumulative_steps"],"replay restore mismatch")
                    model.set_random_seed(seed)
                model.set_cost_multipliers(controller.multipliers);model.set_conservative_alpha(ALPHA)
                check(model.num_timesteps==j*SEGMENT_STEPS,"timestep chain mismatch")
                ab={k:v.detach().clone() for k,v in model.actor.state_dict().items()}
                cb={k:v.detach().clone() for k,v in model.cost_critic.state_dict().items()}
                cu,cs,nu=model.conservative_updates,model.conservative_samples,model._n_updates
                start=time.monotonic();model.learn(total_timesteps=SEGMENT_STEPS,reset_num_timesteps=False,progress_bar=False)
                elapsed=time.monotonic()-start
                check(model.num_timesteps-j*SEGMENT_STEPS==raw.world_steps==raw.teacher_calls==SEGMENT_STEPS,
                    "world-step/teacher-call budget mismatch")
                ac=sum(float((v-ab[k]).abs().sum()) for k,v in model.actor.state_dict().items())
                cc=sum(float((v-cb[k]).abs().sum()) for k,v in model.cost_critic.state_dict().items())
                check(ac>0 and cc>0 and model._n_updates>nu,"actor/critic failed to update")
                complete=[e for e in raw.episodes if not e["budget_truncated"]]
                trace=[controller.update(e["costs"]) for e in complete]
                model.set_cost_multipliers(controller.multipliers);model.set_conservative_alpha(ALPHA)
                model.save(out/"model.zip");model.save_replay_buffer(out/"replay.pkl")
                rec=dict(status="complete",method=METHOD,seed=a.seed,segment=j,profile=p,rng_seed=seed,
                    world_steps=raw.world_steps,teacher_calls=raw.teacher_calls,takeovers=raw.total_takeovers,
                    takeover_rate=raw.total_takeovers/max(1,raw.teacher_calls),episodes=raw.episodes,
                    complete_episode_count=len(complete),takeover_starts=raw.total_takeover_starts,
                    expert_filter_interventions=raw.total_expert_filter_interventions,
                    pid_updates=trace,cumulative_steps=model.num_timesteps,
                    optimizer_updates=model._n_updates-nu,actor_change_l1=ac,cost_critic_change_l1=cc,
                    conservative_updates=model.conservative_updates-cu,conservative_samples=model.conservative_samples-cs,
                    lambda_after=controller.multipliers.tolist(),elapsed_seconds=elapsed,
                    model_sha256=sha(out/"model.zip"),replay_sha256=sha(out/"replay.pkl"),replay_size=model.replay_buffer.size())
                check(rec["replay_size"]==rec["cumulative_steps"],"replay count mismatch")
                result["segments"].append(rec);result["actual_training_steps"]+=raw.world_steps
                result["teacher_calls"]+=raw.teacher_calls;result["takeovers"]+=raw.total_takeovers
                result["takeover_starts"]+=raw.total_takeover_starts
                result["expert_filter_interventions"]+=raw.total_expert_filter_interventions
                write(out/"result.json",rec);write(root/"result.json",result);previous=out
            finally:env.close()
        final=Path(previous)/"model.zip"
        result.update(model_sha256=sha(final),actual_optimizer_updates=sum(x["optimizer_updates"] for x in result["segments"]),
            takeover_rate=result["takeovers"]/max(1,result["teacher_calls"]),
            conservative_updates=sum(x["conservative_updates"] for x in result["segments"]),
            conservative_samples=sum(x["conservative_samples"] for x in result["segments"]),
            final_cost_multipliers=controller.multipliers.tolist(),budget_matched=True)
        check(result["actual_training_steps"]==result["teacher_calls"]==BUDGET,"training budget mismatch")
        for suite,specs in eval_specs().items():
            episodes=[]
            for spec in specs:
                out=root/suite/spec.name;out.mkdir(parents=True);h=sha(final)
                write(out/"request.json",dict(spec=spec.to_dict(),model_sha256=h,teacher_at_inference=False))
                cmd=[sys.executable,str(Path(__file__).resolve()),"--eval-spec",json.dumps(spec.to_dict()),
                    "--seed",str(a.seed),"--model",str(final),"--model-sha",h,"--output",str(out)]
                with (out/"worker.log").open("w",encoding="utf-8") as log:
                    proc=subprocess.Popen(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,start_new_session=True,
                        env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
                    t=time.monotonic()
                    try:
                        while proc.poll() is None and time.monotonic()-t<300:
                            if (out/"evaluation.complete.json").is_file():break
                            time.sleep(.2)
                    finally:
                        if proc.poll() is None:
                            from evaluate_learned_route_suite import _terminate
                            _terminate(proc,grace=.5)
                episodes.extend(verify_eval(out,spec))
            result["suites"][suite]=dict(episodes=episodes,metrics=score(episodes))
            write(root/"result.json",result)
        result["status"]="development_comparison_complete";write(root/"result.json",result)
    except Exception as exc:
        result.update(status="blocked_or_failed",error=str(exc));write(root/"result.json",result);raise

def summarize(paths):
    rows=[read(p) for p in paths]
    check(len(rows)==3 and {(r["method"],r["seed"]) for r in rows}=={(METHOD,s) for s in SEEDS},
        "all three EGPO-adapted lineages required")
    for r in rows:
        check(r["status"]=="development_comparison_complete" and r["protocol"]==protocol()
            and r["teacher_hashes"]==list((*PAIRS[r["seed"]],C0_HASH[r["seed"]]))
            and r["actual_training_steps"]==r["teacher_calls"]==BUDGET and len(r["segments"])==10
            and r["smoke"]["status"]=="passed" and r["smoke"]["world_steps"]==r["smoke"]["teacher_calls"]==400
            and r["smoke"]["reused"] is False and r["smoke"]["cost_dim"]==4 and r["takeover_starts"]>0
            and not r["final_accessed"] and not r["r1_holdout_accessed"],"incomplete EGPO result")
        for j,seg in enumerate(r["segments"]):
            check(seg["world_steps"]==seg["teacher_calls"]==SEGMENT_STEPS and
                seg["cumulative_steps"]==(j+1)*SEGMENT_STEPS and seg["replay_size"]==seg["cumulative_steps"]
                and seg["profile"]==profile_plan(r["seed"],j) and seg["optimizer_updates"]>0
                and seg["actor_change_l1"]>0 and seg["cost_critic_change_l1"]>0
                and seg["model_sha256"] and seg["replay_sha256"],"segment evidence mismatch")
        for suite in STAGES:
            ep=r["suites"][suite]["episodes"];start,n=(64000,15) if suite=="capability" else (64015,12)
            check(len(ep)==n and {x["seed"] for x in ep}==set(range(start,start+n))
                and score(ep)==r["suites"][suite]["metrics"],"wrong evaluation scenarios")
    agg={s:score([e for r in rows for e in r["suites"][s]["episodes"]]) for s in STAGES}
    return dict(status="development_egpo_adapted_matrix_complete",aggregate=agg,arms=rows,
        unique_development_scenarios=27,new_rollouts=81,total_new_training_steps=3*BUDGET,
        total_teacher_calls=3*BUDGET,smoke_world_steps=1200,smoke_teacher_calls=1200,total_takeovers=sum(r["takeovers"] for r in rows),
        total_takeover_starts=sum(r["takeover_starts"] for r in rows),
        total_expert_filter_interventions=sum(r["expert_filter_interventions"] for r in rows),
        mean_takeover_rate=float(np.mean([r["takeover_rate"] for r in rows])),final_accessed=False,
        claim_boundary="EGPO-style adapted learner-triggered C0 takeover with a four-cost SAC-PID controller; not exact EGPO reproduction")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--method",default=METHOD,choices=[METHOD]);p.add_argument("--seed",type=int,choices=SEEDS)
    p.add_argument("--models");p.add_argument("--output",required=True);p.add_argument("--eval-spec")
    p.add_argument("--smoke-run",action="store_true");p.add_argument("--model");p.add_argument("--model-sha");p.add_argument("--plan-only",action="store_true")
    p.add_argument("--summarize",nargs="+");p.add_argument("--budget",type=int,choices=BUDGETS,default=32000)
    a=p.parse_args()
    configure_budget(a.budget)
    if a.plan_only:write(a.output,protocol())
    elif a.smoke_run:smoke_worker(a)
    elif a.eval_spec:eval_worker(a)
    elif a.summarize:
        r=summarize(a.summarize);write(a.output,r);print(json.dumps(r["aggregate"],indent=2))
    else:run(a)

if __name__=="__main__":main()
