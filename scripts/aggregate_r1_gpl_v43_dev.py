"""Aggregate paired R1 v4.3 raw MetaDrive P3 development evaluations."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

import numpy as np

LINEAGES = (101, 202, 303)
ARMS = ("v42", "directional_gate", "brake_tail", "combined")
SUITES = ("capability", "interaction")
SEEDS = tuple(range(66000, 66027))
CAPABILITY_SEEDS = tuple(range(66000, 66015))
INTERACTION_SEEDS = tuple(range(66015, 66027))
METRICS = (
    "success", "collision", "out_of_road", "catastrophic",
    "truncated", "route_completion", "avg_speed_mps",
    "lane_abs_error_m", "jerk_mean_abs_mps3", "stall_time_fraction",
    "forward_progress_mps",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_training_summary(path: Path):
    summary = json.loads(path.read_text(encoding="utf-8"))
    require(summary.get("schema") == "r1_gpl_v43_matched_training_aggregate_v1", "wrong training summary schema")
    require(summary.get("status") == "all_candidates_trained_not_promoted" and summary.get("candidate_count") == 9,
            "training summary is incomplete or promoted")
    require(summary.get("final_accessed") is False and summary.get("promoted") is False,
            "training summary violates final/promotion boundary")
    hashes = {(int(row["lineage"]), row["variant"]): row["model_sha256"]
              for row in summary["candidate_roster"]}
    require(len(hashes) == 9, "training summary candidate roster incomplete")
    return summary, hashes


def load_reports(root: Path, expected_hashes):
    reports = {}
    discovered = {}
    for path in root.rglob("suite_report.json"):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if report.get("schema") == "r1_gpl_v43_dev_suite_v1":
            key = (int(report.get("lineage", -1)), report.get("arm"), report.get("suite"))
            require(key not in discovered, f"duplicate evaluation receipt: {key}")
            discovered[key] = (path, report)
    require(len(discovered) == len(LINEAGES) * len(ARMS) * len(SUITES),
            f"expected 24 evaluation receipts, found {len(discovered)}")
    for lineage in LINEAGES:
        for arm in ARMS:
            for suite in SUITES:
                key = (lineage, arm, suite)
                require(key in discovered, f"missing evaluation receipt: {key}")
                path, report = discovered[key]
                require(report.get("schema") == "r1_gpl_v43_dev_suite_v1", "wrong evaluation schema")
                require(report.get("status") == "development_evaluation_complete_not_promoted",
                        "wrong evaluation status")
                require(report.get("lineage") == lineage and report.get("arm") == arm
                        and report.get("suite") == suite, "evaluation identity mismatch")
                require(report.get("cohort_id") == "R1-GPL-v43-P3-DEV-66000-66026", "wrong P3 cohort")
                expected = CAPABILITY_SEEDS if suite == "capability" else INTERACTION_SEEDS
                require(tuple(report.get("seed_roster", ())) == expected, "evaluation roster mismatch")
                require(report.get("runtime_safety_supervisor") is False and report.get("route_assist") is False,
                        "runtime assistance leaked into raw evaluation")
                require(report.get("teacher_calls") == 0, "teacher call occurred during evaluation")
                require(report.get("validation_accessed") is False and report.get("release_accessed") is False
                        and report.get("final_accessed") is False, "forbidden evaluation domain accessed")
                require(report.get("promoted") is False, "candidate marked as promoted")
                if arm != "v42":
                    require(report.get("longitudinal_adapter_sha256") == expected_hashes[(lineage, arm)],
                            "evaluated candidate checkpoint differs from frozen training receipt")
                rows = report["episodes"]
                require(len(rows) == len(expected), "wrong episode count")
                require(tuple(sorted(row["seed"] for row in rows)) == expected, "episode seed roster mismatch")
                reports[(lineage, arm, suite)] = report
    return reports


def episode_map(report):
    rows = {int(row["seed"]): row for row in report["episodes"]}
    if len(rows) != len(report["episodes"]):
        raise ValueError("duplicate episode seed")
    return rows


def value(row, metric):
    if metric == "catastrophic":
        return float(bool(row["collision"]) or bool(row["out_of_road"]))
    v = row[metric]
    if isinstance(v, bool):
        return float(v)
    return float(v)


def two_way_bootstrap_ci(matrix: np.ndarray, *, seed: int = 73021, samples: int = 5000):
    """Two-way paired bootstrap resampling training lineages and scenario seeds."""
    if matrix.ndim != 2 or matrix.shape[0] != len(LINEAGES) or matrix.shape[1] < 2:
        raise ValueError("bootstrap matrix must be 3 lineages x >=2 scenario seeds")
    rng = np.random.default_rng(seed)
    lineages = rng.integers(0, matrix.shape[0], size=(samples, matrix.shape[0]))
    scenarios = rng.integers(0, matrix.shape[1], size=(samples, matrix.shape[1]))
    estimates = np.empty(samples, dtype=np.float64)
    for i in range(samples):
        estimates[i] = matrix[np.ix_(lineages[i], scenarios[i])].mean()
    return [float(np.quantile(estimates, .025)), float(np.quantile(estimates, .975))]


def suite_summary(reports, arm, suite):
    episodes = [row for lineage in LINEAGES for row in reports[(lineage, arm, suite)]["episodes"]]
    n = len(episodes)
    return {
        "episodes": n,
        "successes": int(sum(bool(x["success"]) for x in episodes)),
        "success_rate": float(np.mean([bool(x["success"]) for x in episodes])),
        "collisions": int(sum(bool(x["collision"]) for x in episodes)),
        "collision_rate": float(np.mean([bool(x["collision"]) for x in episodes])),
        "offroad": int(sum(bool(x["out_of_road"]) for x in episodes)),
        "offroad_rate": float(np.mean([bool(x["out_of_road"]) for x in episodes])),
        "catastrophic": int(sum(bool(x["collision"]) or bool(x["out_of_road"]) for x in episodes)),
        "catastrophic_rate": float(np.mean([bool(x["collision"]) or bool(x["out_of_road"]) for x in episodes])),
        "timeouts": int(sum(bool(x["truncated"]) for x in episodes)),
        "mean_route_completion": float(np.mean([x["route_completion"] for x in episodes])),
        "mean_speed_mps": float(np.mean([x["avg_speed_mps"] for x in episodes])),
        "mean_lane_abs_error_m": float(np.mean([x["lane_abs_error_m"] for x in episodes])),
        "mean_jerk_abs_mps3": float(np.mean([x["jerk_mean_abs_mps3"] for x in episodes])),
        "mean_stall_time_fraction": float(np.mean([x["stall_time_fraction"] for x in episodes])),
    }


def paired_contrast(reports, arm, suite):
    seeds = CAPABILITY_SEEDS if suite == "capability" else INTERACTION_SEEDS
    transition = {
        "failure_to_success": 0, "success_to_failure": 0,
        "catastrophic_resolved": 0, "catastrophic_introduced": 0,
        "collision_resolved": 0, "collision_introduced": 0,
        "offroad_resolved": 0, "offroad_introduced": 0,
    }
    paired = []
    for lineage in LINEAGES:
        baseline = episode_map(reports[(lineage, "v42", suite)])
        candidate = episode_map(reports[(lineage, arm, suite)])
        for seed in seeds:
            b, c = baseline[seed], candidate[seed]
            bc = bool(b["collision"]) or bool(b["out_of_road"])
            cc = bool(c["collision"]) or bool(c["out_of_road"])
            transition["failure_to_success"] += int(not b["success"] and c["success"])
            transition["success_to_failure"] += int(b["success"] and not c["success"])
            transition["catastrophic_resolved"] += int(bc and not cc)
            transition["catastrophic_introduced"] += int(not bc and cc)
            transition["collision_resolved"] += int(bool(b["collision"]) and not bool(c["collision"]))
            transition["collision_introduced"] += int(not bool(b["collision"]) and bool(c["collision"]))
            transition["offroad_resolved"] += int(bool(b["out_of_road"]) and not bool(c["out_of_road"]))
            transition["offroad_introduced"] += int(not bool(b["out_of_road"]) and bool(c["out_of_road"]))
            paired.append({
                "lineage": lineage, "seed": seed,
                "baseline_success": bool(b["success"]), "candidate_success": bool(c["success"]),
                "baseline_catastrophic": bc, "candidate_catastrophic": cc,
                "success_delta": float(c["success"]) - float(b["success"]),
                "catastrophic_delta": float(cc) - float(bc),
                "completion_delta": float(c["route_completion"]) - float(b["route_completion"]),
                "speed_delta_mps": float(c["avg_speed_mps"]) - float(b["avg_speed_mps"]),
            })
    n = len(seeds)
    matrices = {}
    for metric in ("success", "catastrophic", "route_completion", "avg_speed_mps",
                   "collision", "out_of_road", "lane_abs_error_m", "jerk_mean_abs_mps3"):
        delta = np.empty((len(LINEAGES), n), dtype=np.float64)
        for i, lineage in enumerate(LINEAGES):
            b = episode_map(reports[(lineage, "v42", suite)])
            c = episode_map(reports[(lineage, arm, suite)])
            for j, seed in enumerate(seeds):
                delta[i, j] = value(c[seed], metric) - value(b[seed], metric)
        matrices[metric] = {
            "mean_delta": float(delta.mean()),
            "two_way_bootstrap_ci95": two_way_bootstrap_ci(delta),
        }
    return {"transitions": transition, "paired_deltas": matrices, "paired_episodes": paired}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--training-summary", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    training_summary, expected_hashes = load_training_summary(args.training_summary)
    reports = load_reports(args.input_root, expected_hashes)
    summaries = {arm: {suite: suite_summary(reports, arm, suite) for suite in SUITES}
                 for arm in ARMS}
    contrasts = {}
    gates = {}
    for arm in ARMS:
        if arm == "v42":
            continue
        contrasts[arm] = {suite: paired_contrast(reports, arm, suite) for suite in SUITES}
        base_cap, cand_cap = summaries["v42"]["capability"], summaries[arm]["capability"]
        base_int, cand_int = summaries["v42"]["interaction"], summaries[arm]["interaction"]
        completion_ratio = cand_cap["mean_route_completion"] / max(base_cap["mean_route_completion"], 1e-9)
        speed_ratio = cand_cap["mean_speed_mps"] / max(base_cap["mean_speed_mps"], 1e-9)
        interaction_completion_ratio = cand_int["mean_route_completion"] / max(base_int["mean_route_completion"], 1e-9)
        interaction_speed_ratio = cand_int["mean_speed_mps"] / max(base_int["mean_speed_mps"], 1e-9)
        jerk_ratio = cand_cap["mean_jerk_abs_mps3"] / max(base_cap["mean_jerk_abs_mps3"], 1e-9)
        lane_error_ratio = cand_cap["mean_lane_abs_error_m"] / max(base_cap["mean_lane_abs_error_m"], 1e-9)
        gates[arm] = {
            "interaction_catastrophic_reduced": cand_int["catastrophic"] < base_int["catastrophic"],
            "capability_catastrophic_nonincrease": cand_cap["catastrophic"] <= base_cap["catastrophic"],
            "capability_route_completion_within_5pct": completion_ratio >= .95,
            "capability_speed_within_5pct": speed_ratio >= .95,
            "interaction_route_completion_within_5pct": interaction_completion_ratio >= .95,
            "interaction_speed_within_5pct": interaction_speed_ratio >= .95,
            "capability_jerk_within_5pct": jerk_ratio <= 1.05,
            "capability_lane_error_within_5pct": lane_error_ratio <= 1.05,
            "provisional_development_gate_pass": bool(
                cand_int["catastrophic"] < base_int["catastrophic"]
                and cand_cap["catastrophic"] <= base_cap["catastrophic"]
                and completion_ratio >= .95 and speed_ratio >= .95
                and interaction_completion_ratio >= .95 and interaction_speed_ratio >= .95
                and jerk_ratio <= 1.05 and lane_error_ratio <= 1.05),
            "promotion": "not_authorized",
        }
    output = {
        "schema": "r1_gpl_v43_p3_dev_aggregate_v1",
        "status": "paired_development_evaluation_complete_no_promotion",
        "cohort_id": "R1-GPL-v43-P3-DEV-66000-66026",
        "lineages": list(LINEAGES),
        "unique_scenarios": list(SEEDS),
        "episodes_per_arm": len(LINEAGES) * len(SEEDS),
        "suite_episode_counts_per_arm": {"capability": len(LINEAGES)*len(CAPABILITY_SEEDS),
                                         "interaction": len(LINEAGES)*len(INTERACTION_SEEDS)},
        "raw_evaluation": True,
        "runtime_safety_supervisor": False,
        "route_assist": False,
        "teacher_calls": 0,
        "summaries": summaries,
        "paired_contrasts_vs_frozen_v42": contrasts,
        "provisional_gates": gates,
        "uncertainty": "Two-way paired bootstrap resamples the three training lineages and the 15/12 scenario seeds; it does not estimate uncertainty across new training runs or establish real-world safety.",
        "validation_accessed": False,
        "release_accessed": False,
        "final_accessed": False,
        "promoted": False,
        "training_summary_candidate_count": training_summary["candidate_count"],
        "training_summary_status": training_summary["status"],
        "final_reserve_65000_65599_remains_sealed": True,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps({k: output[k] for k in ("status", "summaries", "provisional_gates")}, indent=2))


if __name__ == "__main__":
    main()
