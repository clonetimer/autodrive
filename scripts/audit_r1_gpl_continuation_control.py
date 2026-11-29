"""Audit the one missing matched continuation arm against immutable P3 receipts."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path

from aggregate_r1_gpl_v43_dev import (
    ARMS, LINEAGES, SUITES, FROZEN_ANCHORS, CAPABILITY_SEEDS, INTERACTION_SEEDS,
    check_stage_receipts, digest, load_reports, load_training_summary,
    paired_contrast, read, require, suite_summary, valid_sha,
)

ARM = "continuation_control"
TRAINING_SEEDS = {101: 16400, 202: 17400, 303: 18400}


def check_control(model_dir, lineage, training_summary):
    r = read(model_dir / "result.json")
    t = r["training"]
    ledger = training_summary["lineages"][str(lineage)]
    base, curve, _ = FROZEN_ANCHORS[lineage]
    require(r.get("schema") == "r1_gpl_v43_training_result_v1"
            and r.get("status") == "candidate_trained_not_promoted"
            and r.get("lineage") == lineage and r.get("variant") == ARM,
            "wrong continuation receipt")
    require(all(r.get(k) is False and t.get(k) is False
                for k in ("validation_accessed", "release_accessed", "final_accessed")),
            "forbidden domain accessed")
    require(t["lineage"] == lineage and t["variant"] == ARM
            and t["source_training_seed"] == TRAINING_SEEDS[lineage]
            and t["source_dataset_sha256"] == r["dataset_sha256"] == ledger["source_dataset_sha256"],
            "control lineage / data differs")
    require(t["epochs_per_round"] == 40 and t["batch_size"] == 512 and len(t["rounds"]) == 3
            and t["brake_tail_weight"] == 0 and t["teacher_calls"] == t["new_environment_interactions"] == 0
            and t["training_holdout_used_for_gradient"] is False, "not the matched no-treatment continuation")
    for row in t["rounds"]:
        require(row["brake_tail_weight"] == 0 and row["strong_front_brake_samples_seen"] == 0
                and row["sample_exposures"] == 40*row["training_samples"]
                and row["optimizer_updates"] == 40*math.ceil(row["training_samples"]/512),
                "round exposure / treatment mismatch")
    require(t["optimizer_updates"] == sum(x["optimizer_updates"] for x in t["rounds"])
            == ledger["optimizer_updates_per_variant"]
            and t["sample_exposures"] == sum(x["sample_exposures"] for x in t["rounds"])
            == ledger["sample_exposures_per_variant"], "unequal continuation optimization budget")
    artifact = t["artifact"]
    require(valid_sha(r["model_sha256"]) and digest(model_dir / "longitudinal_v43.pt") == r["model_sha256"]
            == artifact["sha256"] and artifact["base_model_sha256"] == base
            and artifact["lateral_adapter_sha256"] == curve
            and artifact["dataset_sha256"] == r["dataset_sha256"], "control checkpoint provenance mismatch")
    return r


def check_evaluation(folder, lineage, suite, model_hash, original_runtime_hash):
    p = folder / "suite_report.json"
    r = read(p)
    base, curve, _ = FROZEN_ANCHORS[lineage]
    expected = list(CAPABILITY_SEEDS if suite == "capability" else INTERACTION_SEEDS)
    require(r.get("schema") == "r1_gpl_v43_dev_suite_v1"
            and r.get("status") == "development_evaluation_complete_not_promoted"
            and (r.get("lineage"),r.get("arm"),r.get("suite")) == (lineage,ARM,suite)
            and r["cohort_id"] == "R1-GPL-v43-P3-DEV-66000-66026"
            and r["seed_roster"] == expected and sorted(e["seed"] for e in r["episodes"]) == expected,
            "control evaluation identity/seed mismatch")
    require(all(r.get(k) is False for k in ("runtime_safety_supervisor","route_assist","validation_accessed",
                                            "release_accessed","final_accessed","promoted"))
            and r["teacher_calls"] == 0, "assistance or forbidden domain access")
    require((r["base_model_sha256"],r["curve_adapter_sha256"],r["longitudinal_adapter_sha256"])
            == (base,curve,model_hash) and r["longitudinal_format"] == "gated_longitudinal_temporal_adapter_v42",
            "evaluation does not use exact control checkpoint")
    check_stage_receipts(p,r,suite)
    require(digest(p.parents[4] / "reports/runtime/pip-freeze.txt") == original_runtime_hash,
            "control runtime differs from original P3")
    return r


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--training-summary", required=True, type=Path)
    p.add_argument("--model-dir", type=Path)
    p.add_argument("--lineage", type=int, choices=LINEAGES)
    p.add_argument("--model-root", type=Path)
    p.add_argument("--eval-root", type=Path)
    p.add_argument("--original-reports", type=Path)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    training, hashes = load_training_summary(a.training_summary)
    if a.model_dir is not None:
        require(a.lineage in LINEAGES, "lineage required")
        r = check_control(a.model_dir,a.lineage,training)
        print(json.dumps({"lineage":a.lineage,"arm":ARM,"model_sha256":r["model_sha256"],
                          "optimizer_updates":r["training"]["optimizer_updates"],
                          "sample_exposures":r["training"]["sample_exposures"]},indent=2))
        return
    require(all(x is not None for x in (a.model_root,a.eval_root,a.original_reports,a.output)),
            "aggregate requires all artifact roots")
    original = load_reports(a.original_reports, hashes)
    locks = {digest(x) for x in a.original_reports.rglob("pip-freeze.txt")}
    require(len(locks) == 1, "original P3 runtime lock mismatch")
    runtime = next(iter(locks))
    all_reports = dict(original)
    controls = {}
    for lineage in LINEAGES:
        r = check_control(a.model_root / f"r1-gpl-continuation-model-{lineage}",lineage,training)
        controls[str(lineage)] = {"model_sha256":r["model_sha256"],"training":r["training"],
                                  "diagnostic_holdout":r["diagnostic_holdout"]}
        for suite in SUITES:
            folder = a.eval_root / f"r1-gpl-continuation-eval-{lineage}" / "outputs" / str(lineage) / ARM / suite
            all_reports[lineage,ARM,suite] = check_evaluation(folder,lineage,suite,r["model_sha256"],runtime)
    require(len(all_reports)==30, "wrong combined roster")
    matched = dict(all_reports)
    for lineage in LINEAGES:
        for suite in SUITES:
            matched[lineage,"v42",suite] = all_reports[lineage,ARM,suite]
    contrasts = {arm:{suite:paired_contrast(matched,arm,suite) for suite in SUITES}
                 for arm in ARMS if arm!="v42"}
    result = {
        "schema":"r1_gpl_continuation_control_v1",
        "status":"exploratory_matched_continuation_complete_not_promoted",
        "original_evaluation_run":46259834794,
        "original_archive_acceptance_run":46270697128,
        "training_run":46258361492,
        "cohort_id":"R1-GPL-v43-P3-DEV-66000-66026",
        "unique_scenarios":list(range(66000,66027)),
        "new_control_training_arms":3,
        "new_control_rollouts":81,
        "total_rollouts_including_archives":405,
        "controls":controls,
        "summaries":{arm:{s:suite_summary(all_reports,arm,s) for s in SUITES} for arm in (*ARMS,ARM)},
        "control_vs_frozen_v42":{s:paired_contrast(all_reports,ARM,s) for s in SUITES},
        "treatments_vs_matched_continuation":contrasts,
        "per_lineage":{str(l):{a:{s:{"success":sum(e["success"] for e in all_reports[l,a,s]["episodes"]),
                                      "catastrophic":sum(e["collision"] or e["out_of_road"] for e in all_reports[l,a,s]["episodes"])}
                                    for s in SUITES} for a in (*ARMS,ARM)} for l in LINEAGES},
        "claim_boundary":"Equal added optimizer exposure and common objective only; the cohort has already been consumed. Exploratory treatment contrasts do not establish safety or generalization.",
        "new_teacher_calls":0,"new_training_environment_interactions":0,
        "validation_accessed":False,"release_accessed":False,"final_accessed":False,"promoted":False
    }
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"summaries":result["summaries"],
                      "per_lineage":result["per_lineage"],
                      "interaction_success_contrasts":{arm:v["interaction"]["paired_deltas"]["success"]
                          for arm,v in contrasts.items()},
                      "control_vs_frozen":result["control_vs_frozen_v42"]["interaction"]["paired_deltas"]["success"],
                      "final_accessed":False},indent=2))


if __name__=="__main__":
    main()
