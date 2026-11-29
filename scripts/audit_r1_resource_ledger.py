#!/usr/bin/env python3
"""Audit the complete staged AutoDrive R1 resource vector.

Supports both the legacy train_gated_longitudinal_adapter result schema
(iterations/run_config.json) and the current R1 curriculum schema
(rounds/plan.json). It never runs MetaDrive or opens validation/release/final.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def _read(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read JSON artifact: {path}") from exc


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _sum_collection(rows: list[dict], label: str) -> int:
    _require(isinstance(rows, list) and bool(rows), f"{label}: missing collection rows")
    total = 0
    for row in rows:
        if "samples" in row:
            total += int(row["samples"])
        elif isinstance(row.get("summary"), dict) and "samples" in row["summary"]:
            total += int(row["summary"]["samples"])
        else:
            raise ValueError(f"{label}: collection row has no explicit sample count")
    return total


def _fit_totals(iterations: list[dict]) -> tuple[int | None, int | None]:
    updates, exposures = [], []
    for row in iterations:
        fit = row.get("fit", {})
        if "optimizer_updates" not in fit or "optimizer_sample_exposures" not in fit:
            return None, None
        updates.append(int(fit["optimizer_updates"]))
        exposures.append(int(fit["optimizer_sample_exposures"]))
    return (sum(updates), sum(exposures)) if updates else (None, None)


def _distillation_totals(stages: list[dict]) -> tuple[int | None, int | None]:
    updates, exposures = [], []
    for stage in stages:
        result = stage.get("distillation")
        if not isinstance(result, dict):
            return None, None
        stack = [result]
        while stack:
            item = stack.pop()
            if "batches" in item and "samples" in item and "epochs" in item:
                updates.append(int(item["batches"]))
                if "sample_exposures" not in item:
                    return None, None
                exposures.append(int(item["sample_exposures"]))
            else:
                stack.extend(value for value in item.values() if isinstance(value, dict))
    return (sum(updates), sum(exposures)) if updates and exposures else (None, None)


def _gpl_layout(gpl_root: Path) -> tuple[dict, dict, list[dict], int, dict, Path]:
    gpl = _read(gpl_root / "result.json")
    config_path = gpl_root / "run_config.json"
    if not config_path.is_file():
        config_path = gpl_root / "plan.json"
    gpl_config = _read(config_path)

    if isinstance(gpl.get("iterations"), list):
        rounds = gpl["iterations"]
        collection_rows = [row for item in rounds for row in item.get("collection", [])]
        samples = int(gpl.get("samples_total", _sum_collection(collection_rows, "GPL")))
        artifact = gpl.get("artifact") or gpl.get("final_artifact") or {}
    elif isinstance(gpl.get("rounds"), list):
        rounds = gpl["rounds"]
        collection_rows = [row for item in rounds for row in item.get("collection", [])]
        samples = int(rounds[-1]["cumulative_transitions"]) if rounds else 0
        artifact = gpl.get("final_artifact") or (rounds[-1].get("artifact", {}) if rounds else {})
    else:
        raise ValueError("GPL artifact must contain iterations or rounds")

    collection_samples = _sum_collection(collection_rows, "GPL")
    _require(samples == collection_samples, "GPL collection totals do not reconcile")

    artifact_path = None
    for candidate in (
        gpl_root / "iteration_2" / "adapter.pt",
        gpl_root / "gated_longitudinal_temporal_adapter.pt",
        gpl_root / "final_adapter.pt",
    ):
        if candidate.is_file():
            artifact_path = candidate
            break
    if artifact_path is None and artifact.get("path"):
        candidate = Path(artifact["path"])
        if candidate.is_file():
            artifact_path = candidate
    _require(artifact_path is not None, "GPL final checkpoint file is missing")
    artifact_sha = artifact.get("sha256")
    _require(bool(artifact_sha) and _sha(artifact_path) == artifact_sha,
             "GPL final checkpoint hash mismatch")
    return gpl, gpl_config, rounds, samples, artifact, artifact_path


def build_ledger(baseline_dir: str | Path, gpl_dir: str | Path) -> dict:
    baseline = Path(baseline_dir).resolve()
    gpl_root = Path(gpl_dir).resolve()

    rebuild = _read(baseline / "rebuild.json")
    pair = _read(baseline / "baseline_pair.json")
    ppo = _read(baseline / "ppo" / "result.json")
    bc = _read(baseline / "capability" / "result.json")
    curve = _read(baseline / "curve" / "result.json")
    gpl, gpl_config, gpl_rounds, gpl_samples, gpl_artifact, gpl_path = _gpl_layout(gpl_root)

    _require(rebuild.get("status") == "development_evaluated_not_promoted",
             "baseline rebuild is not a completed development artifact")
    _require(rebuild.get("r1_validation_accessed") is False
             and rebuild.get("r1_release_accessed") is False,
             "R1 validation/release access flag is not false")
    _require(rebuild.get("runtime_rule_assist") is False,
             "baseline rebuild enabled a runtime rule assist")
    _require(gpl_config.get("split") == "r1_train" and gpl.get("split") == "r1_train",
             "GPL data must come from the registered r1_train split")
    _require(gpl_config.get("validation_accessed") is False
             and gpl_config.get("release_accessed") is False
             and gpl.get("validation_accessed", False) is False
             and gpl.get("release_accessed", False) is False,
             "GPL validation/release access flag is not false")
    _require(ppo.get("backend") == "metadrive" and int(ppo.get("final_world_steps", 0)) > 0,
             "PPO stage must contain real MetaDrive world-step evidence")

    artifacts = pair.get("artifacts", {})
    _require(set(("ppo", "base", "lateral")).issubset(artifacts),
             "baseline_pair is missing PPO/base/lateral artifact identities")
    ppo_sha = artifacts["ppo"]["sha256"]
    base_sha = artifacts["base"]["sha256"]
    lateral_sha = artifacts["lateral"]["sha256"]
    _require(ppo.get("final_model_sha256") == ppo_sha == _sha(baseline / "ppo" / "model.pt"),
             "PPO checkpoint hash chain mismatch")
    _require(bc.get("source_sha256") == ppo_sha
             and bc.get("model_sha256") == base_sha
             and base_sha == _sha(baseline / "capability" / "model.pt"),
             "capability BC source/output checkpoint hash mismatch")
    _require(curve.get("base_model_sha256") == base_sha
             and curve.get("artifact", {}).get("sha256") == lateral_sha
             and lateral_sha == _sha(baseline / "curve" / "curve_route_adapter.pt"),
             "curve adapter checkpoint hash chain mismatch")

    preflight_hashes = gpl_config.get("preflight", {}).get("hashes", {})
    base_candidates = [gpl.get("base_model_sha256"), gpl_artifact.get("base_model_sha256"),
                       gpl_config.get("base_model_sha256"), preflight_hashes.get("base")]
    lateral_candidates = [gpl.get("lateral_adapter_sha256"), gpl_artifact.get("lateral_adapter_sha256"),
                          gpl_config.get("lateral_adapter_sha256"), preflight_hashes.get("lateral")]
    _require(any(x is not None for x in base_candidates)
             and all(x is None or x == base_sha for x in base_candidates),
             "GPL base/lateral checkpoint hash mismatch")
    _require(any(x is not None for x in lateral_candidates)
             and all(x is None or x == lateral_sha for x in lateral_candidates),
             "GPL base/lateral checkpoint hash mismatch")
    for row in gpl_rounds:
        artifact = row.get("artifact", {})
        _require(artifact.get("base_model_sha256", base_sha) == base_sha
                 and artifact.get("lateral_adapter_sha256", lateral_sha) == lateral_sha,
                 "GPL round checkpoint hash mismatch")
    if gpl_config.get("preflight", {}).get("lineage") is not None:
        _require(int(gpl_config["preflight"]["lineage"]) == int(pair.get("seed")),
                 "GPL preflight lineage differs from rebuilt baseline")

    ppo_steps = int(ppo["final_world_steps"])
    bc_samples = int(bc["aggregate_collection"]["samples"])
    bc_stage_samples = sum(int(row["new_collection"]["samples"]) for row in bc["stages"])
    _require(bc_samples == bc_stage_samples, "BC collection totals do not reconcile")
    curve_samples = int(curve["samples_total"])
    curve_stage_samples = _sum_collection(
        [item for iteration in curve["iterations"] for item in iteration["collection"]],
        "curve DAgger")
    _require(curve_samples == curve_stage_samples, "curve collection totals do not reconcile")

    ppo_result = ppo.get("final_segment_result", {})
    ppo_updates = ppo_result.get("optimizer_updates_total")
    ppo_exposures = ppo_result.get("optimizer_sample_exposures_total")
    bc_updates, bc_exposures = _distillation_totals(bc["stages"])
    curve_updates, curve_exposures = _fit_totals(curve["iterations"])
    gpl_updates, gpl_exposures = _fit_totals(gpl_rounds)

    gpl_comparison_path = gpl_root.parent / "comparison.json"
    gpl_comparison = _read(gpl_comparison_path) if gpl_comparison_path.is_file() else {}
    gpl_wall = gpl.get("elapsed_seconds", gpl_comparison.get("training_wall_seconds"))

    stages = {
        "ppo_base": {
            "world_steps": ppo_steps, "unique_stage_transitions": ppo_steps,
            "teacher_label_steps": 0, "supervisor_decision_steps": 0,
            "optimizer_updates": None if ppo_updates is None else int(ppo_updates),
            "optimizer_sample_exposures": None if ppo_exposures is None else int(ppo_exposures),
            "wall_seconds": sum(float(x.get("elapsed_seconds", 0.0)) for x in ppo.get("segments", [])),
        },
        "capability_bc": {
            "world_steps": bc_samples, "unique_stage_transitions": bc_samples,
            "teacher_label_steps": bc_samples, "supervisor_decision_steps": 0,
            "optimizer_updates": bc_updates, "optimizer_sample_exposures": bc_exposures,
            "wall_seconds": bc.get("elapsed_seconds"),
        },
        "curve_dagger": {
            "world_steps": curve_samples, "unique_stage_transitions": curve_samples,
            "teacher_label_steps": curve_samples, "supervisor_decision_steps": 0,
            "optimizer_updates": curve_updates, "optimizer_sample_exposures": curve_exposures,
            "wall_seconds": curve.get("elapsed_seconds"),
        },
        "gpl_mixed_dagger": {
            "world_steps": gpl_samples, "unique_stage_transitions": gpl_samples,
            "teacher_label_steps": gpl_samples, "supervisor_decision_steps": gpl_samples,
            "optimizer_updates": gpl_updates, "optimizer_sample_exposures": gpl_exposures,
            "wall_seconds": gpl_wall,
        },
    }
    total_steps = sum(row["world_steps"] for row in stages.values())
    teacher_steps = sum(row["teacher_label_steps"] for row in stages.values())
    supervisor_steps = sum(row["supervisor_decision_steps"] for row in stages.values())
    missing = [
        f"{stage}.{field}"
        for stage, row in stages.items()
        for field in ("optimizer_updates", "optimizer_sample_exposures")
        if row[field] is None
    ]
    return {
        "schema": "autodrive_r1_full_pipeline_resource_ledger_v2",
        "status": "complete" if not missing else "interaction_counts_verified_optimizer_counters_partial",
        "lineage": pair.get("seed"),
        "stages": stages,
        "totals": {
            "world_steps": total_steps,
            "unique_stage_transitions": total_steps,
            "teacher_label_steps": teacher_steps,
            "supervisor_decision_steps": supervisor_steps,
            "expert_supervisor_queries": teacher_steps,
            "optimizer_updates": None if missing else sum(row["optimizer_updates"] for row in stages.values()),
            "optimizer_sample_exposures": None if missing else sum(row["optimizer_sample_exposures"] for row in stages.values()),
        },
        "missing_optimizer_counters": missing,
        "checkpoint_sha256_chain": {
            "ppo": ppo_sha, "capability_base": base_sha,
            "lateral_adapter": lateral_sha, "longitudinal_adapter": gpl_artifact["sha256"],
        },
        "holdout_accessed": False,
        "runtime_rule_assists": False,
        "matched_scalar_budget_claim_allowed": False,
        "resource_vector": [
            "stage_world_steps", "teacher_label_steps", "supervisor_decision_steps",
            "unique_stage_transitions", "optimizer_updates", "optimizer_sample_exposures",
            "wall_seconds", "checkpoint_sha256_chain",
        ],
        "claim_boundary": "resource accounting only; no performance promotion or safety claim",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, help="extracted R1 rebuild artifact root")
    parser.add_argument("--gpl", required=True, help="extracted GPL curriculum training root")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    ledger = build_ledger(args.baseline, args.gpl)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(ledger, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": ledger["status"], "lineage": ledger["lineage"],
        "world_steps": ledger["totals"]["world_steps"],
        "teacher_label_steps": ledger["totals"]["teacher_label_steps"],
        "supervisor_decision_steps": ledger["totals"]["supervisor_decision_steps"],
        "missing_optimizer_counters": ledger["missing_optimizer_counters"],
    }, indent=2))


if __name__ == "__main__":
    main()
