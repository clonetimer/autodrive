#!/usr/bin/env python3
"""Audit matched SOTA-R1 development budget ladders.

This is a read-only analysis tool. It never creates a MetaDrive environment,
loads a checkpoint, trains a policy, or reads the sealed final split.
"""
from __future__ import annotations

import argparse
import json
import math
import zipfile
from pathlib import Path

import numpy as np

LINEAGES = (101, 202, 303)
SUITES = {"capability": 15, "interaction": 12}
SUITE_SEED_START = {"capability": 64000, "interaction": 64015}
METRICS = {
    "success_rate": ("success", 100.0, "percentage_points"),
    "collision_rate": ("collision", 100.0, "percentage_points"),
    "offroad_rate": ("out_of_road", 100.0, "percentage_points"),
    "route_completion": ("route_completion", 100.0, "percentage_points"),
    "avg_speed_mps": ("avg_speed_mps", 1.0, "m/s"),
    "stall_time_fraction": ("stall_time_fraction", 100.0, "percentage_points"),
    "jerk_rms_mps3": ("jerk_rms_mps3", 1.0, "m/s^3"),
    "inference_p95_ms": ("inference_p95_ms", 1.0, "ms"),
}


def load_matrix(path: str | Path) -> dict:
    """Load one JSON matrix from a JSON file, artifact ZIP, or extracted folder."""
    source = Path(path)
    if source.is_dir():
        files = sorted(source.rglob("*.json"))
        if len(files) != 1:
            raise ValueError(f"{source}: expected exactly one JSON matrix, found {len(files)}")
        return json.loads(files[0].read_text(encoding="utf-8"))
    if zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as archive:
            names = [n for n in archive.namelist() if n.lower().endswith(".json")]
            if len(names) != 1:
                raise ValueError(f"{source}: expected exactly one JSON matrix, found {len(names)}")
            return json.loads(archive.read(names[0]))
    return json.loads(source.read_text(encoding="utf-8"))


def _lineage(arm: dict) -> int:
    value = arm.get("seed", arm.get("lineage"))
    if value is None:
        raise ValueError("arm is missing seed/lineage")
    return int(value)


def validate_matrix(matrix: dict, budget: int, family: str, methods: tuple[str, ...]) -> dict:
    if matrix.get("final_accessed", False) is not False:
        raise ValueError("matrix indicates final holdout access")
    if matrix.get("r1_holdout_accessed", False) is not False:
        raise ValueError("matrix indicates R1 holdout access")
    if matrix.get("unique_development_scenarios") != 27:
        raise ValueError("matrix must use exactly the 27 registered development scenarios")

    arms = matrix.get("arms")
    if not isinstance(arms, list):
        raise ValueError("matrix is missing arms")
    indexed: dict[str, dict[int, dict]] = {}
    for method in methods:
        selected = [arm for arm in arms if arm.get("method") == method]
        if len(selected) != len(LINEAGES):
            raise ValueError(f"{family}/{method}/{budget}: expected 3 arms, found {len(selected)}")
        indexed[method] = {}
        for arm in selected:
            lineage = _lineage(arm)
            if lineage not in LINEAGES or lineage in indexed[method]:
                raise ValueError(f"{family}/{method}/{budget}: invalid or duplicate lineage {lineage}")
            if int(arm.get("actual_training_steps", -1)) != budget:
                raise ValueError(f"{family}/{method}/{budget}/{lineage}: wrong actual training steps")
            if arm.get("final_accessed", False) or arm.get("r1_holdout_accessed", False):
                raise ValueError(f"{family}/{method}/{budget}/{lineage}: holdout access flag is true")
            if family == "imitation":
                if int(arm.get("new_teacher_calls", -1)) != budget:
                    raise ValueError("imitation teacher calls do not match the world-step budget")
                if int(arm.get("training_labels", -1)) != budget:
                    raise ValueError("imitation training labels do not match the budget")
            if family == "egpo" and int(arm.get("teacher_calls", -1)) != budget:
                raise ValueError("EGPO-adapted teacher calls do not match the world-step budget")

            suites = arm.get("suites", {})
            if not all(name in suites for name in SUITES):
                raise ValueError(f"{family}/{method}/{budget}/{lineage}: missing suite")
            for suite, expected_count in SUITES.items():
                episodes = suites[suite].get("episodes")
                if not isinstance(episodes, list) or len(episodes) != expected_count:
                    raise ValueError(f"{family}/{method}/{budget}/{lineage}/{suite}: wrong episode count")
                scenario_ids = [int(row["seed"]) for row in episodes]
                if len(set(scenario_ids)) != expected_count:
                    raise ValueError(f"{family}/{method}/{budget}/{lineage}/{suite}: duplicate scenario seed")
                start = SUITE_SEED_START[suite]
                if set(scenario_ids) != set(range(start, start + expected_count)):
                    raise ValueError(f"{family}/{method}/{budget}/{lineage}/{suite}: unexpected registered development scenario seeds")
                for row in episodes:
                    for field, _, _ in METRICS.values():
                        if field not in row or row[field] is None:
                            raise ValueError(f"episode missing required metric {field}")
                    for field, _, _ in METRICS.values():
                        value = row[field]
                        if isinstance(value, (int, float)) and not math.isfinite(float(value)):
                            raise ValueError(f"non-finite episode metric {field}")
            indexed[method][lineage] = arm

    return indexed


def _episode_index(arms_by_lineage: dict[int, dict], suite: str) -> dict[tuple[int, int], dict]:
    result = {}
    for lineage, arm in arms_by_lineage.items():
        for row in arm["suites"][suite]["episodes"]:
            key = (lineage, int(row["seed"]))
            if key in result:
                raise ValueError(f"duplicate lineage/scenario episode key: {key}")
            result[key] = row
    return result


def _metric_value(row: dict, field: str) -> float:
    value = row[field]
    return float(bool(value)) if isinstance(value, bool) else float(value)


def _two_way_cluster_ci(delta: np.ndarray, samples: int, seed: int) -> list[float]:
    """Pigeonhole bootstrap resampling training lineages and scenario seeds independently."""
    n_lineages, n_scenarios = delta.shape
    rng = np.random.default_rng(seed)
    lineage_idx = rng.integers(0, n_lineages, size=(samples, n_lineages))
    scenario_idx = rng.integers(0, n_scenarios, size=(samples, n_scenarios))
    boot = delta[lineage_idx[:, :, None], scenario_idx[:, None, :]].mean(axis=(1, 2))
    low, high = np.quantile(boot, [0.025, 0.975])
    return [float(low), float(high)]


def _suite_summary(episodes: list[dict]) -> dict:
    def mean(key: str) -> float:
        return float(np.mean([float(row[key]) for row in episodes]))
    return {
        "episodes": len(episodes),
        "unique_scenarios": len({int(row["seed"]) for row in episodes}),
        "success": int(sum(bool(row["success"]) for row in episodes)),
        "collision": int(sum(bool(row["collision"]) for row in episodes)),
        "offroad": int(sum(bool(row["out_of_road"]) for row in episodes)),
        "success_rate": mean("success"),
        "collision_rate": mean("collision"),
        "offroad_rate": mean("out_of_road"),
        "mean_route_completion": mean("route_completion"),
        "mean_avg_speed_mps": mean("avg_speed_mps"),
        "mean_stall_time_fraction": mean("stall_time_fraction"),
        "mean_jerk_rms_mps3": mean("jerk_rms_mps3"),
        "mean_episode_inference_p95_ms": mean("inference_p95_ms"),
    }


def analyze_family(
    name: str,
    matrices: dict[int, dict],
    methods: tuple[str, ...],
    family: str,
    bootstrap_samples: int = 5000,
    bootstrap_seed: int = 20261129,
) -> dict:
    if not matrices:
        raise ValueError(f"{name}: no budget matrices supplied")
    budgets = sorted(int(b) for b in matrices)
    indexed = {
        budget: validate_matrix(matrices[budget], budget, family, methods)
        for budget in budgets
    }
    results = {}
    comparisons = []

    for method_index, method in enumerate(methods):
        results[method] = {}
        suite_indices = {}
        for budget in budgets:
            results[method][str(budget)] = {}
            suite_indices[budget] = {}
            for suite in SUITES:
                episode_map = _episode_index(indexed[budget][method], suite)
                lineages = sorted({key[0] for key in episode_map})
                scenarios = sorted({key[1] for key in episode_map})
                if lineages != list(LINEAGES) or len(scenarios) != SUITES[suite]:
                    raise ValueError(f"{name}/{method}/{budget}/{suite}: unexpected lineage/scenario roster")
                if len(episode_map) != len(LINEAGES) * SUITES[suite]:
                    raise ValueError(f"{name}/{method}/{budget}/{suite}: incomplete paired matrix")
                suite_indices[budget][suite] = (episode_map, lineages, scenarios)
                episodes = [episode_map[(lineage, scenario)] for lineage in lineages for scenario in scenarios]
                summary = _suite_summary(episodes)
                summary["lineage_successes"] = {
                    str(lineage): int(sum(
                        bool(episode_map[(lineage, scenario)]["success"]) for scenario in scenarios
                    ))
                    for lineage in lineages
                }
                results[method][str(budget)][suite] = summary

        # Pair every available budget rung on exactly the same lineage x scenario cells.
        for old_index, old_budget in enumerate(budgets):
            for new_budget in budgets[old_index + 1:]:
                for suite in SUITES:
                    old_map, lineages, scenarios = suite_indices[old_budget][suite]
                    new_map, new_lineages, new_scenarios = suite_indices[new_budget][suite]
                    if lineages != new_lineages or scenarios != new_scenarios:
                        raise ValueError(
                            f"{name}/{method}: scenario/lineage roster differs between "
                            f"{old_budget} and {new_budget} in {suite}"
                        )
                    for metric_index, (metric, (field, scale, unit)) in enumerate(METRICS.items()):
                        delta = np.asarray([
                            [
                                _metric_value(new_map[(lineage, scenario)], field)
                                - _metric_value(old_map[(lineage, scenario)], field)
                                for scenario in scenarios
                            ]
                            for lineage in lineages
                        ], dtype=float)
                        ci = _two_way_cluster_ci(
                            delta, bootstrap_samples,
                            bootstrap_seed + method_index * 10000 + old_budget + new_budget + metric_index
                            + (0 if suite == "capability" else 5000),
                        )
                        comparisons.append({
                            "method": method,
                            "suite": suite,
                            "from_budget": old_budget,
                            "to_budget": new_budget,
                            "metric": metric,
                            "delta": float(delta.mean() * scale),
                            "ci95": [float(ci[0] * scale), float(ci[1] * scale)],
                            "unit": unit,
                            "training_lineage_deltas": {
                                str(lineage): float(delta[i].mean() * scale)
                                for i, lineage in enumerate(lineages)
                            },
                            "independent_scenario_clusters": len(scenarios),
                            "training_lineages": len(lineages),
                            "bootstrap": "two-way pigeonhole: resample training lineages and scenario seeds",
                        })

    return {
        "budgets": budgets,
        "methods": list(methods),
        "results": results,
        "paired_comparisons": comparisons,
    }


def build_report(args: argparse.Namespace) -> dict:
    classic = analyze_family(
        "classic_rl",
        {32000: load_matrix(args.classic_32), 100000: load_matrix(args.classic_100),
         200000: load_matrix(args.classic_200)},
        ("ppo", "sac", "td3"), "classic", args.bootstrap_samples, args.bootstrap_seed,
    )
    imitation = analyze_family(
        "imitation",
        {32000: load_matrix(args.imitation_32), 100000: load_matrix(args.imitation_100),
         200000: load_matrix(args.imitation_200)},
        ("bc", "dagger"), "imitation", args.bootstrap_samples, args.bootstrap_seed + 1,
    )
    pid_matrices = {32000: load_matrix(args.pid_32), 100000: load_matrix(args.pid_100)}
    if args.pid_200:
        pid_matrices[200000] = load_matrix(args.pid_200)
    pid = analyze_family(
        "safe_rl_pid", pid_matrices, ("sac_lag", "sac_pid"), "pid",
        args.bootstrap_samples, args.bootstrap_seed + 2,
    )
    egpo_matrices = {32000: load_matrix(args.egpo_32), 100000: load_matrix(args.egpo_100)}
    if args.egpo_200:
        egpo_matrices[200000] = load_matrix(args.egpo_200)
    egpo = analyze_family(
        "egpo_adapted", egpo_matrices, ("egpo_adapted",), "egpo",
        args.bootstrap_samples, args.bootstrap_seed + 3,
    )
    return {
        "schema": "sota_r1_budget_ladder_audit_v1",
        "status": "development_only_not_promoted",
        "development_domain": [64000, 64026],
        "unique_development_scenarios": 27,
        "training_lineages": list(LINEAGES),
        "final_reserved": [65000, 65599],
        "final_accessed": False,
        "families": {
            "classic_rl": classic,
            "imitation": imitation,
            "safe_rl_pid": pid,
            "egpo_adapted": egpo,
        },
        "pending": [
            item for item, present in [
                ("PID-SAC 200k explicit workflow_dispatch", args.pid_200 is not None),
                ("EGPO-adapted 200k explicit workflow_dispatch", args.egpo_200 is not None),
            ] if not present
        ],
        "interpretation_guardrails": [
            "All reported outcomes are from the repeated 27-case development domain, not final generalization.",
            "Three trained lineages are not three additional independent scenario seeds.",
            "Confidence intervals use a two-way pigeonhole bootstrap over training lineages and scenario seeds.",
            "R1 historical reference has different training resources and is not included in the matched budget ladder.",
            "EGPO is an explicit adaptation, not an exact reproduction of the original implementation.",
            "No checkpoint promotion or safety claim is made by this report.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in [
        "classic-32", "classic-100", "classic-200",
        "imitation-32", "imitation-100", "imitation-200",
        "pid-32", "pid-100", "egpo-32", "egpo-100",
    ]:
        parser.add_argument("--" + arg, required=True)
    parser.add_argument("--pid-200")
    parser.add_argument("--egpo-200")
    parser.add_argument("--bootstrap-samples", type=int, default=5000)
    parser.add_argument("--bootstrap-seed", type=int, default=20261129)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    if args.bootstrap_samples < 1000:
        parser.error("--bootstrap-samples must be at least 1000")
    report = build_report(args)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "families": {key: value["budgets"] for key, value in report["families"].items()},
        "pending": report["pending"],
        "final_accessed": report["final_accessed"],
    }, indent=2))


if __name__ == "__main__":
    main()
