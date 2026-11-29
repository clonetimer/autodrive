from __future__ import annotations

import pytest

from scripts.summarize_r1_full_pipeline import summarize_reports


def make_report(lineage: int):
    suites = {}
    paired = {}
    for suite, count, start, stages in (
        ("capability", 15, 57000, ("curve_tracking", "ramp_merge", "bottleneck_yield",
                                    "intersection_yield", "dense_progress")),
        ("interaction", 12, 57050, ("ramp_merge_stress", "bottleneck_stress",
                                     "intersection_stress", "dense_progress_stress")),
    ):
        episodes, deltas = [], []
        for i in range(count):
            seed = start + i
            stage = stages[i // 3]
            success = (i + lineage // 101) % 3 == 0
            baseline_success = (i + lineage // 101 + 1) % 3 == 0
            collision = i % 7 == 0
            offroad = i % 11 == 0
            episodes.append({
                "suite_stage": stage, "seed": seed, "success": success,
                "collision": collision, "out_of_road": offroad,
                "route_completion": .5 + i / 100,
                "avg_speed_mps": 4.0 + i / 10,
                "lane_abs_error_m": .2 + i / 1000,
                "jerk_rms_mps3": 1.5 + i / 100,
            })
            deltas.append({
                "suite_stage": stage, "seed": seed,
                "baseline_success": baseline_success,
                "candidate_success": success,
                "success_delta": int(success) - int(baseline_success),
                "baseline_catastrophic": False, "candidate_catastrophic": collision or offroad,
                "catastrophic_delta": int(collision or offroad),
                "route_completion_delta": .01,
                "avg_speed_mps_delta": -.1,
                "lane_abs_error_m_delta": .0,
            })
        suites[suite] = {"episodes": episodes}
        paired[suite] = {
            "failure_to_success": sum(not x["baseline_success"] and x["candidate_success"] for x in deltas),
            "success_to_failure": sum(x["baseline_success"] and not x["candidate_success"] for x in deltas),
            "catastrophic_resolved": 0, "catastrophic_introduced": sum(x["candidate_catastrophic"] for x in deltas),
            "scenario_deltas": deltas,
        }
    ledger = {
        "status": "complete", "missing_optimizer_counters": [],
        "stages": {"gpl_mixed_dagger": {"world_steps": 1000}},
        "totals": {
            "world_steps": 50000, "unique_stage_transitions": 50000,
            "teacher_label_steps": 40000, "supervisor_decision_steps": 30000,
            "optimizer_updates": 2000, "optimizer_sample_exposures": 1000000,
        },
    }
    return {
        "schema": "r1_full_pipeline_v1", "status": "development_evaluated_not_promoted",
        "lineage": lineage, "mode": "mixed", "budget": 300,
        "validation_accessed": False, "release_accessed": False, "final_accessed": False,
        "training_transitions": 1000, "total_world_steps": 50000,
        "resource_ledger": ledger, "suites": suites, "paired_to_raw_curve": paired,
        "hashes": {"ppo": str(lineage), "base": str(lineage), "lateral": str(lineage), "longitudinal": str(lineage)},
    }


def test_summarizes_three_lineage_r1_full_pipeline_and_paired_gpl_effect():
    reports = [make_report(x) for x in (101, 202, 303)]
    result = summarize_reports(reports, bootstrap_samples=1000, bootstrap_seed=7)
    assert result["status"] == "development_matrix_complete_not_promoted"
    assert result["unique_development_scenarios"] == 27
    assert result["aggregate"]["capability"]["episodes"] == 45
    assert result["aggregate"]["interaction"]["episodes"] == 36
    assert result["resource_totals"]["world_steps"] == 150000
    assert result["resource_totals"]["teacher_label_steps"] == 120000
    assert len(result["paired_to_raw_curve"]["interaction"]["success_rate_delta_ci95_pp"]) == 2


def test_rejects_holdout_access_or_missing_optimizer_receipt():
    reports = [make_report(x) for x in (101, 202, 303)]
    reports[0]["final_accessed"] = True
    with pytest.raises(ValueError, match="access flag"):
        summarize_reports(reports, bootstrap_samples=1000)


def test_rejects_different_scenario_roster_between_lineages():
    reports = [make_report(x) for x in (101, 202, 303)]
    reports[2]["suites"]["interaction"]["episodes"][0]["seed"] += 1
    with pytest.raises(ValueError, match="scenario roster"):
        summarize_reports(reports, bootstrap_samples=1000)
