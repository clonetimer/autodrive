"""R1-10A: semantic BEV+motion distillation versus motion-only ablation.

One predeclared source lineage (101), real MetaDrive collection, same data and
student initialization. BEV is simulator ground-truth raster, not a camera.
"""
from __future__ import annotations
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from r1_authority_audit import sha
from run_r1_rebuild import read,write
from run_r1_curriculum import PROFILES
from run_r1_constrained_ppo import anchor_audit,C0_HASH
from run_r1_curriculum_comparison import PAIRS,read_candidate
from summarize_r1_rebuild import check,score,STAGES

ROOT=Path(__file__).resolve().parents[1]
LINEAGE=101
INIT=20101
ARMS=("motion","bev")
SIZE=48
EPOCHS=30


def collection_spec(j):
    if j not in range(len(PROFILES)):
        raise ValueError("invalid profile")
    name,road,density,speed,horizon=PROFILES[j]
    return dict(name=name,metadrive_map=road,traffic_density=density,
        target_speed=speed,max_steps=horizon,seeds=[60000+10*j,60001+10*j])


def visual_observation(obs,arm):
    import numpy as np
    if arm not in ARMS or set(obs)!={"bev","motion"}:
        raise ValueError("expected the declared BEV/motion contract")
    return {"bev":np.zeros_like(obs["bev"]) if arm=="motion" else obs["bev"],
            "motion":obs["motion"]}


def validate_data(data,spec):
    import numpy as np
    s=data["seed"];n=len(s)
    check(n>0 and s.dtype.kind in "iu" and data["step"].dtype.kind in "iu"
          and set(s.tolist())==set(spec["seeds"]),"invalid collection keys")
    check(data["bev"].shape==(n,5,SIZE,SIZE) and data["bev"].dtype==np.uint8
          and np.isin(data["bev"],[0,255]).all() and data["motion"].shape==(n,20)
          and data["target"].shape==(n,2) and data["step"].shape==(n,),"invalid collection arrays")
    check(np.isfinite(data["motion"]).all() and np.isfinite(data["target"]).all()
          and (np.abs(data["target"])<=1.000001).all(),"invalid labels")
    check((data["bev"][:,4]>0).any(axis=(1,2)).all(),"missing ego raster")
    for seed in spec["seeds"]:
        st=data["step"][s==seed]
        check(np.array_equal(st,np.arange(len(st))) and 0<len(st)<=spec["max_steps"],
              "missing or duplicate episode steps")


def env_config(base,spec):
    import _bootstrap
    from src.agents.trainer import load_checkpoint
    _,cfg,_=load_checkpoint(base)
    e=spec.env(cfg.env)
    check(e.state_schema_version==4 and not e.dataset,"unexpected source schema")
    return replace(e,observation="bev_ego",bev_size=SIZE,bev_frames=1,
                   safety_supervisor=False,route_assist=False,observation_noise=0.)


def collect(a):
    import _bootstrap
    import numpy as np
    import torch
    from src.evaluation.safety_suite import SafetySuiteSpec
    from src.navigation.r1_temporal_authority import R1TemporalDrivingAgent
    from src.multi_agent.marl_env import make_parallel_env
    from src.envs.observation import build_state
    check((sha(a.base),sha(a.lateral))==PAIRS[LINEAGE] and sha(a.c0)==C0_HASH[LINEAGE],
          "wrong teacher weights")
    spec=collection_spec(a.profile)
    e=env_config(a.base,SafetySuiteSpec(**{**spec,"seeds":tuple(spec["seeds"])}))
    torch.set_num_threads(1)
    teacher=R1TemporalDrivingAgent(a.base,a.lateral,a.c0)
    env=make_parallel_env(e)
    rows={k:[] for k in ("bev","motion","target","seed","step")}
    episodes=[]
    try:
        for seed in spec["seeds"]:
            obs,_=env.reset(seed=seed);teacher.reset()
            collision=offroad=success=False
            for step in range(spec["max_steps"]):
                visual=obs["agent0"]
                state=build_state(env._last_snapshots["agent0"],e.neighbors,e.state_schema_version)
                action=teacher.predict(state,deterministic=True)
                for k,v in zip(rows,(visual["bev"].copy(),visual["motion"].copy(),action.copy(),seed,step)):
                    rows[k].append(v)
                nxt,_,term,trunc,info=env.step({"agent0":action})
                i=info["agent0"]
                check(i["backend"]=="metadrive" and i["scenario_seed"]==seed
                      and not i["safety_intervention"] and not i["route_assist_intervention"]
                      and np.allclose(i["applied_action"],action,rtol=0,atol=1e-7),"teacher action not raw")
                collision|=bool(i["collision"]);offroad|=bool(i["out_of_road"]);success|=bool(i["success"])
                if term["agent0"] or trunc["agent0"]:break
                obs={n:nxt[n] for n in env.agents}
            else:raise RuntimeError("collection episode did not terminate")
            episodes.append(dict(seed=seed,steps=step+1,success=success and not collision and not offroad,
                collision=collision,out_of_road=offroad,route_completion=float(i["route_completion"])))
        arrays={k:np.asarray(v,dtype=np.uint8 if k=="bev" else np.int64 if k in ("seed","step") else np.float32)
                for k,v in rows.items()}
        validate_data(arrays,spec)
        p=Path(a.output);p.parent.mkdir(parents=True,exist_ok=True)
        np.savez_compressed(p,**arrays)
        write(p.with_suffix(".json"),dict(status="complete",spec=spec,episodes=episodes,
            samples=len(arrays["seed"]),data_sha256=sha(p),teacher_sha256=sha(a.c0),
            actual_metadrive_steps=len(arrays["seed"])))
        sys.stdout.flush();sys.stderr.flush();os._exit(0)
    finally:env.close()


def fit(data,arm,base,c0,digest,output):
    import _bootstrap
    import numpy as np
    import torch
    from src.agents.trainer import load_checkpoint,model_from_config,save_checkpoint
    from src.utils.config import TrainConfig
    from src.perception.encoder import tensor_observation
    from src.agents.distillation import actor_actions
    train=np.flatnonzero(data["seed"]%10==0)
    valid=np.flatnonzero(data["seed"]%10==1)
    check(len(train)>0 and len(valid)>0 and len(train)+len(valid)==len(data["seed"]),"invalid scene split")
    _,source,_=load_checkpoint(base)
    e=replace(source.env,observation="bev_ego",bev_size=SIZE,bev_frames=1,
              route_assist=False,safety_supervisor=False,observation_noise=0.)
    cfg=TrainConfig(algorithm="ppo",env=e,hidden_size=64,seed=INIT,threads=2,device="cpu")
    torch.set_num_threads(2);torch.manual_seed(INIT)
    model=model_from_config(cfg)
    before={k:v.detach().clone() for k,v in model.named_parameters() if k.startswith(("actor.","encoder."))}
    rng=np.random.default_rng(INIT)
    opt=torch.optim.Adam(list(model.encoder.parameters())+list(model.actor.parameters()),lr=3e-4)
    def batch(i):
        return tensor_observation(visual_observation({"bev":data["bev"][i],"motion":data["motion"][i]},arm))
    def metrics(indices):
        errors=[]
        model.eval()
        with torch.no_grad():
            for i in np.array_split(indices,max(1,(len(indices)+127)//128)):
                errors.append(actor_actions(model,batch(i)).numpy()-data["target"][i])
        x=np.concatenate(errors)
        return dict(samples=len(indices),mse=float(np.mean(x*x)),
            steering_mae=float(np.abs(x[:,0]).mean()),longitudinal_mae=float(np.abs(x[:,1]).mean()))
    initial={"train":metrics(train),"diagnostic":metrics(valid)}
    updates=0
    model.train()
    for _ in range(EPOCHS):
        perm=rng.permutation(train)
        for start in range(0,len(perm),128):
            i=perm[start:start+128]
            loss=(actor_actions(model,batch(i))-torch.as_tensor(data["target"][i])).square().mean()
            check(bool(torch.isfinite(loss)),"nonfinite distillation loss")
            opt.zero_grad(set_to_none=True);loss.backward()
            norm=torch.nn.utils.clip_grad_norm_(list(model.encoder.parameters())+list(model.actor.parameters()),5.)
            check(bool(torch.isfinite(norm)),"nonfinite gradient")
            opt.step();updates+=1
    final={"train":metrics(train),"diagnostic":metrics(valid)}
    change=sum(float((v-before[k]).abs().sum()) for k,v in model.named_parameters() if k in before)
    check(change>0 and updates>0,"student did not train")
    path=output/"model.pt"
    # steps=0: no RL world steps for the offline student fit.
    meta=dict(r1_visual_arm=arm,teacher_sha256=sha(c0),dataset_sha256=digest,
        rl_steps=0,fit_samples=len(train),diagnostic_samples=len(valid),critic_trained=False,
        input_mode="semantic_bev+ego_motion" if arm=="bev" else "zeroed_bev+ego_motion")
    save_checkpoint(path,model,cfg,steps=0,extra=meta)
    return dict(**meta,model_sha256=sha(path),initial=initial,final=final,
        actor_encoder_changed_l1=change,optimizer_updates=updates,epochs=EPOCHS)


def eval_worker(a):
    import _bootstrap
    from src.agents.trainer import load_checkpoint
    from src.evaluation.safety_suite import SafetySuiteSpec
    from src.evaluation.capability_suite import standard_capability_suite
    from src.evaluation.interaction_suite import interaction_stress_suite
    from src.evaluation.learned_adapter_evaluator import evaluate
    from src.end_to_end.agent import EndToEndAgent
    payload=json.loads(a.eval_spec)
    allowed=[s.to_dict() for f in (standard_capability_suite,interaction_stress_suite) for s in f("r1_rebuild_dev",3)]
    check(payload in allowed,"only fixed consumed development cases allowed")
    spec=SafetySuiteSpec(**{**payload,"seeds":tuple(payload["seeds"])})
    e=env_config(a.base,spec)
    _,cfg,p=load_checkpoint(a.model)
    check(p["extra"]["r1_visual_arm"]==a.arm and p["extra"]["teacher_sha256"]==C0_HASH[LINEAGE]
          and cfg.env.observation=="bev_ego" and p["steps"]==0,"wrong student artifact")
    class VisualAgent(EndToEndAgent):
        def predict(self,obs,deterministic=True):
            return super().predict(visual_observation(obs,a.arm),deterministic)
    agent=VisualAgent(a.model)
    evaluate(lambda name,seed:agent,e,list(spec.seeds),output=a.output,label="r1_visual:"+a.arm)
    sys.stdout.flush();sys.stderr.flush();os._exit(0)


def eval_arm(root,arm,base,model,hashes,c0_root):
    import _bootstrap
    from src.evaluation.capability_suite import standard_capability_suite
    from src.evaluation.interaction_suite import interaction_stress_suite
    from evaluate_learned_route_suite import _stage_request,_stage_committed,_merge,_terminate
    results={}
    for suite,fn in (("capability",standard_capability_suite),("interaction",interaction_stress_suite)):
        directory=root/suite;directory.mkdir()
        specs=fn("r1_rebuild_dev",3);runtime=[]
        for spec in specs:
            out=directory/spec.name;out.mkdir()
            expected=_stage_request(str(model),spec,False,1.8,.68,False)
            expected["visual_arm"]=arm
            write(out/"stage_request.json",expected)
            cmd=[sys.executable,str(Path(__file__).resolve()),"--eval-spec",json.dumps(spec.to_dict()),
                "--base",str(base),"--model",str(model),"--arm",arm,"--output",str(out)]
            start=time.monotonic()
            with (out/"worker.log").open("w",encoding="utf-8") as log:
                p=subprocess.Popen(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,
                    env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"},start_new_session=True)
                try:
                    while p.poll() is None and time.monotonic()-start<240:
                        if _stage_committed(out,expected):break
                        time.sleep(.2)
                finally:
                    if p.poll() is None:_terminate(p,grace=.5)
            ok=_stage_committed(out,expected)
            check(ok,"incomplete visual evaluation")
            actual=read(out/"evaluation.json")
            check(actual["backend"]=="metadrive" and actual["observation"]=="bev_ego"
                  and actual["env_config"]["safety_supervisor"] is False
                  and actual["env_config"]["route_assist"] is False
                  and read(out/"evaluation.complete.json")["episodes"]==3,"wrong visual runtime")
            runtime.append(dict(stage=spec.name,elapsed_seconds=time.monotonic()-start,
                                return_code=p.poll(),report_complete=ok))
        merged=_merge(directory,specs,"r1_visual",runtime)
        old,bm=read_candidate(c0_root,suite,hashes,C0_HASH[LINEAGE])
        new={(e["suite_stage"],e["seed"]):e for e in merged["episodes"]}
        check(len(new)==len(merged["episodes"]) and set(new)==set(old),"unpaired visual evaluation")
        results[suite]=dict(teacher=bm,student=score(list(new.values())),
            failure_to_success=sum(not old[k]["success"] and new[k]["success"] for k in new),
            success_to_failure=sum(old[k]["success"] and not new[k]["success"] for k in new))
    return results


def run(a):
    import _bootstrap
    import numpy as np
    baseline=Path(a.baseline).resolve();c0_root=Path(a.c0_root).resolve()
    base,lateral,c0,hashes=anchor_audit(baseline,c0_root,LINEAGE)
    root=Path(a.output).resolve()
    if root.exists() and any(root.iterdir()):raise FileExistsError("choose new output")
    root.mkdir(parents=True,exist_ok=True)
    report=dict(schema="r1_visual_transfer_pilot_v1",status="running",lineage=LINEAGE,
        hashes=hashes,teacher_sha256=sha(c0),training_domain=[60000,60099],
        validation_accessed=False,release_accessed=False,collection=[],arms={})
    write(root/"result.json",report)
    try:
        subprocess.run([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],
                       cwd=ROOT,check=True,timeout=180)
        doctor=read(root/"doctor.json")
        check(doctor["smoke_test"]=="passed" and doctor["real_steps_executed"]>0
              and doctor["metadrive"]["source_version"]==doctor["metadrive"]["assets_version"]=="0.4.3","real simulator required")
        parts=[]
        for j in range(len(PROFILES)):
            p=root/"collection"/f"profile_{j}.npz";p.parent.mkdir(exist_ok=True)
            cmd=[sys.executable,str(Path(__file__).resolve()),"--collect","--profile",str(j),
                 "--base",str(base),"--lateral",str(lateral),"--c0",str(c0),"--output",str(p)]
            with p.with_suffix(".log").open("w",encoding="utf-8") as log:
                subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=360)
            meta=read(p.with_suffix(".json"));spec=collection_spec(j)
            check(meta["status"]=="complete" and meta["spec"]==spec and meta["teacher_sha256"]==sha(c0)
                  and meta["data_sha256"]==sha(p),"worker evidence mismatch")
            with np.load(p,allow_pickle=False) as data:
                d={k:data[k] for k in data.files}
            validate_data(d,spec)
            check(meta["actual_metadrive_steps"]==meta["samples"]==len(d["seed"])
                  and sorted(e["seed"] for e in meta["episodes"])==spec["seeds"]
                  and sum(e["steps"] for e in meta["episodes"])==len(d["seed"]),"collection count mismatch")
            parts.append(d);report["collection"].append(meta);write(root/"result.json",report)
        data={k:np.concatenate([d[k] for d in parts]) for k in parts[0]}
        from src.navigation.gated_longitudinal_adapter import _dataset_fingerprint
        digest=_dataset_fingerprint(data)
        report["dataset_sha256"]=digest;report["real_collection_steps"]=len(data["seed"])
        report["collection_episodes"]=len(set(data["seed"].tolist()))
        check(report["collection_episodes"]==20,"missing collection episodes")
        report["bev_neighbor_nonempty_frames"]=int((data["bev"][:,3]>0).any(axis=(1,2)).sum())
        for arm in ARMS:
            out=root/arm;out.mkdir()
            fitted=fit(data,arm,base,c0,digest,out)
            report["arms"][arm]={"fit":fitted,"suites":{}}
            write(root/"result.json",report)
            report["arms"][arm]["suites"]=eval_arm(out,arm,base,out/"model.pt",hashes,c0_root)
            write(root/"result.json",report)
        check(len({v["fit"]["dataset_sha256"] for v in report["arms"].values()})==1,"unmatched data")
        report["status"]="development_evaluated_not_promoted"
        report["claim_boundary"]="one predeclared lineage; privileged semantic raster; not camera or formal holdout"
        write(root/"result.json",report)
        print(json.dumps({k:v for k,v in report.items() if k!="collection"},indent=2))
    except Exception as exc:
        report.update(status="blocked_or_failed",error=str(exc));write(root/"result.json",report);raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline");p.add_argument("--c0-root");p.add_argument("--output",required=True)
    p.add_argument("--collect",action="store_true");p.add_argument("--profile",type=int)
    p.add_argument("--eval-spec");p.add_argument("--arm",choices=ARMS)
    p.add_argument("--base");p.add_argument("--lateral");p.add_argument("--c0");p.add_argument("--model")
    a=p.parse_args()
    if a.collect:collect(a)
    elif a.eval_spec:eval_worker(a)
    else:run(a)


if __name__=="__main__":
    main()
