"""R1-01R development ablation: isolate horizon and lateral teacher authority.

Uses the archived, weak pilot baseline only for a paired diagnostic. Training
labels may use privileged IDM longitudinal control. Evaluation never does.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import numpy as np

from r1_authority_audit import sha
from run_r1_rebuild import read, write

ROOT = Path(__file__).resolve().parents[1]
BASE = "4b1ca4b75fa193eed20d955dfc077f6bd49ea87709d3f3dc9862dddcc5a61afe"
BLENDS = (.5, 1.)
CAPS = (120, 750)
INIT = 16400
# Reserved locally for this development experiment, distinct from all existing
# domains through r1_rebuild_dev. Same map/seed identities for both teachers.
SPECS = (
    dict(name="curve_tracking", metadrive_map="SCS", traffic_density=.10,
         target_speed=10., max_steps=650, seeds=[58000,58001,58002]),
    dict(name="ramp_merge", metadrive_map="SrS", traffic_density=.08,
         target_speed=9., max_steps=750, seeds=[58010,58011,58012]),
)
STEER_THRESHOLD = .05
ANGLE_THRESHOLD = .05


def validate_rows(data):
    state = np.asarray(data["state"])
    n = len(state)
    if not n or state.ndim != 2 or state.shape[1] < 27 or (state.shape[1]-20)%7:
        raise ValueError("invalid policy-visible states")
    for key, shape in (("state",state.shape),("base_action",(n,2)),("teacher_steering",(n,)),
                       ("teacher_correction",(n,)),("executed_steering",(n,)),
                       ("seed",(n,)),("step",(n,))):
        a=np.asarray(data[key])
        if a.shape != shape or not np.isfinite(a).all():
            raise ValueError(f"invalid {key}")
    if any(data[k].dtype.kind not in "iu" for k in ("seed","step")):
        raise ValueError("integer seed and step required")
    if not set(data["seed"].tolist()) <= {s for spec in SPECS for s in spec["seeds"]}:
        raise ValueError("curve support training domain only")
    if not np.allclose(data["teacher_steering"]-data["base_action"][:,0],
                       data["teacher_correction"],rtol=0,atol=1e-6):
        raise ValueError("teacher correction mismatch")
    for seed in np.unique(data["seed"]):
        steps=data["step"][data["seed"]==seed]
        if not np.array_equal(steps,np.arange(len(steps))):
            raise ValueError("noncontiguous or duplicated episode steps")


def coverage(data):
    validate_rows(data)
    state=data["state"]
    angles=np.arctan2(state[:,13:20:2]*20.,state[:,12:20:2]*60.)
    differences=np.diff(angles,axis=1)
    change=np.abs(np.arctan2(np.sin(differences),np.cos(differences))).max(axis=1)
    turns=np.abs(data["teacher_steering"])
    rows=[]
    for seed in sorted(np.unique(data["seed"]).tolist()):
        mask=data["seed"]==seed
        rows.append(dict(seed=seed,samples=int(mask.sum()),
            abs_steer_p95=float(np.quantile(turns[mask],.95)),
            abs_steer_max=float(turns[mask].max()),
            high_turn_samples=int((turns[mask]>STEER_THRESHOLD).sum()),
            preview_bend_samples=int((change[mask]>ANGLE_THRESHOLD).sum()),
            final_observed_completion=float(1-state[mask][-1,9])))
    return dict(samples=len(state),episodes=rows,
        high_turn_samples=sum(x["high_turn_samples"] for x in rows),
        preview_bend_samples=sum(x["preview_bend_samples"] for x in rows),
        thresholds=dict(normalized_steering=STEER_THRESHOLD,preview_angle_change_rad=ANGLE_THRESHOLD))


def prefix(data, cap):
    validate_rows(data)
    if cap not in CAPS:
        raise ValueError("invalid fixed cap")
    keep=data["step"]<cap
    return {k:v[keep] for k,v in data.items()}


def worker(args):
    import _bootstrap
    from src.agents.trainer import load_checkpoint
    from src.end_to_end.agent import EndToEndAgent
    from src.evaluation.safety_suite import SafetySuiteSpec
    from src.experts.metadrive_idm import MetaDriveIDMTeacher
    from src.multi_agent.marl_env import make_parallel_env
    from src.navigation.route_assist import RouteAssist
    spec = next((s for s in SPECS if s["name"]==args.stage),None)
    if spec is None or args.blend not in BLENDS or sha(args.base_model)!=BASE:
        raise ValueError("invalid fixed pilot experiment")
    spec=SafetySuiteSpec(**{**spec,"seeds":tuple(spec["seeds"])})
    _,cfg,_=load_checkpoint(args.base_model)
    envcfg=spec.env(cfg.env)
    if envcfg.dataset:
        raise ValueError("procedural environment required")
    envcfg.route_assist=False
    envcfg.safety_supervisor=False
    env=make_parallel_env(envcfg)
    base=EndToEndAgent(args.base_model)
    teacher=RouteAssist(args.blend,mode="fixed")
    keys=("state","base_action","teacher_steering","teacher_correction",
          "executed_steering","seed","step")
    rows={k:[] for k in keys}
    episodes=[]
    try:
        for seed in spec.seeds:
            obs,_=env.reset(seed=seed)
            idm=MetaDriveIDMTeacher(env,"agent0",seed=seed,target_speed_mps=envcfg.target_speed)
            step=0
            success=collision=offroad=False
            last_completion=0.
            while env.agents:
                state=np.asarray(obs["agent0"],np.float32)
                ba=np.asarray(base.predict(state),np.float32)
                label=teacher.decide(ba,state)
                executed=np.array([label.applied[0],idm.decide().longitudinal],np.float32)
                for k,v in zip(keys,(state.copy(),ba.copy(),float(label.applied[0]),
                        float(label.applied[0]-ba[0]),float(executed[0]),int(seed),step)):
                    rows[k].append(v)
                nxt,_,term,trunc,infos=env.step({"agent0":executed})
                info=infos["agent0"]
                step+=1
                collision|=bool(info["collision"])
                offroad|=bool(info["out_of_road"])
                success|=bool(info["success"]) and bool(term["agent0"])
                last_completion=float(info["route_completion"])
                obs={n:nxt[n] for n in env.agents}
                if term["agent0"] or trunc["agent0"] or step>=spec.max_steps:
                    break
            episodes.append(dict(seed=seed,steps=step,success=success and not collision and not offroad,
                collision=collision,out_of_road=offroad,route_completion=last_completion))
        arrays={k:np.asarray(v,dtype=np.int64 if k in ("seed","step") else np.float32) for k,v in rows.items()}
        validate_rows(arrays)
        out=Path(args.worker_output)
        out.parent.mkdir(parents=True,exist_ok=True)
        np.savez_compressed(out,**arrays)
        write(out.with_suffix(".json"),dict(status="complete",stage=spec.name,
            blend=args.blend,episodes=episodes,coverage=coverage(arrays),
            base_sha256=BASE,data_sha256=sha(out),longitudinal_teacher="privileged_idm",
            claim_boundary="teacher collection only; not raw driving metrics"))
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)
    finally:
        env.close()


def run(args):
    import _bootstrap
    import torch
    from train_curve_route_adapter import _fit, CurveRouteAdapter, CurveRouteAdapterConfig, save_curve_route_adapter
    from src.utils.metadrive_assets import asset_inventory  # actual runtime checked by worker
    base=Path(args.base_model).resolve()
    if sha(base)!=BASE:
        raise ValueError("fixed pilot checkpoint hash mismatch")
    root=Path(args.output).resolve()
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("choose an empty output directory")
    root.mkdir(parents=True,exist_ok=True)
    report=dict(schema="r1_curve_support_v1",status="running",base_sha256=BASE,
        train_specs=SPECS,blend_values=BLENDS,caps=CAPS,initialization_seed=INIT,
        validation_accessed=False,release_accessed=False,arms=[])
    write(root/"result.json",report)
    def call(cmd,log,timeout):
        with log.open("w",encoding="utf-8") as f:
            subprocess.run(cmd,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,check=True,
                           timeout=timeout,env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
    try:
        call([sys.executable,str(ROOT/"scripts/doctor.py"),"--smoke","--output",str(root/"doctor.json")],
             root/"doctor.log",180)
        d=read(root/"doctor.json")
        if d["smoke_test"]!="passed" or d["real_steps_executed"]<=0 or d["metadrive"]["source_version"]!="0.4.3" or d["metadrive"]["assets_version"]!="0.4.3":
            raise ValueError("real version-matched MetaDrive smoke required")
        torch.set_num_threads(1)
        for blend in BLENDS:
            directory=root/f"teacher_{int(blend*100)}"
            directory.mkdir()
            data_parts=[]
            for spec in SPECS:
                out=directory/f'{spec["name"]}.npz'
                call([sys.executable,str(Path(__file__).resolve()),"--base-model",str(base),
                      "--stage",spec["name"],"--blend",str(blend),"--worker-output",str(out)],
                     out.with_suffix(".log"),900)
                meta=read(out.with_suffix(".json"))
                if meta["status"]!="complete" or meta["stage"]!=spec["name"] or meta["blend"]!=blend or meta["base_sha256"]!=BASE or meta["data_sha256"]!=sha(out):
                    raise ValueError("worker evidence mismatch")
                with np.load(out,allow_pickle=False) as data:
                    part={k:data[k] for k in data.files}
                if set(part["seed"].tolist())!=set(spec["seeds"]):
                    raise ValueError("wrong stage scenario set")
                data_parts.append(part)
            data={k:np.concatenate([p[k] for p in data_parts]) for k in data_parts[0]}
            validate_rows(data)
            for cap in CAPS:
                subset=prefix(data,cap)
                name=f"b{int(blend*100)}_cap{cap}"
                arm=root/name
                arm.mkdir()
                torch.manual_seed(INIT)
                model=CurveRouteAdapter(CurveRouteAdapterConfig(subset["state"].shape[1],128,.18))
                fit=_fit(model,subset,30,6e-4,256,INIT)
                artifact=save_curve_route_adapter(arm/"adapter.pt",model,base_model=base,
                    training=dict(algorithm="r1_curve_support",blend=blend,cap=cap,
                                  initialization_seed=INIT),dataset=subset)
                row=dict(name=name,blend=blend,cap=cap,coverage=coverage(subset),fit=fit,artifact=artifact,
                         evaluations={})
                report["arms"].append(row)
                write(root/"result.json",report)
                # Same previously consumed development scenario set for every arm.
                for suite in ("capability","interaction"):
                    call([sys.executable,str(ROOT/"scripts/evaluate_learned_route_suite.py"),
                          "--model",str(base),"--steering-adapter",str(arm/"adapter.pt"),
                          "--split","r1_rebuild_dev","--suite",suite,"--seeds-per-stage","1",
                          "--stage-timeout","180","--output",str(arm/suite)],
                         arm/f"{suite}.log",1200)
                    result=read(arm/suite/"suite_report.json")
                    if any(r["safety_interventions"] or r["route_assist_interventions"] for r in result["episodes"]):
                        raise RuntimeError("unexpected runtime intervention")
                    metrics=result["metrics"]
                    row["evaluations"][suite]={k:metrics[k] for k in ("agent_episodes","success_rate",
                        "collision_rate","out_of_road_rate","mean_route_completion","lane_abs_error_m","avg_speed_mps")}
                    write(root/"result.json",report)
        report["status"]="development_evaluated_not_promoted"
        write(root/"result.json",report)
        print(json.dumps(report,indent=2))
    except Exception as exc:
        report.update(status="blocked_or_failed",error=str(exc))
        write(root/"result.json",report)
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base-model",required=True)
    p.add_argument("--output")
    p.add_argument("--stage",choices=[s["name"] for s in SPECS])
    p.add_argument("--blend",type=float,choices=BLENDS)
    p.add_argument("--worker-output")
    args=p.parse_args()
    if args.worker_output:
        worker(args)
    else:
        if not args.output:
            p.error("--output required")
        run(args)


if __name__=="__main__":
    main()
