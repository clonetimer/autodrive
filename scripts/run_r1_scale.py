"""R1-03B: complete the prespecified episode-budget ladder.

Replay no completed 60-episode arms. New arms use the exact existing GPL
curriculum trainer, original initializers and frozen source checkpoints.
Only the already consumed development suite is evaluated.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

from r1_authority_audit import sha
from run_r1_rebuild import read, write
import run_r1_curriculum as curriculum
from run_r1_curriculum_comparison import PAIRS, INIT, verify_pair, read_candidate
from summarize_r1_rebuild import STAGES, check

ROOT=Path(__file__).resolve().parents[1]
# Audited original run 46131274369, matrix 15258612572.
CONTROL60={
    (101,"standard"):"88b0e2c90f5138432520bd86318cf3ed54168687cba9647a1bb123443574bd41",
    (202,"standard"):"7f6bdf3fcf45fffeba4813d72623d4f8fad9a93312838df14c657437ecb027c9",
    (303,"standard"):"d2af12cd5b13918b72ee9152b6f0545f8ac257226e93a1ec47a78e9b9810f868",
    (101,"mixed"):"1ab4fa7c83a6070d66bc2bac98a734183060e62d509771116aacfa0ce08ee8dd",
    (202,"mixed"):"7798c53ba6dbd4b3f3be7289c3507fdc9f11441534a92664d0dc8ae59262c631",
    (303,"mixed"):"6449e6e7f83636c3a9c6bbc2db3516ae699ec972d0d1d2c522cf107b2c59629c",
}
NEW_ARMS=tuple((s,m,b) for s in PAIRS for m,b in
    (("standard",15),("standard",150),("standard",300),("mixed",150),("mixed",300)))
LADDER=tuple((s,m,b) for s in PAIRS for m,b in
    (("standard",15),("standard",60),("standard",150),("standard",300),
     ("mixed",60),("mixed",150),("mixed",300)))


def audit_collection(root, result, seed, mode, budget, hashes):
    """Independently verify each completed round and the exact data identity."""
    import _bootstrap
    import numpy as np
    from train_gated_longitudinal_adapter import _concat
    from src.navigation.gated_longitudinal_adapter import _dataset_fingerprint
    root=Path(root)
    check(result["status"]=="training_complete_not_evaluated"
          and result["mode"]==mode and result["budget"]==budget
          and result["training_seed"]==INIT[seed] and result["variant"]=="GPL"
          and result["split"]=="r1_train" and result["collected_episodes"]==budget
          and result["validation_accessed"] is False and result["release_accessed"] is False,
          "wrong training plan")
    check(result["mix_betas"]==list(curriculum.BETAS)
          and result["epochs_per_round"]==40 and result["batch_size"]==512
          and result["max_stage_steps"]==800,"training hyperparameter mismatch")
    check(len(result["rounds"])==3,"all three rounds required")
    paths=[];seen=set();records=[]
    for i,rd in enumerate(result["rounds"]):
        specs=curriculum.round_specs(budget,mode,i)
        check(rd["iteration"]==i and rd["allocation"]==specs,"unexpected allocation")
        batches=list(curriculum.batches(specs))
        check(len(rd["collection"])==len(batches),"missing or repeated collection worker")
        samples=0
        for (name,spec),row in zip(batches,rd["collection"]):
            p=root/f"iteration_{i}"/f"{name}.npz"
            meta=p.with_suffix(".json")
            check(row["spec"]==spec and sha(p)==row["data_sha256"]
                  and sha(meta)==row["metadata_sha256"],"collection hash/spec mismatch")
            summary=read(meta)
            check(summary==row["summary"],"metadata mismatch")
            curriculum.verify_summary(summary,spec,curriculum.BETAS[i],i==0)
            with np.load(p,allow_pickle=False) as data:
                ids=data["seed"];step=data["step"]
                n=summary["samples"]
                check(len(ids)==len(step)==len(data["state"])==n
                      and set(ids.tolist())==set(spec["seeds"])
                      and not seen.intersection(spec["seeds"]),"invalid seed/sample identity")
                check(ids.dtype.kind in "iu" and step.dtype.kind in "iu","invalid seed/step type")
                for s in spec["seeds"]:
                    st=step[ids==s]
                    check(np.array_equal(st,np.arange(len(st))),"duplicate/missing episode steps")
                check(np.isfinite(data["state"]).all() and np.isfinite(data["teacher_longitudinal"]).all()
                      and np.isfinite(data["lateral_action"]).all()
                      and np.isfinite(data["learner_action"]).all(),"nonfinite collection")
            samples+=summary["samples"]
            seen.update(spec["seeds"])
            paths.append(p)
        arrays=_concat(paths)
        artifact=rd["artifact"]
        check(artifact["base_model_sha256"]==hashes["base"] and
              artifact["lateral_adapter_sha256"]==hashes["lateral"] and
              artifact["sha256"]==sha(root/f"iteration_{i}"/"adapter.pt")
              and artifact["dataset_sha256"]==_dataset_fingerprint(arrays)
              and len(arrays["state"])==rd["cumulative_transitions"],"round artifact/data mismatch")
        check(rd["fit"]["diagnostic_holdout"]["steering_passthrough_max_abs_error"]==0,
              "frozen steering was changed")
        records.append(dict(round=i,episodes=sum(len(s["seeds"]) for s in specs),
            new_transitions=samples,cumulative_transitions=len(arrays["state"]),
            dataset_sha256=artifact["dataset_sha256"],adapter_sha256=artifact["sha256"],
            allocation=specs))
        del arrays
    check(len(seen)==budget and records[-1]["adapter_sha256"]==result["final_artifact"]["sha256"],
          "final training budget/hash mismatch")
    return records


def control60(root,seed,mode,hashes):
    root=Path(root)
    record=read(root/"comparison.json")
    h=CONTROL60[seed,mode]
    check(record["status"]=="development_evaluated_not_promoted" and record["lineage"]==seed
          and record["mode"]==mode and record["budget"]==60 and record["initialization_seed"]==INIT[seed]
          and record["validation_accessed"] is False and record["release_accessed"] is False
          and record["hashes"]==hashes and record["longitudinal_sha256"]==h
          and sha(root/"train/iteration_2/adapter.pt")==h,"wrong archived 60-episode control")
    training=read(root/"train/result.json")
    audited=audit_collection(root/"train",training,seed,mode,60,hashes)
    check(audited[-1]["adapter_sha256"]==h
          and audited[-1]["cumulative_transitions"]==record["training_transitions"],"control training mismatch")
    report={};rows={}
    for suite in STAGES:
        rows[suite],report[suite]=read_candidate(root,suite,hashes,h)
        check(report[suite]==record["suites"][suite]["candidate"],"control evaluation mismatch")
    return dict(lineage=seed,mode=mode,budget=60,adapter_sha256=h,
        training_transitions=record["training_transitions"],rounds=audited,
        suites=report,archive_run=46131274369,training_wall_seconds=None),rows


def paired(old,new):
    check(set(old)==set(new),"unpaired development episodes")
    def bad(r):return r["collision"] or r["out_of_road"]
    return {"failure_to_success":sum(not old[k]["success"] and new[k]["success"] for k in new),
            "success_to_failure":sum(old[k]["success"] and not new[k]["success"] for k in new),
            "catastrophic_resolved":sum(bad(old[k]) and not bad(new[k]) for k in new),
            "catastrophic_introduced":sum(not bad(old[k]) and bad(new[k]) for k in new)}


def run(a):
    key=(a.seed,a.mode,a.budget)
    check(key in NEW_ARMS,"only prespecified new scale arms allowed")
    baseline=Path(a.baseline).resolve();root=Path(a.output).resolve()
    base=baseline/"capability/model.pt";lateral=baseline/"curve/curve_route_adapter.pt"
    verified=verify_pair(baseline,base,lateral)
    check(verified["seed"]==a.seed,"wrong lineage")
    hashes=verified["hashes"]
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("choose empty output directory")
    root.mkdir(parents=True,exist_ok=True)
    report=dict(schema="r1_episode_scale_v1",status="running",lineage=a.seed,
        mode=a.mode,budget=a.budget,hashes=hashes,initialization_seed=INIT[a.seed],
        validation_accessed=False,release_accessed=False,suites={},paired_to_60={})
    write(root/"comparison.json",report)
    try:
        ctrl,old=control60(a.control,a.seed,a.mode,hashes)
        report["control60"]=ctrl
        write(root/"comparison.json",report)
        train=root/"train"
        args=SimpleNamespace(base_model=str(base),lateral_adapter=str(lateral),rebuilt_baseline=str(baseline),
            mode=a.mode,budget=a.budget,training_seed=INIT[a.seed],output=str(train))
        start=time.monotonic()
        result=curriculum.execute(args,curriculum.make_plan(args))
        report["training_wall_seconds"]=time.monotonic()-start
        report["rounds"]=audit_collection(train,result,a.seed,a.mode,a.budget,hashes)
        report["training_transitions"]=report["rounds"][-1]["cumulative_transitions"]
        adapter=train/"iteration_2/adapter.pt"
        h=sha(adapter)
        check(h==report["rounds"][-1]["adapter_sha256"],"final artifact mismatch")
        report["adapter_sha256"]=h
        write(root/"comparison.json",report)
        for suite in STAGES:
            command=[sys.executable,str(ROOT/"scripts/evaluate_learned_route_suite.py"),
                "--model",str(base),"--lateral-adapter",str(lateral),"--longitudinal-adapter",str(adapter),
                "--split","r1_rebuild_dev","--suite",suite,"--seeds-per-stage","3",
                "--stage-timeout","240","--output",str(root/suite)]
            with (root/f"{suite}.log").open("w",encoding="utf-8") as log:
                subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
            new,metrics=read_candidate(root,suite,hashes,h)
            report["suites"][suite]=metrics
            report["paired_to_60"][suite]=paired(old[suite],new)
            write(root/"comparison.json",report)
        report["status"]="development_evaluated_not_promoted"
        write(root/"comparison.json",report)
        print(json.dumps({k:v for k,v in report.items() if k not in ("rounds","control60")},indent=2))
    except Exception as exc:
        report.update(status="blocked_or_failed",error=str(exc))
        write(root/"comparison.json",report)
        raise


def summarize(paths):
    rows=[read(p) for p in paths]
    found={(r["lineage"],r["mode"],r["budget"]) for r in rows}
    check(len(rows)==len(NEW_ARMS) and found==set(NEW_ARMS),"all fifteen new arms required")
    controls={}
    for r in rows:
        s,m,b=r["lineage"],r["mode"],r["budget"]
        check(r["status"]=="development_evaluated_not_promoted" and
              r["validation_accessed"] is False and r["release_accessed"] is False
              and r["initialization_seed"]==INIT[s] and
              (r["hashes"]["base"],r["hashes"]["lateral"])==PAIRS[s]
              and len(r["rounds"])==3 and sum(rd["episodes"] for rd in r["rounds"])==b
              and r["training_transitions"]>0,"incomplete or contaminated scale arm")
        c=r["control60"]
        check((c["lineage"],c["mode"],c["budget"])==(s,m,60)
              and c["adapter_sha256"]==CONTROL60[s,m] and c["archive_run"]==46131274369,
              "wrong archived control")
        if (s,m) in controls:
            check(c==controls[s,m],"inconsistent repeated 60-episode control")
        controls[s,m]=c
    all_rows=rows+list(controls.values())
    check(len(all_rows)==len(LADDER) and
          {(r["lineage"],r["mode"],r["budget"]) for r in all_rows}==set(LADDER),"incomplete ladder")
    aggregate={}
    for m in ("standard","mixed"):
        for b in ((15,60,150,300) if m=="standard" else (60,150,300)):
            subset=[r for r in all_rows if r["mode"]==m and r["budget"]==b]
            check({r["lineage"] for r in subset}==set(PAIRS),"missing lineage")
            metrics={}
            for suite in STAGES:
                a=[r["suites"][suite] for r in subset]
                for q in a:
                    check(q["episodes"]==(15 if suite=="capability" else 12),"wrong episode count")
                metrics[suite]={k:sum(q[k] for q in a) for k in
                                ("episodes","success","collision","offroad","catastrophic","world_steps")}
                for k in ("mean_route_completion","mean_lane_abs_error_m","mean_avg_speed_mps"):
                    metrics[suite][k]=sum(q[k] for q in a)/len(a)
            aggregate[f"{m}_{b}"]={"training_transitions":sum(r["training_transitions"] for r in subset),
                "training_episodes":3*b,"suites":metrics}
    return dict(status="development_scale_comparison_complete",aggregate=aggregate,
        arms=sorted(all_rows,key=lambda r:(r["mode"],r["budget"],r["lineage"])),
        new_training_episodes=sum(r["budget"] for r in rows),archived_training_episodes=360,
        holdout_accessed=False,
        claim_boundary="episode-budget and compute scaling; 27 shared consumed development scenarios, no promotion")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline");p.add_argument("--control")
    p.add_argument("--seed",type=int,choices=PAIRS)
    p.add_argument("--mode",choices=["standard","mixed"])
    p.add_argument("--budget",type=int,choices=[15,150,300])
    p.add_argument("--output",required=True);p.add_argument("--summarize",nargs="+")
    a=p.parse_args()
    if a.summarize:
        r=summarize(a.summarize);write(a.output,r);print(json.dumps(r["aggregate"],indent=2))
    else:
        run(a)


if __name__=="__main__":
    main()
