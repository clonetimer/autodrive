"""Stage B LC-3 maneuver-completion gate over immutable paired smoke receipt.

The enhanced LC-3+hazard arm is the candidate under evaluation. LC-3-only is
an intentionally unsafe negative control and remains visible in the report,
but must never veto the enhanced candidate's acceptance result.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path


def matches_completed_origin(completion, returned, continuations):
    """Carry a completed lane pair through time-ordered native successor evidence."""
    origin=completion["origin_lane_id"]
    target=completion["target_lane_id"]
    start,end=completion.get("step"),returned.get("step")
    if continuations and (type(start) is not int or type(end) is not int or end<=start):
        return False
    last=start
    for link in continuations:
        if not isinstance(link,dict) or type(link.get("step")) is not int:
            return False
        if not start<link["step"]<=end:
            continue
        new_origin=link.get("last_completed_origin_lane_id")
        new_target=link.get("last_completed_target_lane_id")
        if (link.get("applied") is not True or link["step"]<=last
                or not new_origin or not new_target or new_origin==new_target
                or link.get("current_native_lane_id") not in (new_origin,new_target)):
            return False
        lanes=link.get("previous_lane_links")
        if not isinstance(lanes,list):
            return False
        for old,new in ((origin,new_origin),(target,new_target)):
            matches=[lane.get("connected_next_lane_ids") for lane in lanes
                     if isinstance(lane,dict) and lane.get("lane_id")==old]
            if matches!=[[new]]:
                return False
        origin,target,last=new_origin,new_target,link["step"]
    return returned.get("origin_lane_id")==origin==returned.get("target_lane_id")


def audit(receipt,directional_replay=None):
    results=[]
    for pair in receipt["pairs"]:
        baseline=pair["baseline"]
        enabled=pair.get("hazard_response")
        if not isinstance(enabled,dict):
            raise ValueError("paired receipt missing hazard_response enhanced candidate; refusing LC-3-only fallback")
        negative_control=pair.get("lc3_enabled") or {}
        events=enabled.get("lc3_transitions") or []
        attempted=[e for e in events if e["to"] in ("change_left","change_right")]
        completed=[e for e in events if e["reason"]=="target_lane_stable_completion"]
        returned=[e for e in events if e["reason"]=="returned_to_origin_lane"]
        applied_trace=enabled.get("applied_action_trace") or []
        applied_left=[x for x in applied_trace if x.get("lc3_state")=="change_left"]
        applied_right=[x for x in applied_trace if x.get("lc3_state")=="change_right"]
        applied_change=applied_left+applied_right
        applied_return=[x for x in applied_trace if x.get("lc3_state")=="return"]
        verified_completed=[e for e in completed if type(e.get("stable_frames")) is int
                            and e["stable_frames"]>=8
                            and e.get("target_lane_id") is not None
                            and e.get("origin_lane_id") is not None
                            and e.get("target_lane_id")!=e.get("origin_lane_id")]
        verified_returns=[e for e in returned if type(e.get("stable_frames")) is int
                          and e["stable_frames"]>=8
                          and e.get("origin_lane_id") is not None
                          and e.get("target_lane_id")==e.get("origin_lane_id")
                          and e.get("from")=="return"]
        # Associate each stable return with the immediately preceding completed
        # maneuver, not merely with an origin-lane ID. Left and right maneuvers
        # may share the same origin lane, so set-membership would double-count
        # one return as proof for both directions.
        left_completions=[]
        right_completions=[]
        left_returns=[]
        right_returns=[]
        pending_side=None
        pending_return=None
        for event in events:
            if event.get("to") in ("change_left","change_right"):
                # Carry maneuver direction by event order, not lane-ID equality.
                # Native lane IDs legitimately change at connected road-segment
                # boundaries, while the physical maneuver remains the same.
                pending_side=event["to"].removeprefix("change_")
                pending_return=None
            elif event in verified_completed:
                side=pending_side
                if side is None:
                    pending_return=None
                    continue
                (left_completions if side=="left" else right_completions).append(event)
                pending_return=(side,event)
                pending_side=None
            elif event in verified_returns and pending_return is not None:
                side,completion=pending_return
                if matches_completed_origin(completion,event,enabled.get("lc3_target_continuations") or []):
                    (left_returns if side=="left" else right_returns).append(event)
                    pending_return=None
        dropped=[e for e in events if e["reason"] in (
            "target_lane_no_longer_available","origin_lane_tracking_unavailable",
            "observation_unavailable","target_gap_screen_failed","return_timeout")]
        timeouts=[e for e in events if e["reason"]=="maneuver_timeout"]
        safety_regression=(enabled["collisions"]>baseline["collisions"] or
                           enabled["out_of_road"]>baseline["out_of_road"])
        negative_control_regression=(
            negative_control.get("collisions",0)>baseline["collisions"] or
            negative_control.get("out_of_road",0)>baseline["out_of_road"])
        results.append({
            "scene":pair["request"]["scene"],"seed":enabled["seed"],
            "evaluated_arm":"hazard_response",
            "applied_steps":enabled["applied_lc3_steps"],
            "attempted":len(attempted),"stable_completions":len(completed),
            "verified_8_frame_completions":len(verified_completed),
            "applied_change_steps":len(applied_change),
            "applied_left_steps":len(applied_left),"applied_right_steps":len(applied_right),
            "left_stable_completions":len(left_completions),
            "right_stable_completions":len(right_completions),
            "safe_returns":len(returned),"verified_8_frame_returns":len(verified_returns),
            "left_stable_returns":len(left_returns),"right_stable_returns":len(right_returns),
            "applied_return_steps":len(applied_return),
            "timeouts":len(timeouts),
            "tracking_drops":len(dropped),
            "safety_regression":safety_regression,
            "negative_control_collisions":negative_control.get("collisions"),
            "negative_control_out_of_road":negative_control.get("out_of_road"),
            "negative_control_safety_regression":negative_control_regression,
            "transitions":events,
        })
    attempted=sum(x["attempted"] for x in results)
    completed=sum(x["stable_completions"] for x in results)
    verified_completed=sum(x["verified_8_frame_completions"] for x in results)
    safe_returns=sum(x["safe_returns"] for x in results)
    verified_returns=sum(x["verified_8_frame_returns"] for x in results)
    applied_change_steps=sum(x["applied_change_steps"] for x in results)
    applied_left_steps=sum(x["applied_left_steps"] for x in results)
    applied_right_steps=sum(x["applied_right_steps"] for x in results)
    applied_return_steps=sum(x["applied_return_steps"] for x in results)
    left_completions=sum(x["left_stable_completions"] for x in results)
    right_completions=sum(x["right_stable_completions"] for x in results)
    left_returns=sum(x["left_stable_returns"] for x in results)
    right_returns=sum(x["right_stable_returns"] for x in results)
    dropped=sum(x["tracking_drops"] for x in results)
    safety=any(x["safety_regression"] for x in results)
    negative_control_safety=any(x["negative_control_safety_regression"] for x in results)
    # Stage-B maneuver gate: require a measured stable target-lane completion
    # AND a measured stable return to the recorded origin lane, with no tracking
    # drops or paired safety regression in the enhanced candidate arm.
    passed=(attempted>0 and completed>0 and verified_completed>0
            and applied_change_steps>0 and applied_left_steps>0 and applied_right_steps>0
            and safe_returns>0 and verified_returns>0 and applied_return_steps>0
            and applied_return_steps>=(left_returns+right_returns)
            and left_completions>0 and right_completions>0
            and left_returns>0 and right_returns>0 and dropped==0 and not safety)
    report = {
        "schema":"r1_studio_lc3_stage_b_completion_audit_v1",
        "classification":"exploratory_stage_b_gate_not_release_acceptance",
        "evaluated_arm":"hazard_response",
        "negative_control":"lc3_enabled",
        "passed":passed,"attempted":attempted,
        "stable_completions":completed,"verified_8_frame_completions":verified_completed,
        "safe_returns":safe_returns,"verified_8_frame_returns":verified_returns,
        "applied_change_steps":applied_change_steps,"applied_left_steps":applied_left_steps,
        "applied_right_steps":applied_right_steps,"applied_return_steps":applied_return_steps,
        "left_stable_completions":left_completions,"right_stable_completions":right_completions,
        "left_stable_returns":left_returns,"right_stable_returns":right_returns,
        "tracking_drops":dropped,
        "safety_regression":safety,
        "negative_control_safety_regression":negative_control_safety,
        "scenes":results,
        "limitations":["single fixed three-scene matrix",
                       "right/left coverage and repeatability require separate acceptance",
                       "LC-2 gap/TTC thresholds are research screens, not safety certification"],
    }
    if directional_replay is not None:
        if directional_replay.get("schema")!="r1_stage_b_directional_paired_replay_v1":
            raise ValueError("unexpected directional paired replay schema")
        directional_rows=directional_replay.get("directional_results") or {}
        directional_summary={}
        for side in ("left","right"):
            row=directional_rows.get(side)
            if not isinstance(row,dict):
                directional_summary[side]={
                    "present":False,"passed":False,"reason":"no predeclared candidate was replayed"}
                continue
            transitions=row.get("transitions") or []
            tracking_drops=sum(1 for event in transitions if event.get("reason") in (
                "target_lane_no_longer_available","origin_lane_tracking_unavailable",
                "observation_unavailable","target_gap_screen_failed","return_timeout"))
            safety_regression=bool(row.get("safety_regression_vs_baseline"))
            checks={
                "integrated_candidate_arm":row.get("evaluated_arm")=="lc3_plus_hazard_response",
                "hazard_response_telemetry":type(row.get("applied_hazard_response_steps")) is int,
                "applied_direction_steps":int(row.get("applied_direction_steps") or 0)>0,
                "applied_return_steps":int(row.get("applied_return_steps") or 0)>0,
                "stable_completion":int(row.get("verified_stable_completions") or 0)>0,
                "stable_return":int(row.get("verified_stable_returns") or 0)>0,
                "paired_round_trip":bool(row.get("directional_round_trip_candidate")),
                "no_tracking_drops":tracking_drops==0,
                "no_safety_regression":not safety_regression,
            }
            directional_summary[side]={
                "present":True,"passed":all(checks.values()),
                "checks":checks,"tracking_drops":tracking_drops,
                "applied_direction_steps":row.get("applied_direction_steps"),
                "applied_return_steps":row.get("applied_return_steps"),
                "verified_stable_completions":row.get("verified_stable_completions"),
                "verified_stable_returns":row.get("verified_stable_returns"),
                "safety_regression_vs_baseline":safety_regression,
                "scene":row.get("scene"),"seed":row.get("seed"),
                "transitions":transitions,
            }
        pre_step_safety_passed=not safety
        directional_passed=all(directional_summary[side]["passed"] for side in ("left","right"))
        report.update({
            "classification":"integrated_stage_b_gate_not_release_acceptance",
            "acceptance_basis":"paired hazard-response safety screen plus direction-matched left/right round trips",
            "pre_step_safety_passed":pre_step_safety_passed,
            "directional_coverage":directional_summary,
            "directional_replay_schema":directional_replay.get("schema"),
            "passed":pre_step_safety_passed and directional_passed,
            "limitations":report["limitations"]+[
                "one selected seed per direction is exploratory and does not establish repeatability",
                "a passing Stage B gate is not a safety certification or release acceptance"],
        })
    return report


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--receipt",type=Path,required=True)
    parser.add_argument("--directional-replay",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    data=json.loads(args.receipt.read_text(encoding="utf-8"))
    if data.get("schema")!="r1_studio_lc3_pre_step_paired_smoke_v2":
        raise SystemExit("unexpected paired smoke receipt schema")
    directional_data=None
    if args.directional_replay is not None:
        directional_data=json.loads(args.directional_replay.read_text(encoding="utf-8"))
    report=audit(data,directional_data)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if not report["passed"]:
        raise SystemExit("Stage B maneuver completion gate failed; inspect transition evidence")


if __name__=="__main__":
    main()
