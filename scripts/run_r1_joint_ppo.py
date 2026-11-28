"""R1-07A joint residual Lagrangian PPO on the matched R1-06 train cases."""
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
from run_r1_curriculum import PROFILES
from run_r1_curriculum_comparison import PAIRS,INIT,verify_pair,read_candidate
from summarize_r1_rebuild import check,STAGES

ROOT=Path(__file__).resolve().parents[1]
C0_HASH={
    101:"5e3b810ec2444d76d9e69454636fcea034c111302f45966323d91dccee0d5e93",
    202:"f3bcc68c50ae4f212fddbb5b9c7afbb729a06bc562d9b4045f99131f73aecd08",
    303:"24bfae6d911f1db7b3e162b70efe94a038b743867cadbd2e23e1058691f3f9f6",
}
ARMS=("JL",)
ROUNDS=4


def spec_for(round_index,profile_index):
    if not 0<=round_index<ROUNDS or not 0<=profile_index<len(PROFILES):
        raise ValueError("invalid training round/profile")
    name,road,density,speed,horizon=PROFILES[profile_index]
    return dict(name=name,metadrive_map=road,traffic_density=density,
        target_speed=speed,max_steps=horizon,seeds=[59000+100*round_index+profile_index])


def anchor_audit(baseline,c0_root,lineage):
    base=baseline/"capability/model.pt";lateral=baseline/"curve/curve_route_adapter.pt";c0=c0_root/"adapter.pt"
    a=verify_pair(baseline,base,lateral)
    r=read(c0_root/"result.json")
    check(a["seed"]==lineage and r["status"]=="development_evaluated_not_promoted" and
          r["lineage"]==lineage and r["arm"]=="C0" and
          r["validation_accessed"] is False and r["release_accessed"] is False and
          r["artifact"]["sha256"]==sha(c0)==C0_HASH[lineage] and
          (r["hashes"]["base"],r["hashes"]["lateral"])==PAIRS[lineage],"wrong archived C0 anchor")
    for suite in STAGES:
        read_candidate(c0_root,suite,a["hashes"],C0_HASH[lineage])
    return base,lateral,c0,a["hashes"]


def collect_worker(a):
    import _bootstrap
    import numpy as np
    import torch
    from src.evaluation.safety_suite import SafetySuiteSpec
    from evaluate_learned_route_suite import _env_for_model
    from src.multi_agent.marl_env import make_parallel_env
    from src.navigation.r1_temporal_authority import R1TemporalDrivingAgent
    from src.navigation.r1_joint_residual import load_joint,bounded_joint_action,sample_matched,STEER_CAP,MAX_DELTA
    from src.agents.r1_constrained_ppo import signals
    check(a.seed in PAIRS and (sha(a.base),sha(a.lateral))==PAIRS[a.seed] and
          sha(a.c0)==C0_HASH[a.seed],"frozen anchor mismatch")
    spec=spec_for(a.round,a.profile)
    s=SafetySuiteSpec(**{**spec,"seeds":tuple(spec["seeds"])})
    cfg=s.env(_env_for_model(a.base,False,1.8,.68,False))
    check(not cfg.dataset and not cfg.safety_supervisor and not cfg.route_assist,"raw MetaDrive required")
    torch.set_num_threads(1)
    anchor=R1TemporalDrivingAgent(a.base,a.lateral,a.c0)
    policy,_=load_joint(a.adapter,a.base,a.lateral,a.c0)
    torch.manual_seed(INIT[a.seed]+1000+100*a.round+a.profile)
    steering_rng=torch.Generator(device="cpu").manual_seed(INIT[a.seed]+101000+100*a.round+a.profile)
    env=make_parallel_env(cfg)
    rows={k:[] for k in ("state","anchor","latent","log_prob","value","signals","action")}
    collision=offroad=success=False;done=False
    try:
        obs,_=env.reset(seed=s.seeds[0]);anchor.reset()
        for step in range(s.max_steps):
            state=np.asarray(obs["agent0"],np.float32)
            base_action=anchor.predict(state,deterministic=True)
            with torch.no_grad():
                at=torch.as_tensor(base_action[None]);st=torch.as_tensor(state[None])
                dist,v=policy(st,at)
                z=sample_matched(dist,steering_rng)
                u=bounded_joint_action(at,z)[0].numpy().astype(np.float32)
                lp=float(dist.log_prob(z)[0]);value=v[0].numpy().copy()
            check(np.isfinite(u).all() and abs(u[0]-base_action[0])<=STEER_CAP+1e-6 and abs(u[1]-base_action[1])<=MAX_DELTA+1e-6,
                  "joint residual action contract")
            nxt,_,term,trunc,infos=env.step({"agent0":u});i=infos["agent0"]
            check(i["backend"]=="metadrive" and i["scenario_seed"]==s.seeds[0] and
                  not i["safety_intervention"] and not i["route_assist_intervention"] and
                  np.allclose(i["applied_action"],u,atol=1e-7,rtol=0),"simulator action mismatch")
            signal=signals(i,collision,offroad)
            collision|=bool(i["collision"]);offroad|=bool(i["out_of_road"])
            success|=bool(i["success"])
            for k,vv in zip(rows,(state.copy(),base_action.copy(),z[0].numpy().copy(),lp,value,signal,u.copy())):
                rows[k].append(vv)
            done=bool(term["agent0"] or trunc["agent0"])
            if done:break
            obs={name:nxt[name] for name in env.agents}
        check(done,"episode failed to terminate within configured horizon")
        data={k:np.asarray(v,np.float32) for k,v in rows.items()}
        check(all(np.isfinite(v).all() for v in data.values()),"nonfinite rollout")
        p=Path(a.output);p.parent.mkdir(parents=True,exist_ok=True)
        np.savez_compressed(p,**data)
        write(p.with_suffix(".json"),dict(status="complete",spec=spec,steps=len(data["state"]),
            data_sha256=sha(p),policy_sha256=sha(a.adapter),collision=collision,offroad=offroad,
            success=success and not collision and not offroad,truncated=bool(trunc["agent0"]),
            totals=data["signals"].sum(axis=0).tolist(),route_completion=float(i["route_completion"])))
        sys.stdout.flush();sys.stderr.flush();os._exit(0)
    finally:
        env.close()


def eval_worker(a):
    import _bootstrap
    from src.evaluation.safety_suite import SafetySuiteSpec
    from src.evaluation.learned_adapter_evaluator import evaluate
    from evaluate_learned_route_suite import _env_for_model
    from src.navigation.r1_joint_residual import JointDrivingAgent
    from src.evaluation.capability_suite import standard_capability_suite
    from src.evaluation.interaction_suite import interaction_stress_suite
    check(a.seed in PAIRS and (sha(a.base),sha(a.lateral))==PAIRS[a.seed] and sha(a.c0)==C0_HASH[a.seed],"anchor mismatch")
    payload=json.loads(a.eval_spec)
    allowed=[s.to_dict() for f in (standard_capability_suite,interaction_stress_suite) for s in f("r1_rebuild_dev",3)]
    check(payload in allowed,"only fixed consumed development scenarios allowed")
    spec=SafetySuiteSpec(**{**payload,"seeds":tuple(payload["seeds"])})
    cfg=spec.env(_env_for_model(a.base,False,1.8,.68,False))
    check(not cfg.dataset and not cfg.route_assist and not cfg.safety_supervisor,"raw procedural evaluation only")
    agent=JointDrivingAgent(a.base,a.lateral,a.c0,a.adapter)
    evaluate(lambda name,seed:agent,cfg,list(spec.seeds),output=a.output,label="r1_joint:"+spec.name)
    sys.stdout.flush();sys.stderr.flush();os._exit(0)


def evaluate_suite(root,suite,base,lateral,c0,adapter,lineage):
    import _bootstrap
    from src.evaluation.capability_suite import standard_capability_suite
    from src.evaluation.interaction_suite import interaction_stress_suite
    from evaluate_learned_route_suite import _stage_request,_stage_committed,_merge,_terminate
    specs=(standard_capability_suite if suite=="capability" else interaction_stress_suite)("r1_rebuild_dev",3)
    directory=root/suite;directory.mkdir()
    runtime=[]
    for spec in specs:
        out=directory/spec.name;out.mkdir()
        expected=_stage_request(str(base),spec,False,1.8,.68,False,lateral_adapter=str(lateral),longitudinal_adapter=str(adapter))
        expected["r1_anchor_sha256"]=sha(c0)
        write(out/"stage_request.json",expected)
        cmd=[sys.executable,str(Path(__file__).resolve()),"--eval-spec",json.dumps(spec.to_dict()),
             "--seed",str(lineage),"--base",str(base),"--lateral",str(lateral),"--c0",str(c0),
             "--adapter",str(adapter),"--output",str(out)]
        started=time.monotonic()
        with (out/"worker.log").open("w",encoding="utf-8") as log:
            p=subprocess.Popen(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,
                env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"},start_new_session=True)
            try:
                while p.poll() is None and time.monotonic()-started<240:
                    if _stage_committed(out,expected):break
                    time.sleep(.2)
            finally:
                if p.poll() is None:_terminate(p,grace=.5)
        ok=_stage_committed(out,expected)
        runtime.append(dict(stage=spec.name,elapsed_seconds=time.monotonic()-started,
                            return_code=p.poll(),report_complete=ok))
        check(ok,f"incomplete raw evaluation {out}")
    _merge(directory,specs,"r1_joint",runtime)


def run(a):
    import _bootstrap
    import numpy as np
    import torch
    from src.agents.r1_constrained_ppo import BUDGETS,COST_NAMES,dual_update
    from src.agents.r1_joint_ppo import update
    from src.navigation.r1_joint_residual import JointResidualPolicy,save_joint,STEER_CAP,MAX_DELTA
    from src.navigation.r1_temporal_authority import load_r1_adapter
    baseline=Path(a.baseline).resolve();c0_root=Path(a.c0_root).resolve();root=Path(a.output).resolve()
    check(a.seed in PAIRS and a.arm in ARMS,"unknown experiment")
    base,lateral,c0,hashes=anchor_audit(baseline,c0_root,a.seed)
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("choose empty experiment directory")
    root.mkdir(parents=True,exist_ok=True)
    report=dict(schema="r1_joint_residual_ppo_v1",status="running",lineage=a.seed,arm=a.arm,
        hashes=hashes,anchor_sha256=sha(c0),seed_range=[59000,59399],rounds=[],suites={},
        validation_accessed=False,release_accessed=False,cost_names=list(COST_NAMES),
        cost_budgets=BUDGETS.tolist(),planned_episodes=ROUNDS*len(PROFILES),
        steering_cap=STEER_CAP,longitudinal_cap=MAX_DELTA,matched_control_run=46141026583)
    write(root/"result.json",report)
    try:
        subprocess.run([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],
            cwd=ROOT,check=True,timeout=180)
        doc=read(root/"doctor.json")
        check(doc["smoke_test"]=="passed" and doc["real_steps_executed"]>0 and
              doc["metadrive"]["source_version"]==doc["metadrive"]["assets_version"]=="0.4.3","real simulator required")
        torch.set_num_threads(2);torch.manual_seed(INIT[a.seed]+600)
        anchor_model,_=load_r1_adapter(c0,base,lateral)
        model=JointResidualPolicy(anchor_model.config.state_dim)
        optimizer=torch.optim.Adam(model.parameters(),lr=1e-4)
        dual=np.full(3,.5,np.float32)
        start_actor={k:v.detach().clone() for k,v in model.actor.state_dict().items()}
        start_steering={k:v.detach().clone() for k,v in model.steering_actor.state_dict().items()}
        path=root/"initial.pt"
        save_joint(path,model,base,lateral,c0,{"status":"initial"})
        for rnd in range(ROUNDS):
            directory=root/f"round_{rnd}";directory.mkdir()
            episodes=[];metadata=[]
            for j in range(len(PROFILES)):
                npz=directory/f"profile_{j}.npz"
                command=[sys.executable,str(Path(__file__).resolve()),"--collect","--seed",str(a.seed),
                    "--round",str(rnd),"--profile",str(j),"--base",str(base),"--lateral",str(lateral),
                    "--c0",str(c0),"--adapter",str(path),"--output",str(npz)]
                with npz.with_suffix(".log").open("w",encoding="utf-8") as log:
                    subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=240,
                        env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
                m=read(npz.with_suffix(".json"))
                check(m["status"]=="complete" and m["spec"]==spec_for(rnd,j) and
                      m["policy_sha256"]==sha(path) and m["data_sha256"]==sha(npz),"rollout provenance mismatch")
                with np.load(npz,allow_pickle=False) as f:ep={k:f[k] for k in f.files}
                n=m["steps"]
                check(n>0 and ep["state"].shape==(n,model.state_dim) and ep["signals"].shape==ep["value"].shape==(n,4) and
                      ep["anchor"].shape==ep["action"].shape==(n,2) and ep["latent"].shape==(n,2) and ep["log_prob"].shape==(n,) and
                      all(np.isfinite(v).all() for v in ep.values()),"invalid rollout arrays")
                check(np.allclose(ep["signals"].sum(axis=0),m["totals"],atol=1e-5,rtol=1e-5) and
                      np.max(np.abs(ep["action"][:,0]-ep["anchor"][:,0]))<=STEER_CAP+1e-6 and
                      np.max(np.abs(ep["action"][:,1]-ep["anchor"][:,1]))<=MAX_DELTA+1e-6,"rollout totals/action mismatch")
                check(round(float(ep["signals"][:,1].sum()))==int(m["collision"]) and
                      round(float(ep["signals"][:,2].sum()))==int(m["offroad"]),"cost event mismatch")
                episodes.append(ep);metadata.append(m)
            costs=np.mean([ep["signals"][:,1:].sum(axis=0) for ep in episodes],axis=0)
            old_dual=dual.copy();dual=dual_update(dual,costs,True)
            fit=update(model,optimizer,episodes,dual,INIT[a.seed]+rnd)
            path=directory/"residual.pt"
            artifact=save_joint(path,model,base,lateral,c0,dict(lineage=a.seed,arm=a.arm,round=rnd))
            report["rounds"].append(dict(round=rnd,episodes=metadata,world_steps=sum(m["steps"] for m in metadata),
                mean_episode_cost=costs.tolist(),dual_before=old_dual.tolist(),dual_after=dual.tolist(),
                fit=fit,artifact=artifact,
                mean_abs_residual=np.mean(np.concatenate([np.abs(e["action"]-e["anchor"]) for e in episodes]),axis=0).tolist(),
                max_abs_residual=np.max(np.concatenate([np.abs(e["action"]-e["anchor"]) for e in episodes]),axis=0).tolist()))
            write(root/"result.json",report)
        changed=sum(float((v-start_actor[k]).abs().sum()) for k,v in model.actor.state_dict().items())
        steering_changed=sum(float((v-start_steering[k]).abs().sum()) for k,v in model.steering_actor.state_dict().items())
        check(changed>0 and steering_changed>0,"both actor heads must update")
        report["steering_actor_parameter_change_l1"]=steering_changed
        final=root/"residual.pt"
        report["artifact"]=save_joint(final,model,base,lateral,c0,dict(lineage=a.seed,arm=a.arm,rounds=ROUNDS))
        report["actor_parameter_change_l1"]=changed
        report["actual_world_steps"]=sum(r["world_steps"] for r in report["rounds"])
        report["actual_episodes"]=sum(len(r["episodes"]) for r in report["rounds"])
        check(report["actual_episodes"]==report["planned_episodes"],"episode budget mismatch")
        for suite in STAGES:
            evaluate_suite(root,suite,base,lateral,c0,final,a.seed)
            old,bm=read_candidate(c0_root,suite,hashes,C0_HASH[a.seed])
            new,cm=read_candidate(root,suite,hashes,sha(final))
            check(set(old)==set(new),"unpaired development evaluation")
            report["suites"][suite]=dict(anchor=bm,candidate=cm,
                failure_to_success=sum(not old[k]["success"] and new[k]["success"] for k in new),
                success_to_failure=sum(old[k]["success"] and not new[k]["success"] for k in new))
            write(root/"result.json",report)
        report["status"]="development_evaluated_not_promoted"
        write(root/"result.json",report)
        print(json.dumps({k:v for k,v in report.items() if k!="rounds"},indent=2))
    except Exception as e:
        report.update(status="blocked_or_failed",error=str(e))
        write(root/"result.json",report)
        raise


def summarize(paths):
    rows=[read(p) for p in paths]
    check(len(rows)==3 and {(r["lineage"],r["arm"]) for r in rows}=={(s,a) for s in PAIRS for a in ARMS},"all three joint arms required")
    for r in rows:
        check(r["status"]=="development_evaluated_not_promoted" and r["validation_accessed"] is False and
              r["release_accessed"] is False and r["anchor_sha256"]==C0_HASH[r["lineage"]] and
              r["actual_episodes"]==ROUNDS*len(PROFILES) and r["actual_world_steps"]>0 and
              r["actor_parameter_change_l1"]>0 and r["steering_actor_parameter_change_l1"]>0 and
              r["steering_cap"]==.04 and r["longitudinal_cap"]==.25 and r["matched_control_run"]==46141026583,"incomplete or contaminated arm")
        check(len(r["rounds"])==ROUNDS,"missing training round")
        for i,rd in enumerate(r["rounds"]):
            check([m["spec"] for m in rd["episodes"]]==[spec_for(i,j) for j in range(len(PROFILES))],"training scenario mismatch")
    agg={a:{s:{k:sum(r["suites"][s]["candidate"][k] for r in rows if r["arm"]==a)
        for k in ("episodes","success","collision","offroad","catastrophic","world_steps")} for s in STAGES} for a in ARMS}
    return dict(status="development_comparison_complete",aggregate=agg,arms=rows,
        holdout_accessed=False,claim_boundary="finite development experiment; matched R1-06 L comparison requires completed archived control; no promotion")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline");p.add_argument("--c0-root");p.add_argument("--seed",type=int,choices=PAIRS)
    p.add_argument("--arm",choices=ARMS);p.add_argument("--output",required=True)
    p.add_argument("--collect",action="store_true");p.add_argument("--round",type=int);p.add_argument("--profile",type=int)
    p.add_argument("--eval-spec");p.add_argument("--base");p.add_argument("--lateral");p.add_argument("--c0");p.add_argument("--adapter")
    p.add_argument("--summarize",nargs="+")
    a=p.parse_args()
    if a.collect:collect_worker(a)
    elif a.eval_spec:eval_worker(a)
    elif a.summarize:
        r=summarize(a.summarize);write(a.output,r);print(json.dumps(r["aggregate"],indent=2))
    else:run(a)


if __name__=="__main__":
    main()
