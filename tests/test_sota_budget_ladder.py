from __future__ import annotations

import pytest

from scripts.analyze_sota_budget_ladder import analyze_family, validate_matrix


def make_matrix(methods, budget, family="classic", scenario_offset=0):
    arms = []
    for method in methods:
        for lineage in (101, 202, 303):
            suites = {}
            for suite, count, start in (
                ("capability", 15, 64000),
                ("interaction", 12, 64015),
            ):
                episodes = []
                for i in range(count):
                    scenario = start + scenario_offset + i
                    episodes.append({
                        "seed": scenario,
                        "success": bool((i + lineage // 101 + budget // 100000) % 3 == 0),
                        "collision": bool(i % 7 == 0),
                        "out_of_road": bool(i % 11 == 0),
                        "route_completion": 0.5 + 0.001 * budget / 1000 + i / 1000,
                        "avg_speed_mps": 4.0 + i / 10,
                        "stall_time_fraction": 0.1 + i / 1000,
                        "jerk_rms_mps3": 2.0 + i / 100,
                        "inference_p95_ms": 0.2 + i / 1000,
                    })
                suites[suite] = {"episodes": episodes}
            arm = {
                "method": method,
                "seed": lineage,
                "actual_training_steps": budget,
                "suites": suites,
                "final_accessed": False,
                "r1_holdout_accessed": False,
            }
            if family == "imitation":
                arm.update(new_teacher_calls=budget, training_labels=budget)
            if family == "egpo":
                arm["teacher_calls"] = budget
            arms.append(arm)
    return {
        "status": "development_complete",
        "unique_development_scenarios": 27,
        "final_accessed": False,
        "r1_holdout_accessed": False,
        "arms": arms,
    }


def test_paired_two_way_budget_analysis_has_expected_roster_and_metrics():
    old = make_matrix(("ppo",), 32000)
    new = make_matrix(("ppo",), 100000)
    result = analyze_family(
        "classic_rl", {32000: old, 100000: new}, ("ppo",), "classic",
        bootstrap_samples=1000, bootstrap_seed=7,
    )
    assert result["budgets"] == [32000, 100000]
    summary = result["results"]["ppo"]["100000"]["interaction"]
    assert summary["episodes"] == 36
    assert summary["unique_scenarios"] == 12
    assert set(summary["lineage_successes"]) == {"101", "202", "303"}
    comparisons = result["paired_comparisons"]
    success = next(x for x in comparisons if x["suite"] == "interaction" and x["metric"] == "success_rate")
    assert success["training_lineages"] == 3
    assert success["independent_scenario_clusters"] == 12
    assert success["bootstrap"].startswith("two-way pigeonhole")
    assert len(success["ci95"]) == 2


def test_rejects_final_holdout_access():
    matrix = make_matrix(("sac",), 32000)
    matrix["final_accessed"] = True
    with pytest.raises(ValueError, match="final holdout"):
        validate_matrix(matrix, 32000, "classic", ("sac",))


def test_rejects_wrong_actual_budget():
    matrix = make_matrix(("bc",), 100000, family="imitation")
    with pytest.raises(ValueError, match="actual training steps"):
        validate_matrix(matrix, 200000, "imitation", ("bc",))


def test_rejects_mismatched_scenario_roster_between_budget_rungs():
    old = make_matrix(("dagger",), 32000)
    new = make_matrix(("dagger",), 100000, scenario_offset=1)
    with pytest.raises(ValueError, match="unexpected registered development scenario seeds"):
        analyze_family(
            "imitation", {32000: old, 100000: new}, ("dagger",), "classic",
            bootstrap_samples=1000, bootstrap_seed=9,
        )


def test_imitation_requires_equal_teacher_queries_and_labels():
    matrix = make_matrix(("bc",), 100000, family="imitation")
    matrix["arms"][0]["new_teacher_calls"] = 999
    with pytest.raises(ValueError, match="teacher calls"):
        validate_matrix(matrix, 100000, "imitation", ("bc",))


def test_egpo_corrected_32k_pairs_with_100k():
    method = ("egpo_adapted",)
    old = make_matrix(method, 32000, family="egpo")
    new = make_matrix(method, 100000, family="egpo")
    result = analyze_family("egpo_adapted", {32000: old, 100000: new}, method, "egpo", bootstrap_samples=1000)
    assert result["budgets"] == [32000, 100000]
    assert result["paired_comparisons"]
    old["arms"][0]["teacher_calls"] -= 1
    with pytest.raises(ValueError, match="teacher calls"):
        validate_matrix(old, 32000, "egpo", method)


def test_rejects_entire_consistently_shifted_matrix():
    matrix = make_matrix(("ppo",), 32000, scenario_offset=10000)
    with pytest.raises(ValueError, match="unexpected registered development scenario seeds"):
        validate_matrix(matrix, 32000, "classic", ("ppo",))


def test_full_budget_report_has_all_24_combinations_and_no_pending(monkeypatch):
    from argparse import Namespace
    from scripts import analyze_sota_budget_ladder as audit

    families = {
        "classic": (("ppo", "sac", "td3"), "classic"),
        "imitation": (("bc", "dagger"), "imitation"),
        "pid": (("sac_lag", "sac_pid"), "pid"),
        "egpo": (("egpo_adapted",), "egpo"),
    }
    paths = {}
    args = {}
    for prefix, (methods, family) in families.items():
        for suffix, budget in ((32, 32000), (100, 100000), (200, 200000)):
            key = f"{prefix}_{suffix}"
            args[key] = key
            paths[key] = make_matrix(methods, budget, family=family)
    monkeypatch.setattr(audit, "load_matrix", paths.__getitem__)
    report = audit.build_report(Namespace(**args, bootstrap_samples=1000, bootstrap_seed=7))
    assert report["pending"] == []
    assert report["final_accessed"] is False
    assert sum(len(f["methods"]) * len(f["budgets"]) for f in report["families"].values()) == 24
    for family in report["families"].values():
        assert family["budgets"] == [32000, 100000, 200000]
        assert all(set(rungs) == {"32000", "100000", "200000"} for rungs in family["results"].values())
