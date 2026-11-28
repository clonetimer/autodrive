"""Audit raw development evaluations of rebuilt R1 models; no holdout access."""
from __future__ import annotations

import argparse
import math
from pathlib import Path
import statistics

from r1_authority_audit import sha
from run_r1_rebuild import SEEDS, PILOT, RESEARCH, read, write

STAGES = {
    "capability": ("curve_tracking", "ramp_merge", "bottleneck_yield", "intersection_yield", "dense_progress"),
    "interaction": ("ramp_merge_stress", "bottleneck_stress", "intersection_stress", "dense_progress_stress"),
}
OFFSETS = {"capability": 57000, "interaction": 57050}
FILES = {"ppo": "ppo/model.pt", "base": "capability/model.pt", "lateral": "curve/curve_route_adapter.pt"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def audit_episode(row):
    check(all(type(row.get(k)) is bool for k in ("success","collision","out_of_road")),
          "invalid episode outcome flags")
    check(not (row["success"] and (row["collision"] or row["out_of_road"])),
          "inconsistent episode outcome")
    check(row.get("safety_interventions") == row.get("route_assist_interventions") == 0,
          "runtime intervention or missing audit field")
    check(type(row.get("steps")) is int and row["steps"] > 0, "invalid episode steps")
    for k in ("route_completion", "lane_abs_error_m", "avg_speed_mps"):
        check(isinstance(row.get(k),(int,float)) and math.isfinite(row[k]), f"invalid {k}")
    check(0 <= row["route_completion"] <= 1.000001, "invalid route completion")
    return row


def score(rows):
    rows = [audit_episode(r) for r in rows]
    n = len(rows)
    check(n > 0, "empty suite")
    out = {"episodes":n, "success":sum(r["success"] for r in rows),
           "collision":sum(r["collision"] for r in rows),
           "offroad":sum(r["out_of_road"] for r in rows),
           "catastrophic":sum(r["collision"] or r["out_of_road"] for r in rows),
           "world_steps":sum(r["steps"] for r in rows)}
    for k in ("route_completion","lane_abs_error_m","avg_speed_mps"):
        out["mean_"+k] = statistics.fmean(r[k] for r in rows)
    return out


def read_suite(root, label, suite, n, hashes):
    directory = root/f"{label}_{suite}"
    report = read(directory/"suite_report.json")
    stages = STAGES[suite]
    spec_by_stage = {s["name"]:s for s in report["suite"]}
    check(len(report["suite"]) == len(stages) and set(spec_by_stage)==set(stages),
          "wrong stage set")
    expected = set()
    for j, stage in enumerate(stages):
        spec = spec_by_stage[stage]
        seeds = list(range(OFFSETS[suite]+j*n, OFFSETS[suite]+(j+1)*n))
        check(spec["seeds"]==seeds, "unexpected development seed set")
        expected.update((stage,s) for s in seeds)
        request = read(directory/stage/"stage_request.json")
        check(request["spec"]==spec and request.get("model_sha256")==hashes["base"]
              and request.get("route_assist") is False and request.get("supervised") is False
              and request.get("longitudinal_adapter_sha256") is None
              and request.get("lateral_adapter_sha256") is None
              and request.get("steering_adapter_sha256") ==
                  (hashes["lateral"] if label=="raw_curve" else None), "evaluation request mismatch")
        complete = read(directory/stage/"evaluation.complete.json")
        check(complete.get("status")=="complete" and complete.get("episodes")==n,
              "incomplete evaluation stage")
    rows = {(r["suite_stage"],r["seed"]):r for r in report["episodes"]}
    check(len(report["episodes"])==len(expected) and set(rows)==expected,
          "missing or repeated evaluation episode")
    metrics = score(list(rows.values()))
    for metric,count in (("success_rate","success"),("collision_rate","collision"),("out_of_road_rate","offroad")):
        check(abs(report["metrics"][metric]-metrics[count]/metrics["episodes"]) < 1e-8,
              "reported rates disagree with episodes")
    return rows, metrics


def audit_run(root):
    root = Path(root)
    report = read(root/"rebuild.json")
    pair = read(root/"baseline_pair.json")
    seed, mode = report["seed"], report["mode"]
    check(seed in SEEDS and mode in ("pilot","research"), "wrong lineage")
    check(report.get("status")=="development_evaluated_not_promoted", "rebuild incomplete")
    check(pair.get("schema")=="r1_rebuilt_baseline_pair_v1" and pair.get("seed")==seed
          and pair.get("mode")==mode and pair.get("historical_baseline_recovered") is False,
          "frozen pair identity mismatch")
    for key in ("historical_baseline_recovered","historical_validation16_accessed",
                "historical_release19_accessed","r1_validation_accessed",
                "r1_release_accessed","runtime_rule_assist"):
        check(report.get(key) is False, f"invalid {key}")
    settings = PILOT if mode=="pilot" else RESEARCH
    check(report["settings"]==settings, "unexpected experiment budget")
    hashes = {}
    for key, filename in FILES.items():
        record = pair["artifacts"][key]
        check(record==report["artifacts"][key] and record["path"]==filename
              and record["sha256"]==sha(root/filename), "checkpoint hash mismatch")
        hashes[key]=record["sha256"]
    doctor = read(root/"doctor.json")
    ppo = read(root/"ppo/result.json")
    bc = read(root/"capability/result.json")
    curve = read(root/"curve/result.json")
    check(doctor["smoke_test"]=="passed" and doctor["real_steps_executed"]>0
          and doctor["metadrive"]["source_version"]==doctor["metadrive"]["assets_version"]=="0.4.3",
          "real simulator not verified")
    check(ppo["backend"]=="metadrive" and ppo["final_world_steps"]==settings["ppo_steps"]
          and ppo["final_model_sha256"]==hashes["ppo"]
          and ppo["final_segment_result"]["parameters_changed_l1"]>0, "PPO evidence mismatch")
    check(bc["source_sha256"]==hashes["ppo"] and bc["model_sha256"]==hashes["base"]
          and bc["training_split"]=="r1_rebuild_bc" and bc["aggregate_collection"]["samples"]>0
          and curve["base_model_sha256"]==hashes["base"]
          and curve["artifact"]["sha256"]==hashes["lateral"]
          and curve["split"]=="r1_rebuild_curve" and curve["samples_total"]>0, "imitation evidence mismatch")
    out = {"seed":seed,"mode":mode,"hashes":hashes,"source_commit":pair.get("source_commit"),
           "ppo_world_steps":ppo["final_world_steps"],"bc_samples":bc["aggregate_collection"]["samples"],
           "curve_samples":curve["samples_total"],"suites":{}}
    for suite in STAGES:
        base,bm = read_suite(root,"raw_base",suite,settings["eval_seeds"],hashes)
        adapted,am = read_suite(root,"raw_curve",suite,settings["eval_seeds"],hashes)
        check(set(base)==set(adapted), "unpaired scenarios")
        out["suites"][suite] = {"base":bm,"curve":am,
            "failure_to_success":sum(not base[k]["success"] and adapted[k]["success"] for k in base),
            "success_to_failure":sum(base[k]["success"] and not adapted[k]["success"] for k in base)}
    return out


def summarize(roots, require_matrix=False):
    rows, errors = [], []
    for root in roots:
        try:
            rows.append(audit_run(root))
        except (ValueError, OSError, KeyError, TypeError) as exc:
            errors.append({"path":str(root),"error":str(exc)})
    rows.sort(key=lambda r:r["seed"])
    if require_matrix:
        if [r["seed"] for r in rows]!=list(SEEDS) or any(r["mode"]!="research" for r in rows):
            errors.append({"error":"all three research lineages required"})
        if len({r["hashes"]["ppo"] for r in rows})!=len(rows):
            errors.append({"error":"PPO hashes must be distinct"})
    return {"status":"audit_complete_development_only" if rows and not errors else "incomplete_or_failed",
            "runs":rows,"errors":errors,"holdout_accessed":False,
            "claim_boundary":"shared development scenarios across independently trained lineages; not independent scenario replicates or model promotion"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("roots",nargs="+")
    p.add_argument("--output",required=True)
    p.add_argument("--require-matrix",action="store_true")
    args = p.parse_args()
    result = summarize(args.roots,args.require_matrix)
    write(args.output,result)
    import json
    print(json.dumps(result,indent=2))
    return 0 if result["status"]=="audit_complete_development_only" else 2


if __name__=="__main__":
    raise SystemExit(main())
