"""Read-only receipt validation and paired final analysis. Never runs an environment.

The runner must supply original evaluation/complete/failure JSON files. The
analysis accepts no partial candidate matrix. No final authorization here.
"""
from __future__ import annotations
import hashlib
import json
import math
from pathlib import Path

from sota_final_checkpoint_audit import METHODS, SEEDS, BUDGETS, key, require

METRICS = ("success", "collision", "out_of_road", "catastrophic",
           "route_completion", "avg_speed_mps", "stall_time_fraction",
           "jerk_rms_mps3", "inference_p95_ms")
BOOTSTRAP_SEED = 20261129
BOOTSTRAP_REPLICATES = 5000


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_stage(directory, spec, lineage):
    """Verify original artifacts against a predeclared stage, not reported counts."""
    directory = Path(directory)
    paths = {name: directory / name for name in
             ("evaluation.json", "evaluation.complete.json", "failure_traces.json")}
    report, complete, failures = (json.loads(p.read_text(encoding="utf-8"))
                                  for p in paths.values())
    expected = list(spec["seeds"])
    n = len(expected)
    require(n > 0 and len(set(expected)) == n, "invalid stage seed roster")
    cfg = report["env_config"]
    require(report["backend"] == "metadrive" and report["observation"] == "state"
            and cfg["backend"] == "metadrive" and cfg["observation"] == "state"
            and cfg["num_agents"] == 1 and cfg["state_schema_version"] == 4
            and cfg["neighbors"] == 6 and cfg["dt"] == .1 and cfg["substeps"] == 5
            and cfg["seed"] == lineage and cfg["observation_noise"] == 0
            and not cfg["dataset"] and cfg["safety_supervisor"] is False
            and cfg["route_assist"] is False
            and cfg["metadrive_map"] == spec["metadrive_map"]
            and cfg["target_speed"] == spec["target_speed"]
            and cfg["metadrive_traffic_density"] == spec["traffic_density"]
            and cfg["max_steps"] == spec["max_steps"], "wrong actual environment")
    rows = report["episodes"]
    require(report["seeds"] == expected and len(rows) == n
            and {x["seed"] for x in rows} == set(expected), "episode roster mismatch")
    require(complete["status"] == "complete" and complete["episodes"] == n
            and complete["world_steps"] == report["world_steps"]
            == sum(x["steps"] for x in rows), "incomplete stage or world-step mismatch")
    checked = {}
    for row in rows:
        require(all(type(row.get(k)) is bool for k in
                    ("success", "collision", "out_of_road", "truncated")), "invalid outcome")
        require(not (row["success"] and (row["collision"] or row["out_of_road"])),
                "inconsistent outcome")
        require(type(row["steps"]) is int and 0 < row["steps"] <= spec["max_steps"],
                "invalid episode steps")
        require(row["safety_interventions"] == row["route_assist_interventions"] == 0,
                "runtime intervention")
        for m in METRICS[4:]:
            v = row.get(m)
            require(type(v) in (float, int) and math.isfinite(v) and v >= 0,
                    "invalid metric: " + m)
        require(row["route_completion"] <= 1.000001
                and row["stall_time_fraction"] <= 1.000001, "invalid fraction")
        checked[row["seed"]] = dict(row, catastrophic=row["collision"] or row["out_of_road"],
                                    suite_stage=spec["name"])
    failed = {s for s, row in checked.items() if not row["success"]}
    require(len(failures) == report["failure_count"] == len(failed)
            and {f["seed"] for f in failures} == failed, "failure trace roster mismatch")
    for f in failures:
        row = checked[f["seed"]]
        require(f["backend"] == "metadrive" and f["agent"] == row["agent"]
                and all(f[k] == row[k] for k in ("collision", "out_of_road", "truncated"))
                and isinstance(f["trace"], list) and bool(f["trace"]), "invalid failure trace")
    return {"spec": spec, "lineage": lineage, "episodes": [checked[s] for s in expected],
            "sha256": {name: sha(p) for name, p in paths.items()}}


def analyze(arms, manifest):
    """Scenario-cluster paired bootstrap, conditional on the fixed three lineages.

    Each arm contains audited stage receipts. No seed exclusion, imputation or
    post-holdout selection. Report R1 minus comparator; rates are fractions.
    """
    import numpy as np
    stages = [(suite, spec) for suite in ("capability", "interaction")
              for spec in manifest[suite]["stages"]]
    require(len(stages) == 9 and all(len(s["seeds"]) == (60 if u == "capability" else 75)
                                    for u, s in stages), "wrong final stage sizes")
    roster = [s for _, spec in stages for s in spec["seeds"]]
    require(roster == list(range(65000, 65600)), "wrong final scenario roster")
    expected = {(m, b, l) for m in METHODS for b in BUDGETS for l in SEEDS}
    expected |= {("r1", None, l) for l in SEEDS}
    require(len(arms) == 75 and {key(a) for a in arms} == expected, "incomplete candidate matrix")
    matrix = {}
    for arm in arms:
        k = key(arm)
        receipts = arm["stages"]
        require(len(receipts) == 9, "missing stage receipt")
        values = []
        for receipt, (_, spec) in zip(receipts, stages):
            require(receipt["spec"] == spec and receipt["lineage"] == k[2],
                    "wrong stage/lineage")
            rows = receipt["episodes"]
            require([e["seed"] for e in rows] == spec["seeds"], "wrong episode roster")
            values.extend([[float(e[m]) for m in METRICS] for e in rows])
        v = np.asarray(values)
        require(v.shape == (600, len(METRICS)) and np.isfinite(v).all(), "invalid metric matrix")
        matrix[k] = v
    groups = {"capability": list(range(300)), "interaction": list(range(300, 600)),
              "all": list(range(600))}
    for _, spec in stages:
        groups[spec["name"]] = [s - 65000 for s in spec["seeds"]]
    # Stratify the aggregate by stage, retaining the original stage proportions.
    rng = np.random.default_rng(BOOTSTRAP_SEED)
    draws = {spec["name"]: rng.choice(groups[spec["name"]],
             size=(BOOTSTRAP_REPLICATES, len(spec["seeds"])), replace=True)
             for _, spec in stages}
    def summary(v):
        return {m: float(x) for m, x in zip(METRICS, v.mean(axis=0))}
    arm_summaries = [{"method": k[0], "budget": k[1], "lineage": k[2],
                      "groups": {g: summary(v[idx]) for g, idx in groups.items()}}
                     for k, v in matrix.items()]
    comparisons = []
    for m in METHODS:
        for b in BUDGETS:
            d = np.stack([matrix[("r1", None, l)] - matrix[(m, b, l)] for l in SEEDS])
            per_seed = d.mean(axis=0)
            results = {}
            for g, idx in groups.items():
                pieces = [draws[spec["name"]] for suite, spec in stages
                          if g in ("all", suite, spec["name"])]
                sample = np.concatenate(pieces, axis=1)
                # Avoid materializing 5000 x 600 x 9 simultaneously.
                ci = np.stack([np.quantile(per_seed[:, j][sample].mean(axis=1), [.025, .975])
                               for j in range(len(METRICS))], axis=0)
                results[g] = {metric: {"difference": float(per_seed[idx, j].mean()),
                                       "ci95": ci[j].tolist(),
                                       "lineage_differences": d[:, idx, j].mean(axis=1).tolist()}
                              for j, metric in enumerate(METRICS)}
            comparisons.append({"comparator": m, "budget": b,
                                "family": "primary" if b == 200000 else "secondary",
                                "groups": results})
    return {"schema": "sota_r1_final_paired_analysis_v1", "candidate_count": 75,
            "independent_scenarios": 600, "rollouts": 45000,
            "bootstrap_seed": BOOTSTRAP_SEED, "bootstrap_replicates": BOOTSTRAP_REPLICATES,
            "interval_scope": "scenario-cluster, stratified by stage, conditional on three fixed lineages; pointwise not multiplicity-adjusted",
            "difference_direction": "R1 minus comparator", "r1_budget_equivalent": False,
            "arm_summaries": arm_summaries, "comparisons": comparisons}
