#!/usr/bin/env python3
"""Audit the full AutoDrive R1 training resource vector from archived stage outputs.

The ledger counts real environment interactions and expert/supervisor queries by
stage, verifies the checkpoint hash chain, and reports optimizer work only when
the training artifact explicitly records it. It never runs MetaDrive or opens
any validation/release/final split.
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
    return sum(int(row["samples"]) for row in rows)


def _fit_totals(iterations: list[dict]) -> tuple[int | None, int | None]:
    updates, exposures = [], []
    for row in iterations:
        fit = row.get("fit", {})
        if "optimizer_updates" not in fit or "optimizer_sample_exposures" not in fit:
            return None, None
        updates.append(int(fit["optimizer_updates"]))
        exposures.append(int(fit["optimizer_sample_exposures"]))
    return sum(updates), sum(exposures)


def _distillation_totals(stages: list[dict]) -> tuple[int | None, int | None]:
    updates, exposures = [], []
    for stage in stages:
        result = stage.get("distillation")
        if not isinstance(result, dict):
            return None, None
        # Balanced R1 uses one result; componentwise/anchored variants may
        # contain several independently optimized components.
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


def build_ledger(baseline_dir: str | Path, gpl_dir: str | Path) -> dict:
    baseline = Path(baseline_dir).resolve()
    gpl_root = Path(gpl_dir).resolve()

    rebuild = _read(baseline / "rebuild.json")
    pair = _read(baseline / "baseline_pair.json")
    ppo = _read(baseline / "ppo" / "result.json")
    bc = _read(baseline / "capability" / "result.json")
    curve = _read(baseline / "curve" / "result.json")
    gpl = _read(gpl_root / "result.json")
    gpl_config = _read(gpl_root / "run_config.json")

    _require(rebuild.get("status") == "development_evaluated_not_promoted",
             "baseline rebuild is not a completed development artifact")
    _require(rebuild.get("r1_validation_accessed") is False
             and rebuild.get("r1_release_accessed") is False,
             "R1 validation/release access flag is not false")
    _require(rebuild.get("runtime_rule_assist") is False,
             "baseline rebuild enabled a runtime rule assist")
    _require(gpl_config.get("split") == "r1_train" and gpl.get("split") == "r1_train",
             "GPL data must come from the registered r1_train split")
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
    _require(gpl.get("base_model_sha256") == base_sha
             and gpl.get("lateral_adapter_sha256") == lateral_sha,
             "GPL base/lateral checkpoint hash mismatch")

    ppo_steps = int(ppo["final_world_steps"])
    bc_samples = int(bc["aggregate_collection"]["samples"])
    bc_stage_samples = sum(int(row["new_collection"]["samples"]) for row in bc["stages"])
    _require(bc_samples == bc_stage_samples, "BC collection totals do not reconcile")
    curve_samples = int(curve["samples_total"])
    curve_stage_samples = _sum_collection(
        [item for iteration in curve["iterations"] for item in iteration["collection"]],
        "curve DAgger")
    _require(curve_samples == curve_stage_samples, "curve collection totals do not reconcile")
    gpl_samples = int(gpl["samples_total"])
    gpl_stage_samples = _sum_collection(
        [item for iteration in gpl["iterations"] for item in iteration["collection"]],
        "GPL DAgger")
    _require(gpl_samples == gpl_stage_samples, "GPL collection totals do not reconcile")

    ppo_result = ppo.get("final_segment_result", {})
    ppo_updates = ppo_result.get("optimizer_updates_total")
    ppo_exposures = ppo_result.get("optimizer_sample_exposures_total")
    bc_updates, bc_exposures = _distillation_totals(bc["stages"])
    curve_updates, curve_exposures = _fit_totals(curve["iterations"])
    gpl_updates, gpl_exposures = _fit_totals(gpl["iterations"])

    stages = {
        "ppo_base": {
            "world_steps": ppo_steps, "unique_transitions": ppo_steps,
            "expert_queries": 0,
            "optimizer_updates": None if ppo_updates is None else int(ppo_updates),
            "optimizer_sample_exposures": None if ppo_exposures is None else int(ppo_exposures),
            "wall_seconds": sum(float(x.get("elapsed_seconds", 0.0)) for x in ppo.get("segments", [])),
        },
        "capability_bc": {
            "world_steps": bc_samples, "unique_transitions": bc_samples,
            "expert_queries": bc_samples,
            "optimizer_updates": bc_updates, "optimizer_sample_exposures": bc_exposures,
            "wall_seconds": bc.get("elapsed_seconds"),
        },
        "curve_dagger": {
            "world_steps": curve_samples, "unique_transitions": curve_samples,
            "expert_queries": curve_samples,
            "optimizer_updates": curve_updates, "optimizer_sample_exposures": curve_exposures,
            "wall_seconds": curve.get("elapsed_seconds"),
        },
        "gpl_mixed_dagger": {
            "world_steps": gpl_samples, "unique_transitions": gpl_samples,
            "expert_queries": gpl_samples,
            "optimizer_updates": gpl_updates, "optimizer_sample_exposures": gpl_exposures,
            "wall_seconds": gpl.get("elapsed_seconds"),
        },
    }
    total_steps = sum(row["world_steps"] for row in stages.values())
    total_queries = sum(row["expert_queries"] for row in stages.values())
    counter_fields = ("optimizer_updates", "optimizer_sample_exposures")
    missing = [
        f"{stage}.{field}"
        for stage, row in stages.items()
        for field in counter_fields
        if row[field] is None
    ]
    return {
        "schema": "autodrive_r1_full_pipeline_resource_ledger_v1",
        "status": "complete" if not missing else "interaction_counts_verified_optimizer_counters_partial",
        "lineage": pair.get("seed"),
        "stages": stages,
        "totals": {
            "world_steps": total_steps,
            "unique_stage_transitions": total_steps,
            "expert_supervisor_queries": total_queries,
            "optimizer_updates": None if missing else sum(row["optimizer_updates"] for row in stages.values()),
            "optimizer_sample_exposures": None if missing else sum(row["optimizer_sample_exposures"] for row in stages.values()),
        },
        "missing_optimizer_counters": missing,
        "holdout_accessed": False,
        "runtime_rule_assists": False,
        "matched_scalar_budget_claim_allowed": False,
        "resource_vector": [
            "stage_world_steps", "expert_supervisor_queries", "unique_transitions",
            "optimizer_updates", "optimizer_sample_exposures", "wall_seconds",
            "checkpoint_sha256_chain",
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
        "expert_supervisor_queries": ledger["totals"]["expert_supervisor_queries"],
        "missing_optimizer_counters": ledger["missing_optimizer_counters"],
    }, indent=2))


if __name__ == "__main__":
    main()
