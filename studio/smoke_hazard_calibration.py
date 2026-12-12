"""One-seed paired real MetaDrive hazard calibration pilot.

All arms use identical model, scene, seed and initial state. The frozen
baseline disables LC-3; LC-3-only is the negative control; Hazard candidates
enable both LC-3 and the longitudinal response. This is exploratory evidence.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path

from contract import custom_request, write, check_source, check_models, require
from scene_record import SCENE_FILE
from smoke_lc3_pre_step import SCENARIOS, run_one, experiment_provenance
from audit_stage_b_dynamics import summarize_frames

# Match the entire exploratory smoke request that emitted the step-114 warning.
SCENE = next(row for row in SCENARIOS
             if (row["scene"],row["seed"])==("intersection_yield",58002))
MAX_STEPS = 300
ARMS = {
    "frozen_baseline": "baseline",
    "lc3_only": None,
    "reference": {"pedal_floor":-0.10,"pedal_rate_per_s":0.50,"release_s":0.50},
    "candidate_a": {"pedal_floor":-0.05,"pedal_rate_per_s":0.25,"release_s":0.20},
    "candidate_b": {"pedal_floor":-0.075,"pedal_rate_per_s":0.35,"release_s":0.30},
}


def load_arm(workspace, label):
    scene = json.loads((workspace / label / SCENE_FILE).read_text(encoding="utf-8"))
    episode = scene["episodes"][0]
    frames = episode["frames"]
    metrics = summarize_frames(frames)
    return {
        "scene": scene,
        "metrics": metrics,
        "collisions": sum(bool(frame.get("collision")) for frame in frames),
        "out_of_road": sum(bool(frame.get("out_of_road")) for frame in frames),
        "hazard_applied_steps": sum(bool((frame.get("hazard_response_pre_step") or {}).get("applied"))
                                    for frame in frames),
        "hazard_reason_counts": _reason_counts(frames),
        "conflict_steps": sum((f.get("hazard_response_pre_step") or {}).get("conflict") is True
                              for f in frames),
        "opportunity_steps": sum(h.get("conflict") is True and h.get("rear_clear") is True
                                 for h in (f.get("hazard_response_pre_step") or {} for f in frames)),
        "first_model_action": frames[0]["model_action"],
        "initial_ego": {key:frames[0]["ego"][key] for key in ("x","y","yaw","speed")},
    }


def _reason_counts(frames):
    from collections import Counter
    return dict(Counter(str((frame.get("hazard_response_pre_step") or {}).get("reason","missing"))
                        for frame in frames))


def classify_candidate(result):
    """Require a measured intervention before screening hazard efficacy."""
    intervention_observed=(type(result.get("hazard_applied_steps")) is int
                           and result["hazard_applied_steps"]>0)
    safety_passed=(
        intervention_observed
        and result["collision_delta_vs_frozen_baseline"]<=0
        and result["out_of_road_delta_vs_frozen_baseline"]<=0
    )
    comfort_values=[
        result.get("stopped_time_fraction_delta_vs_frozen_baseline"),
        result.get("rms_longitudinal_jerk_delta_mps3_vs_frozen_baseline"),
        result.get("route_completion_delta_vs_frozen_baseline"),
    ]
    comfort_available=all(type(value) in (int,float) and math.isfinite(value)
                           for value in comfort_values)
    comfort_degraded=(
        comfort_available and (
            comfort_values[0]>0 or comfort_values[1]>0 or comfort_values[2]<0
        )
    )
    return {
        "intervention_observed":intervention_observed,
        "safety_screen_passed":safety_passed,
        "comfort_metrics_available":comfort_available,
        "comfort_degradation_detected":comfort_degraded,
        "comfort_screen_passed":intervention_observed and comfort_available and not comfort_degraded,
    }


def calibration_gate_failure(report):
    # No measured conflict means the intervention was not exercised. Preserve
    # the explicit inconclusive status without turning a non-event into a CI
    # failure or a false safety pass. A measured but unsafe intervention fails.
    if report.get("same_initial_state") is False:
        return True
    if report.get("hazard_exposure_status")=="not_exercised_no_measured_conflict":
        return False
    return not bool(report.get("safety_screened_candidates"))


def pairing_mismatches(summaries):
    baseline=summaries["frozen_baseline"]
    return [arm for arm,summary in summaries.items()
            if not all(abs(baseline["initial_ego"][key]-summary["initial_ego"][key])<=1e-7
                       for key in ("x","y","yaw","speed"))
            or summary["first_model_action"]!=baseline["first_model_action"]]


def exposure_status(summaries):
    if any(row["hazard_applied_steps"] for row in summaries.values()):
        return "intervention_observed"
    if any(row["conflict_steps"] for row in summaries.values()):
        return "measured_conflict_no_intervention"
    return "not_exercised_no_measured_conflict"


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--engine",type=Path,required=True)
    parser.add_argument("--models",type=Path,required=True)
    parser.add_argument("--workspace",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    check_source(args.engine)
    check_models(args.models)
    request=custom_request("101",SCENE["scene"],traffic_density=SCENE["traffic_density"],
        target_speed=SCENE["target_speed"],max_steps=MAX_STEPS,
        seed_start=SCENE["seed"],episode_count=1)
    summaries={}
    for arm,config in ARMS.items():
        label=f"hazard-cal-{arm}"
        enabled=arm!="frozen_baseline"
        run_one(label,enabled,args,request,hazard_response=isinstance(config,dict),
                hazard_config=config if isinstance(config,dict) else None)
        summaries[arm]=load_arm(args.workspace,label)
    reference=summaries["lc3_only"]
    baseline=summaries["frozen_baseline"]
    mismatches=pairing_mismatches(summaries)
    report={
        "schema":"r1_stage_b_hazard_calibration_pilot_v1",
        "classification":"single-seed exploratory paired calibration; not safety acceptance",
        "hazard_exposure_status":exposure_status(summaries),
        "scene":SCENE,
        "exposure_basis":"intersection_yield/58002, step 114 in the paired smoke of run 48845431132",
        "provenance":experiment_provenance(request),
        "model_lineage":"101","model_hashes":check_models(args.models),
        "same_initial_state":not mismatches,"initial_pair_mismatches":mismatches,
        "frozen_baseline_included":True,"lc3_execution_enabled":True,
        "arms":{
            arm:{
                "hazard_config":ARMS[arm],
                "lc3_enabled":arm!="frozen_baseline",
                "hazard_enabled":arm not in ("frozen_baseline","lc3_only"),
                **{key:value for key,value in summary.items() if key!="scene"},
            } for arm,summary in summaries.items()
        },
        "training":False,"reserved_access":False,
    }
    if mismatches:
        report.update(overall_status="invalid_initial_pair",safety_screened_candidates=[],
                      comfort_screened_candidates=[])
        write(args.output,report)
        raise SystemExit("paired initial state or first model action mismatch: "+str(mismatches))
    for arm,summary in summaries.items():
        expected_hazard=arm not in ("frozen_baseline","lc3_only")
        require(summary["scene"]["hazard_response"]["enabled"] is expected_hazard,
                "hazard mode mismatch: "+arm)
        require(summary["scene"]["lc3_execution"]["enabled"] is (arm!="frozen_baseline"),
                "LC-3 mode mismatch: "+arm)
    candidate_results={}
    for arm in ("reference","candidate_a","candidate_b"):
        candidate=summaries[arm]
        candidate_results[arm]={
            "collision_delta_vs_frozen_baseline":candidate["collisions"]-baseline["collisions"],
            "out_of_road_delta_vs_frozen_baseline":candidate["out_of_road"]-baseline["out_of_road"],
            "collision_delta_vs_lc3_only":candidate["collisions"]-reference["collisions"],
            "out_of_road_delta_vs_lc3_only":candidate["out_of_road"]-reference["out_of_road"],
            "stopped_time_fraction_delta_vs_lc3_only":candidate["metrics"]["stopped_time_fraction"]-reference["metrics"]["stopped_time_fraction"],
            "stopped_time_fraction_delta_vs_frozen_baseline":candidate["metrics"]["stopped_time_fraction"]-baseline["metrics"]["stopped_time_fraction"],
            "rms_longitudinal_jerk_delta_mps3_vs_lc3_only":candidate["metrics"]["rms_longitudinal_jerk_mps3"]-reference["metrics"]["rms_longitudinal_jerk_mps3"],
            "rms_longitudinal_jerk_delta_mps3_vs_frozen_baseline":candidate["metrics"]["rms_longitudinal_jerk_mps3"]-baseline["metrics"]["rms_longitudinal_jerk_mps3"],
            "route_completion_delta_vs_lc3_only":(
                candidate["metrics"]["route_completion_delta"]-reference["metrics"]["route_completion_delta"]
                if candidate["metrics"]["route_completion_delta"] is not None
                and reference["metrics"]["route_completion_delta"] is not None else None),
            "route_completion_delta_vs_frozen_baseline":(
                candidate["metrics"]["route_completion_delta"]-baseline["metrics"]["route_completion_delta"]
                if candidate["metrics"]["route_completion_delta"] is not None
                and baseline["metrics"]["route_completion_delta"] is not None else None),
            "hazard_applied_steps":candidate["hazard_applied_steps"],
        }
        candidate_results[arm].update(classify_candidate(candidate_results[arm]))
    report.update({
        "candidate_deltas_vs_both_controls":candidate_results,
        "safety_screened_candidates":[arm for arm,result in candidate_results.items()
                                     if result["safety_screen_passed"]],
        "comfort_screened_candidates":[arm for arm,result in candidate_results.items()
                                      if result["comfort_screen_passed"]],
        "overall_status":(
            report["hazard_exposure_status"]
            if report["hazard_exposure_status"]!="intervention_observed"
            else "no_candidate_passed_safety_screen"
            if not any(result["safety_screen_passed"] for result in candidate_results.values())
            else "safety_screen_candidate_found_comfort_not_accepted"
            if not any(result["comfort_screen_passed"] for result in candidate_results.values())
            else "candidate_screen_complete"
        ),
        "limitations":[
            "one fixed scene and seed; no generalized safety or comfort claim",
            "normalized pedal is not calibrated acceleration",
            "jerk is estimated from measured simulator speed",
            "a candidate with lower jerk is not acceptable if collision or road departure increases",
            "connected-segment actor coverage remains a separate evidence gate"
        ],
    })
    write(args.output,report)
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    screened=[arm for arm in ("reference","candidate_a","candidate_b")
              if candidate_results[arm]["safety_screen_passed"]]
    if not screened and calibration_gate_failure(report):
        raise SystemExit("measured hazard conflict produced no candidate passing the exploratory collision/off-road screen")
    if not screened:
        print("Hazard calibration not exercised: no measured conflict; retain inconclusive status")
    comfort=[arm for arm in ("reference","candidate_a","candidate_b")
             if candidate_results[arm]["comfort_screen_passed"]]
    if not comfort:
        print("No candidate passed the exploratory comfort/progress screen; Stage B remains blocked")


if __name__=="__main__":
    main()
