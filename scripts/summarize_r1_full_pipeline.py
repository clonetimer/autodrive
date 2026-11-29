#!/usr/bin/env python3
"""Aggregate three independently trained full AutoDrive R1 pipelines."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import numpy as np

LINEAGES = (101, 202, 303)
SUITES = {"capability": 15, "interaction": 12}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _bootstrap_ci(delta: np.ndarray, samples: int, seed: int) -> list[float]:
    n_lineages, n_scenarios = delta.shape
    rng = np.random.default_rng(seed)
    li = rng.integers(0, n_lineages, size=(samples, n_lineages))
    si = rng.integers(0, n_scenarios, size=(samples, n_scenarios))
    boot = delta[li[:, :, None], si[:, None, :]].mean(axis=(1, 2))
    return [float(x) for x in np.quantile(boot, [0.025, 0.975])]


def summarize_reports(reports: list[dict], bootstrap_samples: int = 5000,
                      bootstrap_seed: int = 20261129) -> dict:
    if len(reports) != 3:
        raise ValueError("exactly three independent R1 training lineages are required")
    indexed = {int(r["lineage"]): r for r in reports}
    if set(indexed) != set(LINEAGES):
        raise ValueError("missing or duplicate R1 lineage")
    for lineage, r in indexed.items():
        if r.get("schema") != "r1_full_pipeline_v1" or r.get("status") != "development_evaluated_not_promoted":
            raise ValueError("incomplete full R1 pipeline result")
        if r.get("mode") != "mixed" or r.get("budget") != 300:
            raise ValueError("unexpected R1 curriculum mode or episode budget")
        if any(r.get(k) is not False for k in ("validation_accessed", "release_accessed", "final_accessed")):
            raise ValueError("R1 validation/release/final access flag is not false")
        ledger = r.get("resource_ledger", {})
        if ledger.get("status") != "complete" or ledger.get("missing_optimizer_counters"):
            raise ValueError("full pipeline resource ledger is incomplete")
        if int(r.get("training_transitions", -1)) != int(ledger["stages"]["gpl_mixed_dagger"]["world_steps"]):
            raise ValueError("GPL transitions do not reconcile with resource ledger")
        if int(r.get("total_world_steps", -1)) != int(ledger["totals"]["world_steps"]):
            raise ValueError("full-pipeline world steps do not reconcile")

    aggregate, paired = {}, {}
    for suite, expected in SUITES.items():
        rows = [indexed[s]["suites"][suite]["episodes"] for s in LINEAGES]
        if any(len(x) != expected for x in rows):
            raise ValueError(f"{suite}: wrong episode count")
        seeds = [[int(e["seed"]) for e in x] for x in rows]
        if any(x != seeds[0] for x in seeds[1:]) or len(set(seeds[0])) != expected:
            raise ValueError(f"{suite}: lineages do not share one unique scenario roster")
        flat = [e for lineage_rows in rows for e in lineage_rows]
        aggregate[suite] = {
            "episodes": len(flat), "unique_scenarios": expected,
            "success": sum(bool(e["success"]) for e in flat),
            "collision": sum(bool(e["collision"]) for e in flat),
            "offroad": sum(bool(e["out_of_road"]) for e in flat),
            "catastrophic": sum(bool(e["collision"] or e["out_of_road"]) for e in flat),
            "mean_route_completion": float(np.mean([e["route_completion"] for e in flat])),
            "mean_avg_speed_mps": float(np.mean([e["avg_speed_mps"] for e in flat])),
            "mean_lane_abs_error_m": float(np.mean([e["lane_abs_error_m"] for e in flat])),
            "mean_jerk_rms_mps3": float(np.mean([e["jerk_rms_mps3"] for e in flat])),
            "lineage_successes": {
                str(s): sum(bool(e["success"]) for e in indexed[s]["suites"][suite]["episodes"])
                for s in LINEAGES
            },
        }
        delta = np.asarray([
            [float(row["success_delta"]) for row in indexed[s]["paired_to_raw_curve"][suite]["scenario_deltas"]]
            for s in LINEAGES
        ], dtype=float)
        if delta.shape != (3, expected):
            raise ValueError(f"{suite}: paired-to-curve scenario matrix has wrong shape")
        paired[suite] = {
            "success_rate_delta_pp": float(delta.mean() * 100.0),
            "success_rate_delta_ci95_pp": [x * 100.0 for x in _bootstrap_ci(
                delta, bootstrap_samples, bootstrap_seed + (0 if suite == "capability" else 1000))],
            "lineage_success_rate_delta_pp": {
                str(s): float(delta[i].mean() * 100.0) for i, s in enumerate(LINEAGES)
            },
            "failure_to_success": sum(r["paired_to_raw_curve"][suite]["failure_to_success"] for r in reports),
            "success_to_failure": sum(r["paired_to_raw_curve"][suite]["success_to_failure"] for r in reports),
            "catastrophic_resolved": sum(r["paired_to_raw_curve"][suite]["catastrophic_resolved"] for r in reports),
            "catastrophic_introduced": sum(r["paired_to_raw_curve"][suite]["catastrophic_introduced"] for r in reports),
            "bootstrap": "two-way pigeonhole over 3 training lineages and scenario seeds",
        }

    ledgers = [indexed[s]["resource_ledger"] for s in LINEAGES]
    resource_totals = {
        key: sum(int(x["totals"][key]) for x in ledgers)
        for key in ("world_steps", "unique_stage_transitions", "teacher_label_steps",
                    "supervisor_decision_steps", "optimizer_updates", "optimizer_sample_exposures")
    }
    return {
        "schema": "r1_full_pipeline_matrix_v1",
        "status": "development_matrix_complete_not_promoted",
        "lineages": list(LINEAGES),
        "mode": "mixed", "gpl_episode_budget_per_lineage": 300,
        "unique_development_scenarios": 27,
        "aggregate": aggregate,
        "paired_to_raw_curve": paired,
        "resource_totals": resource_totals,
        "checkpoint_hashes": {str(s): indexed[s]["hashes"] for s in LINEAGES},
        "all_final_access_flags_false": True,
        "claim_boundary": "R1 component contribution on the shared development suite; exploratory only, no final generalization or safety certification",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("comparisons", nargs="+")
    p.add_argument("--bootstrap-samples", type=int, default=5000)
    p.add_argument("--bootstrap-seed", type=int, default=20261129)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    if a.bootstrap_samples < 1000:
        p.error("bootstrap samples must be at least 1000")
    reports = [read(path) for path in a.comparisons]
    result = summarize_reports(reports, a.bootstrap_samples, a.bootstrap_seed)
    out = Path(a.output); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "aggregate": result["aggregate"],
                      "resource_totals": result["resource_totals"]}, indent=2))


if __name__ == "__main__":
    main()
