"""Rebuild a new R1 baseline from source; never substitute historical model hashes."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from r1_authority_audit import BASE, LATERAL, sha

ROOT = Path(__file__).resolve().parents[1]
SEEDS = (101, 202, 303)
PILOT = dict(ppo_steps=2048, segment_steps=2048, bc_seeds=1, bc_steps=100,
             bc_epochs=2, curve_rounds=1, curve_seeds=1, curve_epochs=3,
             curve_steps=120, eval_seeds=1)
RESEARCH = dict(ppo_steps=32768, segment_steps=4096, bc_seeds=6, bc_steps=300,
                bc_epochs=20, curve_rounds=3, curve_seeds=2, curve_epochs=30,
                curve_steps=420, eval_seeds=3)


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    temp.replace(path)


def plan(seed, mode, output):
    if seed not in SEEDS or mode not in ("pilot", "research"):
        raise ValueError("invalid lineage/mode")
    settings = dict(PILOT if mode == "pilot" else RESEARCH)
    # PPO wrapper resets in original train domain 0..999. All subsequent
    # collection/diagnostic scenarios have newly reserved nonoverlapping IDs.
    return {"schema":"r1_rebuilt_baseline_v1", "status":"planned", "mode":mode,
            "seed":seed, "output":str(output), "settings":settings,
            "ppo_seed_domain":[0,999], "bc_split":"r1_rebuild_bc",
            "curve_split":"r1_rebuild_curve", "development_split":"r1_rebuild_dev",
            "historical_baseline_recovered":False, "historical_validation16_accessed":False,
            "historical_release19_accessed":False, "r1_validation_accessed":False,
            "r1_release_accessed":False, "runtime_rule_assist":False,
            "claim_boundary":"new lineage; development evaluation only; not a reproduction of v3.2"}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def run(args):
    root = Path(args.output).resolve()
    report = plan(args.seed, args.mode, root)
    if not args.execute:
        return report
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("use a new run directory")
    root.mkdir(parents=True, exist_ok=True)
    report.update(status="running", steps=[])
    write(root/"rebuild.json", report)

    def stage(name, command, timeout):
        row = {"stage":name, "command":command, "status":"started"}
        report["steps"].append(row)
        write(root/"rebuild.json", report)
        with (root/f"{name}.log").open("w", encoding="utf-8") as log:
            p = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                timeout=timeout, env={**os.environ, "OMP_NUM_THREADS":"1", "MKL_NUM_THREADS":"1"})
        row["return_code"] = p.returncode
        if p.returncode:
            raise RuntimeError(f"{name} failed; see {name}.log")
        row["status"] = "completed"
        write(root/"rebuild.json", report)

    def script(name, *args):
        return [sys.executable, str(ROOT/"scripts"/name), *map(str,args)]

    s = report["settings"]
    try:
        stage("doctor", script("doctor.py", "--smoke", "--output",root/"doctor.json"), 180)
        doctor = read(root/"doctor.json")
        if (doctor.get("smoke_test") != "passed" or doctor.get("real_steps_executed",0) <= 0
                or doctor.get("metadrive",{}).get("source_version") != "0.4.3"
                or doctor.get("metadrive",{}).get("assets_version") != "0.4.3"):
            raise RuntimeError("real version-matched MetaDrive smoke required")
        config = root/"ppo_config.json"
        write(config, dict(algorithm="ppo", total_steps=s["ppo_steps"], rollout_steps=512,
            epochs=5, batch_size=128, seed=args.seed, threads=1, device="cpu",
            env=dict(backend="metadrive", observation="state", num_agents=1,
                max_steps=500, dt=.1, substeps=5, metadrive_map="S",
                metadrive_traffic_density=.1, seed=args.seed, state_schema_version=4,
                route_assist=False, safety_supervisor=False)))
        stage("ppo", script("train_metadrive_segmented.py","--config",config,
            "--output",root/"ppo","--total-steps",s["ppo_steps"],
            "--segment-steps",s["segment_steps"],"--timeout",240,
            "--max-retries",1), 5000 if args.mode=="research" else 540)
        ppo = root/"ppo/model.pt"
        ppo_report = read(root/"ppo/result.json")
        if (ppo_report.get("final_world_steps") != s["ppo_steps"] or
                ppo_report.get("backend") != "metadrive" or
                ppo_report.get("final_model_sha256") != sha(ppo) or
                ppo_report.get("final_segment_result",{}).get("parameters_changed_l1",0) <= 0):
            raise RuntimeError("PPO training evidence mismatch")
        stage("capability_bc", script("distill_metadrive_capability.py","--source",ppo,
            "--output",root/"capability","--training-split","r1_rebuild_bc",
            "--seeds-per-stage",s["bc_seeds"],"--max-steps-per-seed",s["bc_steps"],
            "--epochs-per-stage",s["bc_epochs"],"--state-schema-version",4,
            "--steering-blend",1.0,"--longitudinal-blend",1.0,"--mode","balanced"),1800)
        base = root/"capability/model.pt"
        bc = read(root/"capability/result.json")
        if (bc.get("source_sha256") != sha(ppo) or bc.get("model_sha256") != sha(base)
                or bc.get("training_split") != "r1_rebuild_bc"
                or bc.get("aggregate_collection",{}).get("samples",0) <= 0):
            raise RuntimeError("capability evidence mismatch")
        betas = "1.0" if args.mode=="pilot" else "1.0,0.5,0.2"
        stage("curve", script("train_curve_route_adapter.py","--base-model",base,
            "--output",root/"curve","--split","r1_rebuild_curve",
            "--iterations",s["curve_rounds"],"--seeds-per-stage",s["curve_seeds"],
            "--mix-betas",betas,"--epochs",s["curve_epochs"],
            "--max-stage-steps",s["curve_steps"],"--stage-timeout",180,
            "--initialization-seed",args.seed),1800)
        lateral = root/"curve/curve_route_adapter.pt"
        curve = read(root/"curve/result.json")
        if (curve.get("base_model_sha256") != sha(base) or
                curve.get("artifact",{}).get("sha256") != sha(lateral)
                or curve.get("split") != "r1_rebuild_curve" or curve.get("samples_total",0) <= 0):
            raise RuntimeError("curve adapter evidence mismatch")
        if sha(base)==BASE or sha(lateral)==LATERAL:
            raise RuntimeError("rebuild must not be labelled as recovered historical weights")
        report["artifacts"] = {key:{"path":str(p.relative_to(root)),"sha256":sha(p)}
                               for key,p in (("ppo",ppo),("base",base),("lateral",lateral))}
        # Freeze the new pair before any development rollout. Neither old nor
        # R1 selection/release domains are exposed by this entrypoint.
        write(root/"baseline_pair.json", {"schema":"r1_rebuilt_baseline_pair_v1",
            "mode":args.mode,"seed":args.seed,"artifacts":report["artifacts"],
            "historical_baseline_recovered":False,"source_commit":os.environ.get("GITHUB_SHA")})
        for label, extra in (("raw_base",[]),("raw_curve",["--steering-adapter",str(lateral)])):
            for suite in ("capability","interaction"):
                name=f"{label}_{suite}"
                stage(name, script("evaluate_learned_route_suite.py","--model",base,
                    "--split","r1_rebuild_dev","--suite",suite,
                    "--seeds-per-stage",s["eval_seeds"],"--stage-timeout",180,
                    "--output",root/name,*extra),1200)
        report["status"]="development_evaluated_not_promoted"
        write(root/"rebuild.json",report)
        return report
    except Exception as exc:
        report.update(status="blocked_or_failed",exception=type(exc).__name__,message=str(exc))
        write(root/"rebuild.json",report)
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed",type=int,choices=SEEDS,default=101)
    p.add_argument("--mode",choices=["pilot","research"],default="pilot")
    p.add_argument("--output",required=True)
    p.add_argument("--execute",action="store_true")
    print(json.dumps(run(p.parse_args()),indent=2))


if __name__=="__main__":
    main()
