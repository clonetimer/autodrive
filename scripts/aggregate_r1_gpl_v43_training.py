"""Aggregate nine R1 v4.3 matched-budget GPL candidate training receipts.

This validates lineage/variant completeness, exact source anchors, checkpoint
bytes, resource accounting and original diagnostic-holdout metrics. It does not
promote a candidate or access the new development cohort/final reserve.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path

import torch

try:
    import _bootstrap
except ModuleNotFoundError:
    from scripts import _bootstrap
try:
    from audit_r1_gpl_directional_calibration import MANIFEST, file_sha
except ModuleNotFoundError:
    from scripts.audit_r1_gpl_directional_calibration import MANIFEST, file_sha

LINEAGES = (101, 202, 303)
VARIANTS = ("directional_gate", "brake_tail", "combined")
TRAINING_SEEDS = {101: 16400, 202: 17400, 303: 18400}
EXPECTED_FORMAT = {
    "directional_gate": "r1_directional_gpl_v43",
    "brake_tail": "gated_longitudinal_temporal_adapter_v42",
    "combined": "r1_directional_gpl_v43",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def find_baseline_report(root: Path):
    candidates = []
    for path in root.rglob("*.json"):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if value.get("schema") == "r1_gpl_directional_calibration_audit_v1":
            candidates.append((path, value))
    require(len(candidates) == 1, f"expected one baseline calibration report, found {len(candidates)}")
    return candidates[0]


def read_candidate(root: Path, lineage: int, variant: str):
    folder = root / str(lineage) / variant
    result_path = folder / "result.json"
    model_path = folder / "longitudinal_v43.pt"
    require(result_path.is_file() and model_path.is_file(),
            f"missing candidate output for {lineage}/{variant}")
    result = json.loads(result_path.read_text(encoding="utf-8"))
    require(result.get("schema") == "r1_gpl_v43_training_result_v1", "wrong candidate result schema")
    require(result.get("status") == "candidate_trained_not_promoted", "candidate was incorrectly promoted")
    require(result.get("lineage") == lineage and result.get("variant") == variant, "candidate identity mismatch")
    require(result.get("validation_accessed") is False and result.get("release_accessed") is False
            and result.get("final_accessed") is False, "forbidden evaluation domain accessed")
    require(file_sha(model_path.read_bytes()) == result["model_sha256"], "candidate model byte hash mismatch")
    payload = torch.load(model_path, map_location="cpu", weights_only=False)
    require(payload.get("format") == EXPECTED_FORMAT[variant], "candidate artifact format mismatch")
    require(payload.get("base_model_sha256") == MANIFEST[lineage]["base_sha256"], "PPO anchor mismatch")
    require(payload.get("lateral_adapter_sha256") == MANIFEST[lineage]["lateral_sha256"], "curve anchor mismatch")
    require(payload.get("dataset_sha256") == result["dataset_sha256"], "candidate dataset fingerprint mismatch")

    training = result["training"]
    require(training["variant"] == variant and training["lineage"] == lineage, "training receipt identity mismatch")
    require(training["source_training_seed"] == TRAINING_SEEDS[lineage], "training seed lineage mismatch")
    require(training["source_dataset_sha256"] == result["dataset_sha256"], "source dataset hash mismatch")
    require(training["teacher_calls"] == 0 and training["new_environment_interactions"] == 0,
            "candidate unexpectedly used a teacher or new environment interactions")
    require(training["training_holdout_used_for_gradient"] is False, "diagnostic holdout leaked into gradients")
    require(training["validation_accessed"] is False and training["release_accessed"] is False
            and training["final_accessed"] is False, "training receipt reports forbidden access")
    require(training["epochs_per_round"] == 40 and len(training["rounds"]) == 3,
            "training schedule mismatch")
    require(training["optimizer_updates"] > 0 and training["sample_exposures"] > 0,
            "missing optimizer resource counters")
    require(training["sample_exposures"] == sum(r["sample_exposures"] for r in training["rounds"]),
            "sample exposure sum mismatch")
    require(training["optimizer_updates"] == sum(r["optimizer_updates"] for r in training["rounds"]),
            "optimizer update sum mismatch")
    require(len(result["diagnostic_holdout"]) > 0, "missing diagnostic holdout metrics")
    return result, model_path, payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate-root", type=Path, required=True)
    parser.add_argument("--baseline-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    baseline_path, baseline = find_baseline_report(args.baseline_root)
    require(baseline.get("final_accessed") is False and baseline.get("validation_outputs_opened") is False
            and baseline.get("release_accessed") is False, "baseline audit violates domain boundary")
    require(set(baseline["lineages"]) == {str(x) for x in LINEAGES}, "baseline lineage roster mismatch")

    rows = []
    datasets = {}
    per_lineage_resources = {}
    for lineage in LINEAGES:
        lineage_rows = []
        for variant in VARIANTS:
            result, model_path, payload = read_candidate(args.candidate_root, lineage, variant)
            datasets.setdefault(lineage, set()).add(result["dataset_sha256"])
            lineage_rows.append(result)
            base_metrics = baseline["lineages"][str(lineage)]
            metrics = result["diagnostic_holdout"]
            rows.append({
                "lineage": lineage,
                "variant": variant,
                "model_sha256": result["model_sha256"],
                "dataset_sha256": result["dataset_sha256"],
                "optimizer_updates": result["training"]["optimizer_updates"],
                "sample_exposures": result["training"]["sample_exposures"],
                "elapsed_seconds": result["training"]["elapsed_seconds"],
                "baseline_rear_only_gate_false_positive_rate": base_metrics["rear_only_gate_false_positive_rate"],
                "candidate_rear_only_gate_false_positive_rate": metrics["rear_only_gate_false_positive_rate"],
                "delta_rear_only_gate_false_positive_rate": (
                    metrics["rear_only_gate_false_positive_rate"] - base_metrics["rear_only_gate_false_positive_rate"]),
                "baseline_front_strong_brake_underdelivery_rate": base_metrics["front_only_strong_brake_underdelivery_rate"],
                "candidate_front_strong_brake_underdelivery_rate": metrics["front_only_strong_brake_underdelivery_rate"],
                "delta_front_strong_brake_underdelivery_rate": (
                    metrics["front_only_strong_brake_underdelivery_rate"] - base_metrics["front_only_strong_brake_underdelivery_rate"]),
                "baseline_gate_brier": base_metrics["gate_brier"],
                "candidate_gate_brier": metrics["gate_brier"],
                "delta_gate_brier": metrics["gate_brier"] - base_metrics["gate_brier"],
                "front_strong_brake_count": metrics["front_only_strong_brake_target_count"],
                "rear_only_negative_count": metrics["rear_only_low_severity_teacher_negative_count"],
                "format": payload["format"],
                "promoted": False,
            })
        require(len(datasets[lineage]) == 1, f"variants did not use identical source data for lineage {lineage}")
        resource_signatures = {
            (r["training"]["optimizer_updates"], r["training"]["sample_exposures"])
            for r in lineage_rows
        }
        require(len(resource_signatures) == 1, f"variants received unequal optimizer exposure for lineage {lineage}")
        per_lineage_resources[str(lineage)] = {
            "source_dataset_sha256": next(iter(datasets[lineage])),
            "optimizer_updates_per_variant": lineage_rows[0]["training"]["optimizer_updates"],
            "sample_exposures_per_variant": lineage_rows[0]["training"]["sample_exposures"],
            "teacher_calls_per_variant": 0,
            "new_environment_interactions_per_variant": 0,
        }

    require(all(len(datasets[x]) == 1 for x in LINEAGES), "dataset consistency failure")
    output = {
        "schema": "r1_gpl_v43_matched_training_aggregate_v1",
        "status": "all_candidates_trained_not_promoted",
        "baseline_report": str(baseline_path),
        "baseline_scope": "original mixed300 training diagnostic holdout; not independent validation",
        "lineages": per_lineage_resources,
        "candidate_count": len(rows),
        "candidate_roster": rows,
        "new_development_cohort_accessed": False,
        "validation_accessed": False,
        "release_accessed": False,
        "final_accessed": False,
        "promotion": "none",
        "next_gate": "Run paired raw MetaDrive evaluation on the reserved 66000-66026 development cohort only after training artifacts and candidate hashes are frozen.",
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps(output, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
