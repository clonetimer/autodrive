"""Aggregate paired R1 v4.3 raw MetaDrive P3 development evaluations."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path

import numpy as np

LINEAGES = (101, 202, 303)
ARMS = ("v42", "directional_gate", "brake_tail", "combined")
SUITES = ("capability", "interaction")
SEEDS = tuple(range(66000, 66027))
CAPABILITY_SEEDS = tuple(range(66000, 66015))
INTERACTION_SEEDS = tuple(range(66015, 66027))
FROZEN_ANCHORS = {
    101: ("850444afba94419a6554ec0a211318f36672f88cc5be5b523c0df8a27666128d",
          "d181eda144b0c0831b6887a5ff2f42f09b0e10bb99acc12805a99282c09b8bf0",
          "4b1db33b831b4840c9f5ce7e63adc1915da08568b12698de67112aa8e7985422"),
    202: ("300ece1c618faf4807314969454fc729dacd2c30e150e2a4055a74a9542ef6df",
          "6d778c6414efae34fe6442a2bd351a24f7ee4e33721e0e9f994c1058741d7e2f",
          "74ebb6157f89f4467745587429e3e4d75351b158108139677274df90accf1555"),
    303: ("85ea04e7d59678deec597eb7221f53063953d2acb5441b6b19971f57c1081204",
          "e026475886450b3a409646873907c6b9beff9017e50ee44e027711000baa8c35",
          "58862f526b5bf94f034abbe50bc1a383704e30bc19a379ef495fdf43ee4f7c39"),
}
PROFILES = {
    "capability": (
        ("curve_tracking", "SCS", .10, 10.0, 650),
        ("ramp_merge", "SrS", .08, 9.0, 750),
        ("bottleneck_yield", "SyS", .10, 9.0, 700),
        ("intersection_yield", "SXT", .04, 8.0, 700),
        ("dense_progress", "SSS", .20, 10.0, 700),
    ),
    "interaction": (
        ("ramp_merge_stress", "SrS", .14, 9.0, 800),
        ("bottleneck_stress", "SyS", .17, 9.0, 800),
        ("intersection_stress", "SXT", .08, 8.5, 800),
        ("dense_progress_stress", "SSS", .28, 10.0, 800),
    ),
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def valid_sha(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def check_stage_receipts(path, report, suite):
    folder = path.parent
    manifest = read(folder / "evaluation_manifest.json")
    require(manifest.get("schema") == "r1_gpl_v43_dev_manifest_v1"
            and manifest.get("suite_report_sha256") == digest(path), "suite report hash mismatch")
    for key in ("lineage", "arm", "suite", "cohort_id", "seed_roster",
                "longitudinal_adapter_sha256", "environment_interactions",
                "runtime_safety_supervisor", "route_assist", "teacher_calls", "final_accessed"):
        require(manifest.get(key) == report[key], f"suite manifest mismatch: {key}")
    seeds = CAPABILITY_SEEDS if suite == "capability" else INTERACTION_SEEDS
    expected_specs = [dict(name=name, metadrive_map=road, traffic_density=density,
                           target_speed=speed, max_steps=steps, seeds=list(seeds[i*3:i*3+3]))
                      for i, (name, road, density, speed, steps) in enumerate(PROFILES[suite])]
    require([s["spec"] for s in report["stages"]] == expected_specs,
            "registered stage roster changed")
    episodes, steps, failure_count = [], 0, 0
    for spec in expected_specs:
        stage = folder / spec["name"]
        request = read(stage / "stage_request.json")
        ev = read(stage / "evaluation.json")
        complete = read(stage / "evaluation.complete.json")
        failures = read(stage / "failure_traces.json")
        require(request.get("schema") == "r1_gpl_v43_dev_stage_request_v1" and request["spec"] == spec,
                "stage request mismatch")
        for key in ("lineage", "arm", "suite", "base_model_sha256", "curve_adapter_sha256",
                    "longitudinal_adapter_sha256", "runtime_safety_supervisor", "route_assist", "teacher_calls"):
            require(request.get(key) == report[key], f"stage request mismatch: {key}")
        env = ev["env_config"]
        require(ev["backend"] == "metadrive" and ev["observation"] == "state"
                and ev["seeds"] == spec["seeds"] and env["dataset"] is None
                and env["route_assist"] is False and env["safety_supervisor"] is False
                and env["state_schema_version"] == 4 and env["neighbors"] == 6
                and env["num_agents"] == 1, "stage is not raw state-v4 MetaDrive")
        for field, sf in (("metadrive_map","metadrive_map"), ("metadrive_traffic_density","traffic_density"),
                          ("target_speed","target_speed"), ("max_steps","max_steps")):
            require(env[field] == spec[sf], f"environment changed: {field}")
        rows = ev["episodes"]
        require(len(rows) == 3 and sorted(e["seed"] for e in rows) == spec["seeds"]
                and all(e["agent"] == "agent0" for e in rows), "stage episode roster mismatch")
        require(complete["status"] == "complete" and complete["episodes"] == 3
                and complete["world_steps"] == ev["world_steps"] == sum(e["steps"] for e in rows),
                "stage commit marker / world steps mismatch")
        for e in rows:
            require(all(type(e[k]) is bool for k in ("success","collision","out_of_road","truncated"))
                    and not (e["success"] and (e["collision"] or e["out_of_road"]))
                    and type(e["steps"]) is int and e["steps"] > 0
                    and e["safety_interventions"] == 0 and e["route_assist_interventions"] == 0,
                    "invalid episode or runtime assist")
            require(all(math.isfinite(float(e[k])) for k in
                        ("route_completion","avg_speed_mps","lane_abs_error_m","jerk_mean_abs_mps3",
                         "stall_time_fraction","forward_progress_mps")), "nonfinite episode metric")
        by_seed = {(f["seed"],f["agent"]): f for f in failures}
        expected_failures = {(e["seed"], e["agent"]) for e in rows if not e["success"]}
        require(len(by_seed) == len(failures) == ev["failure_count"] and set(by_seed) == expected_failures,
                "failure-tail roster mismatch")
        for e in rows:
            if not e["success"]:
                f = by_seed[(e["seed"],e["agent"])]
                require(f["backend"] == "metadrive" and bool(f["trace"]) and
                        all(f[k] == e[k] for k in ("collision","out_of_road","truncated")),
                        "invalid failure evidence")
        steps += ev["world_steps"]
        failure_count += len(failures)
        episodes.extend(dict(e, suite_stage=spec["name"], metadrive_map=spec["metadrive_map"],
                             traffic_density=spec["traffic_density"]) for e in rows)
    require(episodes == report["episodes"] and steps == report["environment_interactions"],
            "suite episode/step receipt disagrees with stage receipts")
    return failure_count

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
    # The immutable training-summary v1 schema uses promotion="none", not promoted=false.
    require(summary.get("promotion") == "none"
            and ("promoted" not in summary or summary["promoted"] is False)
            and all(summary.get(key) is False for key in
                    ("new_development_cohort_accessed", "validation_accessed", "release_accessed", "final_accessed")),
            "training summary violates final/promotion boundary")
    rows = summary["candidate_roster"]
    expected = {(lineage, arm) for lineage in LINEAGES for arm in ARMS if arm != "v42"}
    hashes = {(int(row["lineage"]), row["variant"]): row["model_sha256"] for row in rows}
    require(len(rows) == len(hashes) == 9 and set(hashes) == expected,
            "training summary candidate roster incomplete or duplicated")
    require(set(summary["lineages"]) == {str(s) for s in LINEAGES}, "training lineage roster mismatch")
    for row in rows:
        ledger = summary["lineages"][str(row["lineage"])]
        require(row.get("promoted") is False and valid_sha(row["model_sha256"])
                and valid_sha(row["dataset_sha256"])
                and row["dataset_sha256"] == ledger["source_dataset_sha256"]
                and row["optimizer_updates"] == ledger["optimizer_updates_per_variant"] > 0
                and row["sample_exposures"] == ledger["sample_exposures_per_variant"] > 0
                and ledger["teacher_calls_per_variant"] == ledger["new_environment_interactions_per_variant"] == 0,
                "candidate resource or promotion receipt mismatch")
    return summary, hashes


def load_reports(root: Path, expected_hashes):
    reports = {}
    discovered = {}
    runtime_locks = set()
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
                base_hash, curve_hash, frozen_gpl = FROZEN_ANCHORS[lineage]
                require(report["base_model_sha256"] == base_hash and report["curve_adapter_sha256"] == curve_hash,
                        "frozen PPO/curve anchor mismatch")
                expected_gpl = frozen_gpl if arm == "v42" else expected_hashes[(lineage, arm)]
                require(report["longitudinal_adapter_sha256"] == expected_gpl,
                        "evaluated GPL checkpoint differs from frozen receipt")
                expected_format = "r1_directional_gpl_v43" if arm in ("directional_gate","combined") else "gated_longitudinal_temporal_adapter_v42"
                require(report["longitudinal_format"] == expected_format, "wrong GPL artifact format")
                check_stage_receipts(path, report, suite)
                lock = path.parents[4] / "reports/runtime/pip-freeze.txt"
                require(lock.is_file(), "runtime dependency lock missing")
                runtime_locks.add(digest(lock))
                rows = report["episodes"]
                require(len(rows) == len(expected), "wrong episode count")
                require(tuple(sorted(row["seed"] for row in rows)) == expected, "episode seed roster mismatch")
                reports[(lineage, arm, suite)] = report
    require(len(runtime_locks) == 1, "evaluation runtime dependency locks disagree")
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
        "rollouts_total": sum(len(r["episodes"]) for r in reports.values()),
        "world_steps_total": sum(r["environment_interactions"] for r in reports.values()),
        "audit": {"suite_receipts": len(reports), "stage_receipts": sum(len(r["stages"]) for r in reports.values()),
                  "exact_frozen_anchors": True, "stage_and_manifest_verified": True, "common_runtime_lock": True},
        "suite_episode_counts_per_arm": {"capability": len(LINEAGES)*len(CAPABILITY_SEEDS),
                                         "interaction": len(LINEAGES)*len(INTERACTION_SEEDS)},
        "raw_evaluation": True,
        "runtime_safety_supervisor": False,
        "route_assist": False,
        "teacher_calls": 0,
        "summaries": summaries,
        "per_lineage": {str(l): {a: {s: {"episodes": len(reports[l,a,s]["episodes"]),
                         "success": sum(e["success"] for e in reports[l,a,s]["episodes"]),
                         "catastrophic": sum(e["collision"] or e["out_of_road"] for e in reports[l,a,s]["episodes"])}
                         for s in SUITES} for a in ARMS} for l in LINEAGES},
        "failure_roster": [{"lineage": l, "arm": a, "suite": s, "seed": e["seed"], "stage": e["suite_stage"],
                            "collision": e["collision"], "out_of_road": e["out_of_road"], "truncated": e["truncated"]}
                           for (l,a,s),r in reports.items() for e in r["episodes"] if not e["success"]],
        "paired_contrasts_vs_frozen_v42": contrasts,
        "provisional_gates": gates,
        "uncertainty": "Two-way paired bootstrap resamples the three training lineages and the 15/12 scenario seeds; it does not estimate uncertainty across new training runs or establish real-world safety.",
        "validation_accessed": False,
        "release_accessed": False,
        "final_accessed": False,
        "promoted": False,
        "claim_boundary": "Provisional development screen only. Treatments share extra optimization and a modified common gated-imitation objective; without an equal-continuation control their mechanism-specific contribution cannot be isolated. One paired collision resolution is not confirmation.",
        "training_summary_candidate_count": training_summary["candidate_count"],
        "training_summary_status": training_summary["status"],
        "final_reserve_65000_65599_remains_sealed": True,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps({k: output[k] for k in ("status", "summaries", "provisional_gates")}, indent=2))


if __name__ == "__main__":
    main()
