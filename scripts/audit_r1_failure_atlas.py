"""Read-only failure atlas of the frozen R1 SOTA development reference.

No simulation, model fitting, or holdout read. A terminal tail is evidence of
observed behavior, not a causal diagnosis or a teacher-labelled training set.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

SOURCE_RUN = 46155325256
FROZEN = {
    101: "4b1db33b831b4840c9f5ce7e63adc1915da08568b12698de67112aa8e7985422",
    202: "74ebb6157f89f4467745587429e3e4d75351b158108139677274df90accf1555",
    303: "58862f526b5bf94f034abbe50bc1a383704e30bc19a379ef495fdf43ee4f7c39",
}
ARCHIVES = {
    101: (15266653837, "bedc1e5209fdeda52cf15b5b5829d2e42fe3c3a6c8d9373077098f6363099225"),
    202: (15268040460, "1c95a4f9efac675c911017dfd6d04f442466460c8e59eb65c6a181bc07d19a5f"),
    303: (15267263603, "7fa950e9b6949d492ed671dda579d66404e0a40d38ef84573ac1017d1df08ab1"),
}
STAGES = {
    "capability": ("curve_tracking", "ramp_merge", "bottleneck_yield", "intersection_yield", "dense_progress"),
    "interaction": ("ramp_merge_stress", "bottleneck_stress", "intersection_stress", "dense_progress_stress"),
}
FIELDS = (
    "time", "speed", "lane_offset", "jerk", "route_completion",
    "learned_adapter_visible_neighbors", "learned_adapter_history_frames",
    "learned_adapter_neighbor_attention_mass", "learned_adapter_neighbor_presence",
    "learned_adapter_gate_probability", "learned_adapter_longitudinal_authority",
    "learned_adapter_base_longitudinal", "learned_adapter_applied_longitudinal",
    "learned_adapter_raw_longitudinal_correction", "learned_adapter_longitudinal_correction",
)

def require(ok, message):
    if not ok:
        raise ValueError(message)

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def number(value):
    return type(value) in (float, int) and math.isfinite(value)

def onset(trace, key):
    # If the flag is already true in the first retained sample, onset is
    # left-censored; do not present that first observation as the true onset.
    for i, row in enumerate(trace):
        if row.get(key) is True:
            return {"first_observed_time_s": row.get("time"),
                    "left_censored": i == 0,
                    "previous_sample_observed_false": i > 0 and trace[i-1].get(key) is False}
    return None

def outcome(ep):
    if ep["success"]:
        return "success"
    if ep["collision"] and ep["out_of_road"]:
        return "collision_and_offroad"
    if ep["collision"]:
        return "collision"
    if ep["out_of_road"]:
        return "offroad"
    return "noncatastrophic_failure"

def window_summary(ep, failure, lineage, suite, stage, digest):
    require(all(failure[k] == ep[k] for k in ("seed", "agent", "collision", "out_of_road", "truncated")),
            "failure outcome mismatch")
    require(failure["backend"] == "metadrive", "wrong trace backend")
    trace = failure["trace"]
    require(isinstance(trace, list) and bool(trace), "missing failure tail")
    times = [row.get("time") for row in trace]
    valid_times = all(number(v) for v in times)
    if valid_times:
        require(all(a < b for a, b in zip(times, times[1:])), "nonmonotone trace")
    coverage = {k: sum(number(row.get(k)) for row in trace) for k in FIELDS}
    series = {}
    for key in FIELDS:
        vals = [row[key] for row in trace if number(row.get(key))]
        series[key] = {"min": min(vals), "max": max(vals), "mean": sum(vals)/len(vals)} if vals else None
    delta = [row["learned_adapter_applied_longitudinal"] - row["learned_adapter_base_longitudinal"]
             for row in trace if number(row.get("learned_adapter_applied_longitudinal"))
             and number(row.get("learned_adapter_base_longitudinal"))]
    # Archived raw/effective diagnostics are magnitudes; only applied minus
    # base is a signed action difference. No teacher label exists in raw eval.
    return dict(lineage=lineage, suite=suite, stage=stage, seed=ep["seed"],
                outcome=outcome(ep), episode=ep, failure_trace_sha256=digest,
                tail_samples=len(trace), tail_duration_s=times[-1]-times[0] if valid_times else None,
                collision_onset=onset(trace, "collision"), offroad_onset=onset(trace, "out_of_road"),
                coverage=coverage, window_metrics=series,
                signed_applied_minus_base=dict(min=min(delta), max=max(delta), mean=sum(delta)/len(delta)) if delta else None,
                teacher_correction=None, teacher_disagreement=None, causal_mechanism="unresolved",
                trace=trace)

def audit_stage(directory, receipt, expected, lineage, suite, stage):
    evaluation = directory/"evaluation.json"
    traces = directory/"failure_traces.json"
    require(sha(evaluation) == receipt["evaluation_sha256"] and sha(traces) == receipt["failure_sha256"],
            "stage file digest mismatch")
    request, ev, done, failed = (read(directory/"request.json"), read(evaluation),
                                  read(directory/"evaluation.complete.json"), read(traces))
    cfg = ev["env_config"]
    spec = request["spec"]
    require(request["method"] == "r1" and request["seed"] == lineage
            and request["model_sha256"] == FROZEN[lineage] and spec["name"] == stage
            and spec["seeds"] == expected and ev["seeds"] == expected, "wrong request or seed roster")
    require(ev["backend"] == "metadrive" and ev["observation"] == "state"
            and cfg["route_assist"] is False and cfg["safety_supervisor"] is False
            and not cfg["dataset"] and cfg["state_schema_version"] == 4
            and cfg["metadrive_map"] == spec["metadrive_map"]
            and cfg["metadrive_traffic_density"] == spec["traffic_density"]
            and cfg["target_speed"] == spec["target_speed"] and cfg["max_steps"] == spec["max_steps"],
            "raw simulator configuration mismatch")
    rows = ev["episodes"]
    require(len(rows) == 3 and {r["seed"] for r in rows} == set(expected)
            and done["status"] == "complete" and done["episodes"] == 3
            and sum(r["steps"] for r in rows) == ev["world_steps"] == done["world_steps"],
            "incomplete evaluation")
    require(all(all(type(r[k]) is bool for k in ("success", "collision", "out_of_road", "truncated"))
                and not (r["success"] and (r["collision"] or r["out_of_road"]))
                and r["safety_interventions"] == r["route_assist_interventions"] == 0
                and type(r["steps"]) is int and r["steps"] > 0 for r in rows), "invalid raw episode")
    by_key = {(r["seed"], r["agent"]): r for r in failed}
    expected_failed = {(r["seed"], r["agent"]) for r in rows if not r["success"]}
    require(len(by_key) == len(failed) == ev["failure_count"] and set(by_key) == expected_failed,
            "missing, duplicate or unexpected failure tail")
    failures = [window_summary(r, by_key[r["seed"], r["agent"]], lineage, suite, stage, receipt["failure_sha256"])
                for r in rows if not r["success"]]
    return [dict(r, suite_stage=stage) for r in rows], failures

def audit_arm(root, lineage):
    arm = read(root/"result.json")
    protocol = arm["protocol"]
    require(arm["status"] == "development_comparison_complete" and arm["method"] == "r1"
            and arm["seed"] == lineage and arm["model_sha256"] == FROZEN[lineage]
            and arm["actual_training_steps"] == 0 and arm["budget_matched"] is False
            and arm["final_accessed"] is False and arm["r1_holdout_accessed"] is False
            and protocol["dev_domain"] == [64000, 64026] and protocol["runtime_assists"] is False,
            "wrong or contaminated frozen reference")
    episodes, failures = [], []
    for suite, stages in STAGES.items():
        saved = arm["suites"][suite]
        receipts = {r["stage"]: r for r in saved["receipts"]}
        require(len(receipts) == len(saved["receipts"]) == len(stages) and set(receipts) == set(stages),
                "wrong stage roster")
        offset = 64000 if suite == "capability" else 64015
        group = []
        for i, stage in enumerate(stages):
            seeds = list(range(offset+3*i, offset+3*i+3))
            rows, bad = audit_stage(root/suite/stage, receipts[stage], seeds, lineage, suite, stage)
            group.extend(rows)
            failures.extend(bad)
        require(group == saved["episodes"], "stage episodes disagree with arm receipt")
        episodes.extend(dict(r, suite=suite, lineage=lineage) for r in group)
    return episodes, failures

def build(archive_root):
    episodes, failures = [], []
    for lineage in FROZEN:
        root = archive_root/str(lineage)/"experiments/sota_sb3"
        rows, bad = audit_arm(root, lineage)
        episodes.extend(rows)
        failures.extend(bad)
    require(len(episodes) == 81 and len({(e["lineage"], e["seed"]) for e in episodes}) == 81
            and {e["seed"] for e in episodes} == set(range(64000, 64027)), "wrong development roster")
    counts = {suite: dict(Counter(outcome(r) for r in episodes if r["suite"] == suite)) for suite in STAGES}
    require(counts["capability"] == {"success": 45} and counts["interaction"].get("success") == 33
            and len(failures) == 3, "does not reproduce historical R1 aggregate")
    groups = {}
    for suite, stages in STAGES.items():
        for stage in stages:
            rows = [r for r in episodes if r["suite_stage"] == stage]
            groups[stage] = dict(Counter(outcome(r) for r in rows))
    return dict(schema="r1_development_failure_atlas_v1", source_run=SOURCE_RUN,
                source_archives={str(k): {"artifact_id": v[0], "expected_zip_sha256": v[1]} for k,v in ARCHIVES.items()},
                frozen_model_sha256=FROZEN, unique_development_scenarios=27, rollouts=81,
                counts=counts, by_stage=groups, episodes=episodes, failures=failures,
                final_accessed=False, r1_holdout_accessed=False, training_performed=False,
                claim_boundary="Observed failure windows only. No raw signed residual or teacher labels; no causal inference or candidate promotion.",
                next_gate="Check recurrence on archived R1-scale development cohort separately; obtain teacher shadow labels only on registered development replay if justified.")

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archives", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    result = build(a.archives)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps({"counts": result["counts"], "by_stage": result["by_stage"],
                      "failure_windows": [{k: f[k] for k in ("lineage","suite","stage","seed","outcome","tail_samples","collision_onset","offroad_onset","signed_applied_minus_base","coverage")} for f in result["failures"]],
                      "final_accessed": False}, indent=2, allow_nan=False))

if __name__ == "__main__":
    main()
