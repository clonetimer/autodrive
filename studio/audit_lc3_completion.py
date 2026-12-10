"""Stage B completion gate for the enhanced LC-3 + hazard candidate.

The LC-3-only arm is retained as an explicit negative control. It is not the
candidate under evaluation and must not veto a safe enhanced arm. This is an
exploratory sub-gate, not full Stage-B acceptance or release authorization.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path


def _arm_summary(run, baseline, *, enhanced):
    events = run.get("lc3_transitions") or []
    attempted = [e for e in events if e.get("to") in ("change_left", "change_right")]
    completed = [e for e in events if e.get("reason") == "target_lane_stable_completion"]
    returned = [e for e in events if e.get("reason") == "returned_to_origin_lane"]
    dropped = [e for e in events if e.get("reason") in (
        "target_lane_no_longer_available", "origin_lane_tracking_unavailable",
        "observation_unavailable", "target_gap_screen_failed")]
    timeouts = [e for e in events if e.get("reason") == "maneuver_timeout"]
    safety_regression = (
        run.get("collisions", 0) > baseline.get("collisions", 0)
        or run.get("out_of_road", 0) > baseline.get("out_of_road", 0)
    )
    return {
        "applied_lc3_steps": run.get("applied_lc3_steps", 0),
        "applied_hazard_response_steps": run.get("applied_hazard_response_steps", 0),
        "attempted": len(attempted),
        "stable_completions": len(completed),
        "safe_returns": len(returned),
        "timeouts": len(timeouts),
        "tracking_drops": len(dropped),
        "collisions": run.get("collisions"),
        "out_of_road": run.get("out_of_road"),
        "safety_regression_vs_baseline": safety_regression,
        "transitions": events,
        "role": "enhanced_candidate" if enhanced else "negative_control",
    }


def audit(receipt):
    if receipt.get("schema") != "r1_studio_lc3_pre_step_paired_smoke_v2":
        raise ValueError("unexpected paired smoke receipt schema")
    results = []
    missing_enhanced = 0
    for pair in receipt.get("pairs", []):
        baseline = pair["baseline"]
        negative = pair["lc3_enabled"]
        enhanced = pair.get("hazard_response")
        negative_summary = _arm_summary(negative, baseline, enhanced=False)
        if not isinstance(enhanced, dict):
            missing_enhanced += 1
            enhanced_summary = {"status": "unavailable", "reason": "missing_hazard_response_arm"}
        else:
            enhanced_summary = _arm_summary(enhanced, baseline, enhanced=True)
        results.append({
            "scene": pair["request"].get("scene"),
            "seed": negative.get("seed"),
            "baseline": {
                "collisions": baseline.get("collisions"),
                "out_of_road": baseline.get("out_of_road"),
            },
            "lc3_only_negative_control": negative_summary,
            "lc3_plus_hazard_candidate": enhanced_summary,
            "negative_control_safety_regression": negative_summary["safety_regression_vs_baseline"],
            "candidate_safety_regression": enhanced_summary.get("safety_regression_vs_baseline"),
        })

    candidate_rows = [r["lc3_plus_hazard_candidate"] for r in results
                      if r["lc3_plus_hazard_candidate"].get("status") != "unavailable"]
    attempted = sum(r["attempted"] for r in candidate_rows)
    completed = sum(r["stable_completions"] for r in candidate_rows)
    dropped = sum(r["tracking_drops"] for r in candidate_rows)
    hazard_steps = sum(r["applied_hazard_response_steps"] for r in candidate_rows)
    safety = any(r.get("candidate_safety_regression") is True for r in results)
    passed = (
        bool(results) and missing_enhanced == 0 and hazard_steps > 0
        and attempted > 0 and completed > 0 and dropped == 0 and not safety
    )
    return {
        "schema": "r1_studio_lc3_stage_b_completion_audit_v2",
        "classification": "exploratory_enhanced_candidate_subgate_not_full_stage_b_or_release_acceptance",
        "passed": passed,
        "evaluated_arm": "lc3_plus_hazard",
        "negative_control_is_gate_veto": False,
        "attempted": attempted,
        "stable_completions": completed,
        "safe_returns": sum(r["safe_returns"] for r in candidate_rows),
        "tracking_drops": dropped,
        "hazard_response_applied_steps": hazard_steps,
        "candidate_safety_regression": safety,
        "missing_enhanced_arms": missing_enhanced,
        "negative_control_safety_regressions": sum(
            r["negative_control_safety_regression"] is True for r in results
        ),
        "scenes": results,
        "limitations": [
            "fixed three-scene exploratory matrix only",
            "LC-3-only remains visible as a negative control and is not the promoted candidate",
            "left/right coverage, safe return, repeated seeds and comfort still require separate acceptance",
            "hazard response is an experimental normalized-pedal intervention, not calibrated acceleration",
            "no generalized safety claim or production safety certification",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.receipt.read_text(encoding="utf-8"))
    report = audit(data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["passed"]:
        raise SystemExit("Stage B enhanced-candidate sub-gate failed; inspect paired evidence")


if __name__ == "__main__":
    main()
