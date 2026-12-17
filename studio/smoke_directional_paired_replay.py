"""Paired replay of predeclared directional discovery leads.

Selects at most one strongest eligible seed per direction, deterministically.
Runs same-seed frozen baseline and opt-in LC-3 arms; never forces a lane choice.
The report is exploratory and cannot certify maneuver safety.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path

from audit_lc3_completion import matches_completed_origin
from contract import write, require, check_source, check_models, custom_request
from audit_stage_b_dynamics import summarize_frames
from scene_record import SCENE_FILE, REENTRY_RATE_PER_S
from smoke_lc3_pre_step import run_one, experiment_provenance


def select_directional_leads(discovery):
    require(discovery.get("schema")=="r1_stage_b_directional_scenario_discovery_v1",
            "unexpected directional discovery schema")
    runs=discovery.get("runs")
    require(isinstance(runs,list) and runs,"directional discovery contains no runs")
    selected={}
    for side in ("left","right"):
        eligible=[row for row in runs
                  if isinstance(row.get("summary"),dict)
                  and type(row["summary"].get(side+"_eligible_frames")) is int
                  and row["summary"][side+"_eligible_frames"]>0]
        eligible.sort(key=lambda row:(-row["summary"][side+"_eligible_frames"],
                                      row["scene"],row["seed"]))
        if eligible:
            selected[side]=eligible[0]
    return selected



PAIRED_REPLAY_MAX_STEPS = 420
# Predeclared midpoint sensitivity arm between the 0.25 underpowered and
# 0.65 high-authority observations. Same paired leads; not an optimized value.
DIRECTIONAL_STEERING_BLEND = 0.45
# Fixed-input observation in 48887519853: 85/101 right outbound actions
# opposed the signed candidate. This separate probe cannot replace the gate arm.
STEERING_SENSITIVITY_BLEND = 0.55
# Extend only the outbound maneuver window after the 0.45 arm reached the
# completion corridor at 8 s but missed heading tolerance by 0.011 rad.
DIRECTIONAL_MAX_DURATION_S = 10.0


def extend_replay_request(row, max_steps=PAIRED_REPLAY_MAX_STEPS):
    """Extend only the paired replay horizon; preserve scene, seed and all other parameters."""
    source = row["request"]
    params = dict(source["parameters"])
    require(type(max_steps) is int and max_steps > params["max_steps"] and max_steps <= 1500,
            "paired replay horizon must extend discovery without exceeding the request contract")
    params["max_steps"] = max_steps
    return custom_request(source["lineage"], row["scene"], **params)


def _control_trace_summary(applied, state):
    rows=[item for item in applied if item.get("lc3_state")==state]
    def values(path):
        result=[]
        for item in rows:
            value=item
            for key in path:
                if isinstance(value,dict):
                    value=value.get(key)
                elif isinstance(value,(list,tuple)) and type(key) is int and 0<=key<len(value):
                    value=value[key]
                else:
                    value=None
            if type(value) in (int,float):
                result.append(float(value))
        return result
    yaws=values(("ego","yaw"))
    speeds=values(("ego","speed"))
    steering=values(("applied_action",0))
    lateral=values(("tracking_errors","lateral_error_m"))
    offsets=values(("lane_offset_m",))
    blends=values(("steering_blend",))
    original=values(("original_longitudinal",))
    final_pedals=values(("final_longitudinal",))
    pedal_uplifts=[float(item["final_longitudinal"])-float(item["original_longitudinal"])
                   for item in rows if type(item.get("final_longitudinal")) in (int,float)
                   and type(item.get("original_longitudinal")) in (int,float)]
    signed_steps=model_opposed=applied_opposed=0
    approach_opposed=settling_opposed=0
    for item in rows:
        signed=item.get("signed_candidate_steering")
        model=item.get("model_action")
        final=item.get("applied_action")
        if not (isinstance(model,(tuple,list)) and model and isinstance(final,(tuple,list)) and final):
            continue
        if not all(type(x) in (int,float) and math.isfinite(x) for x in (signed,model[0],final[0])) or signed==0:
            continue
        signed_steps+=1
        model_opposed+=int(signed*model[0]<0)
        applied_opposed+=int(signed*final[0]<0)
        if signed*final[0]<0:
            approach_opposed+=int(item.get("steering_phase")=="approach")
            settling_opposed+=int(item.get("steering_phase")=="settling")
    assist_reasons={}
    for item in rows:
        reason=item.get("longitudinal_assist_reason") or "not_recorded"
        assist_reasons[reason]=assist_reasons.get(reason,0)+1
    return {
        "frames":len(rows),
        "signed_steering_steps":signed_steps,
        "model_opposes_candidate_steps":model_opposed,
        "applied_opposes_candidate_steps":applied_opposed,
        "approach_steps":sum(item.get("steering_phase")=="approach" for item in rows),
        "settling_steps":sum(item.get("steering_phase")=="settling" for item in rows),
        "approach_opposed_steps":approach_opposed,"settling_opposed_steps":settling_opposed,
        "opposition_limited_steps":sum(item.get("opposition_limited") is True for item in rows),
        "steering_blend":blends[0] if blends and all(abs(x-blends[0])<1e-12 for x in blends) else None,
        "max_abs_yaw_rad":max((abs(x) for x in yaws),default=None),
        "min_speed_mps":min(speeds,default=None),
        "max_abs_applied_steering":max((abs(x) for x in steering),default=None),
        "lateral_error_start_m":lateral[0] if lateral else None,
        "lateral_error_end_m":lateral[-1] if lateral else None,
        "max_abs_lateral_error_m":max((abs(x) for x in lateral),default=None),
        "longitudinal_assist_steps":sum(bool(item.get("longitudinal_assist_applied")) for item in rows),
        "longitudinal_assist_reasons":assist_reasons,
        "original_pedal_range":[min(original),max(original)] if original else None,
        "final_pedal_range":[min(final_pedals),max(final_pedals)] if final_pedals else None,
        "max_longitudinal_pedal_uplift":max([0.0,*pedal_uplifts]),
        "lane_offset_start_m":offsets[0] if offsets else None,
        "lane_offset_end_m":offsets[-1] if offsets else None,
    }


def summarize_directional_evidence(side, events, applied, baseline, enabled):
    state="change_"+side
    change_steps=sum(1 for item in applied if item.get("lc3_state")==state)
    return_steps=sum(1 for item in applied if item.get("lc3_state")=="return")
    completions=[event for event in events
                 if event.get("reason")=="target_lane_stable_completion"
                 and type(event.get("stable_frames")) is int
                 and event["stable_frames"]>=8
                 and event.get("origin_lane_id") is not None
                 and event.get("target_lane_id") is not None
                 and event.get("target_lane_id")!=event.get("origin_lane_id")]
    returns=[event for event in events
             if event.get("reason")=="returned_to_origin_lane"
             and type(event.get("stable_frames")) is int
             and event["stable_frames"]>=8
             and event.get("from")=="return"
             and event.get("origin_lane_id") is not None
             and event.get("target_lane_id")==event.get("origin_lane_id")]
    directional_completions=[]
    directional_returns=[]
    pending_return=None
    pending_side=None
    for event in events:
        if event.get("to") in ("change_left","change_right"):
            pending_side=event["to"].removeprefix("change_")
            pending_return=None
        elif event in completions:
            if pending_side==side:
                directional_completions.append(event)
                pending_return=event
            pending_side=None
        elif event in returns and pending_return is not None:
            if matches_completed_origin(pending_return,event,enabled.get("lc3_target_continuations") or []):
                directional_returns.append(event)
                pending_return=None
    regression=(enabled["collisions"]>baseline["collisions"]
                or enabled["out_of_road"]>baseline["out_of_road"])
    return {
        "evaluated_arm":"lc3_plus_hazard_response",
        "applied_hazard_response_steps":enabled.get("applied_hazard_response_steps"),
        "applied_direction_steps":change_steps,
        "applied_return_steps":return_steps,
        "verified_stable_completions":len(directional_completions),
        "verified_stable_returns":len(directional_returns),
        "directional_round_trip_candidate":bool(change_steps>0 and return_steps>0
            and directional_completions and directional_returns),
        "collisions_baseline":baseline["collisions"],
        "collisions_lc3":enabled["collisions"],
        "out_of_road_baseline":baseline["out_of_road"],
        "out_of_road_lc3":enabled["out_of_road"],
        "safety_regression_vs_baseline":regression,
        "direction_control_trace":_control_trace_summary(applied,state),
        "return_control_trace":_control_trace_summary(applied,"return"),
        "return_deferral_reasons":enabled.get("return_deferral_reasons",{}),
        "pending_return_steps":enabled.get("pending_return_steps",0),
        "clear_return_steps":enabled.get("clear_return_steps",[]),
        "origin_tracking_fallback_steps":enabled.get("origin_tracking_fallback_steps",[]),
        "lane_pair_continuations":enabled.get("lc3_target_continuations",[]),
        "transitions":events,
    }


def compare_reset_inputs(baseline, candidate):
    """Compare recorded state v4 slots. Actor UUID equality is not input equality."""
    a,b=baseline["input"],candidate["input"]
    require(len(a)==len(b)==62 and all(type(x) in (int,float) and math.isfinite(x)
            for state in (a,b) for x in state),"invalid reset state")
    left=[a[i:i+7] for i in range(20,62,7)]
    right=[b[i:i+7] for i in range(20,62,7)]
    return {"identical":a==b,"same_ego_route":a[:20]==b[:20],
            "changed_neighbor_slots":[i for i,(u,v) in enumerate(zip(left,right),1) if u!=v],
            "same_neighbor_multiset":sorted(left)==sorted(right),
            "baseline_tie_slots":baseline["tie_slots"],"candidate_tie_slots":candidate["tie_slots"]}


def run_candidate(args,row,side,request,baseline,blend,*,limit_opposition=False,survey=False,reference_probe=False,reentry_probe=False):
    require(not reentry_probe or reference_probe,"re-entry requires reference")
    require(not reference_probe or (not survey and not limit_opposition and
            blend==DIRECTIONAL_STEERING_BLEND and request["profile"]["steps"]==420),
            "reference requires isolated primary settings")
    require(not limit_opposition or blend==STEERING_SENSITIVITY_BLEND,
            "opposition comparison requires the fixed 0.55 control")
    require(not survey or (blend==DIRECTIONAL_STEERING_BLEND and side=="left"),
            "left return survey requires the fixed primary control")
    require(blend in (DIRECTIONAL_STEERING_BLEND,STEERING_SENSITIVITY_BLEND),
            "undeclared directional steering blend")
    prefix="direction-paired" if blend==DIRECTIONAL_STEERING_BLEND else "steering-probe"
    if limit_opposition:
        prefix="opposition"
    elif reference_probe:
        prefix="reentry" if reentry_probe else "reference"
    elif survey:
        prefix="return-survey"
    label=f"{prefix}-{side}-{row['scene']}-{row['seed']}-lc3-hazard"
    enabled=run_one(label,True,args,request,hazard_response=True,steering_blend=blend,
                    lc3_max_duration_s=DIRECTIONAL_MAX_DURATION_S,lc3_longitudinal_assist=True,
                    limit_opposition=limit_opposition,reference_probe=reference_probe,reentry_probe=reentry_probe)
    reset=compare_reset_inputs(baseline["reset_order"],enabled["reset_order"])
    paired=(reset["identical"] and baseline["initial_ego"]==enabled["initial_ego"]
            and baseline["first_model_action"]==enabled["first_model_action"])
    require(paired or survey,"paired initial state mismatch: "+side)
    require(baseline["lc3_enabled"] is False and enabled["lc3_enabled"] is True,
            "paired execution mode mismatch: "+side)
    require(type(enabled.get("applied_hazard_response_steps")) is int,
            "hazard-response telemetry missing from integrated candidate: "+side)
    require(baseline["applied_lc3_steps"]==0,
            "frozen baseline unexpectedly applied LC-3: "+side)
    applied=enabled.get("applied_action_trace") or []
    require(all(step.get("steering_blend")==blend for step in applied),
            "applied steering blend mismatch: "+side)
    if limit_opposition:
        require(all(type(step.get("opposition_limited")) is bool
                    and step.get("steering_phase") in ("approach","settling","return","unknown")
                    for step in applied),"missing opposition telemetry: "+side)
    require(all(not step.get("opposition_limited") or (limit_opposition
                and step.get("steering_phase")=="approach"
                and step.get("lc3_state") in ("change_left","change_right")) for step in applied),
            "opposition limit outside declared approach phase: "+side)
    identity={
        "scene":row["scene"],"seed":row["seed"],"provenance":experiment_provenance(request),
        "candidate_label":label,"steering_blend":blend,"limit_opposition":limit_opposition,
        "paired_initial_state":paired,
        "arm_scene_sha256":{"baseline":baseline["scene_sha256"],"hazard_response":enabled["scene_sha256"]},
        "discovery_eligible_frames":row["summary"][side+"_eligible_frames"],
    }
    identity["reset_comparison"]=reset
    if not paired:
        # Preserve the invalid survey pair and continue covering the other
        # eligible leads. Never count its actions as return opportunities.
        return {**identity,"invalid_reason":"paired initial state mismatch"}
    evidence=summarize_directional_evidence(side,enabled.get("lc3_transitions") or [],
                                            applied,baseline,enabled)
    if reference_probe:
        require(all(step.get("steering_owner") in ("cubic_reference","primary_fallback")
                    for step in applied),"missing steering owner")
        evidence.update(evaluated_arm="r2_reentry" if reentry_probe else "unified_reference",
                        limited_steps=sum(bool(x.get("reentry_limited")) for x in applied),
                        reference_steps=sum(x["steering_owner"]=="cubic_reference" for x in applied),
                        fallback_steps=sum(x["steering_owner"]=="primary_fallback" for x in applied))
    return {**identity,**evidence}


def arm_dynamics(workspace,label,request):
    scene=json.loads((workspace/label/SCENE_FILE).read_text(encoding="utf-8"))
    require(scene["request"]==request and len(scene["episodes"])==1,
            "steering comparison requires identical single-episode requests")
    frames=scene["episodes"][0]["frames"]
    metrics=summarize_frames(frames)
    result={key:metrics[key] for key in (
        "frames","route_completion_delta","stopped_time_fraction","rms_longitudinal_jerk_mps3",
        "max_abs_lateral_acceleration_mps2","max_abs_steering_rate_per_s","hazard_intervention_steps")}
    hazards=[f.get("hazard_response_pre_step") or {} for f in frames]
    result["hazard_opportunities"]=sum(h.get("conflict") is True and h.get("rear_clear") is True
                                       for h in hazards)
    occupied=[(f.get("lane_change_observation_v5") or {}).get("current_lane") or {} for f in frames]
    for key in ("front_gap_m","rear_gap_m","front_ttc_s","rear_ttc_s"):
        result["min_occupied_"+key]=min((lane[key] for lane in occupied if lane.get(key) is not None),
                                        default=None)
    return result


def run_steering_probe(args,selected,controls,executed,model_hashes):
    report={
        "schema":"r1_stage_b_steering_sensitivity_v1",
        "classification":"exploratory paired sensitivity only, excluded from the integrated gate",
        "primary_blend":DIRECTIONAL_STEERING_BLEND,"probe_blend":STEERING_SENSITIVITY_BLEND,
        "model_hashes":model_hashes,"training":False,"reserved_access":False,
        "directions":{},
    }
    for side,row in selected.items():
        request,baseline=controls[side]
        primary=executed[side]
        probe=run_candidate(args,row,side,request,baseline,STEERING_SENSITIVITY_BLEND)
        labels={"baseline":baseline["label"],"primary":primary["candidate_label"],
                "probe":probe["candidate_label"]}
        report["directions"][side]={
            "primary":primary,"probe":probe,"labels":labels,
            "dynamics":{arm:arm_dynamics(args.workspace,label,request) for arm,label in labels.items()},
        }
        # A separate receipt cannot satisfy the primary audit, even if the
        # probe completes a maneuver. Preserve results before checking safety.
        write(args.workspace/"steering_sensitivity.json",report)
    return report


def run_opposition_probe(args,selected,controls,sensitivity):
    """Compare only against the fixed 0.55 arm, outside the integrated receipt."""
    report={"schema":"r1_stage_b_approach_opposition_v1",
            "classification":"exploratory, excluded from integrated acceptance",
            "model_hashes":sensitivity["model_hashes"],"training":False,"reserved_access":False,
            "directions":{}}
    for side,row in selected.items():
        request,baseline=controls[side]
        fixed=sensitivity["directions"][side]
        candidate=run_candidate(args,row,side,request,baseline,STEERING_SENSITIVITY_BLEND,
                                limit_opposition=True)
        require(candidate["provenance"]==fixed["probe"]["provenance"] and
                candidate["arm_scene_sha256"]["baseline"]==fixed["probe"]["arm_scene_sha256"]["baseline"],
                "approach experiment requires identical requests and frozen controls")
        label=candidate["candidate_label"]
        report["directions"][side]={
            "control":fixed["probe"],"limited":candidate,
            "labels":{"baseline":baseline["label"],"control":fixed["probe"]["candidate_label"],"limited":label},
            "dynamics":{"baseline":fixed["dynamics"]["baseline"],"control":fixed["dynamics"]["probe"],
                        "limited":arm_dynamics(args.workspace,label,request)}}
        write(args.workspace/"approach_opposition.json",report)
    return report


def run_left_survey(args,discovery,executed,model_hashes):
    """Reuse the primary left pair and record every other left-eligible lead."""
    report={"schema":"r1_stage_b_left_return_survey_v1",
            "classification":"all left-eligible discovery pairs at 0.45, excluded from integrated acceptance",
            "model_hashes":model_hashes,"training":False,"reserved_access":False,"pairs":[]}
    primary=executed.get("left")
    write(args.workspace/"left_return_survey.json",report)
    for row in discovery["runs"]:
        if row["summary"]["left_eligible_frames"]<=0:
            continue
        request=extend_replay_request(row)
        scene,seed=row["scene"],row["seed"]
        if primary and (scene,seed)==(primary["scene"],primary["seed"]):
            candidate=primary
            label=f"direction-paired-left-{scene}-{seed}-baseline"
        else:
            label=f"return-survey-left-{scene}-{seed}-baseline"
            baseline=run_one(label,False,args,request)
            candidate=run_candidate(args,row,"left",request,baseline,DIRECTIONAL_STEERING_BLEND,survey=True)
        pair={**candidate,"baseline_label":label}
        if candidate.get("paired_initial_state") is True:
            pair["dynamics"]={"baseline":arm_dynamics(args.workspace,label,request),
                              "candidate":arm_dynamics(args.workspace,candidate["candidate_label"],request)}
        report["pairs"].append(pair)
        write(args.workspace/"left_return_survey.json",report)
    return report


def run_coast_probe(args,survey):
    """Compare every left survey arm to one waiting-phase throttle ablation."""
    results=[]
    for control in survey["pairs"]:
        request=control["provenance"]["request"]
        label=f"coast-{control['scene']}-{control['seed']}"
        path=args.workspace/control["candidate_label"]/SCENE_FILE
        import hashlib
        data=path.read_bytes()
        require(hashlib.sha256(data).hexdigest()==control["arm_scene_sha256"]["hazard_response"],
                "coast control digest mismatch")
        scene=json.loads(data)
        require(scene["request"]==request and len(scene["episodes"])==1 and
                request["profile"]["steps"]==PAIRED_REPLAY_MAX_STEPS,"wrong coast control")
        episode=scene["episodes"][0]
        first=episode["frames"][0]
        probe=run_one(label,True,args,request,hazard_response=True,
                      steering_blend=DIRECTIONAL_STEERING_BLEND,lc3_max_duration_s=DIRECTIONAL_MAX_DURATION_S,
                      lc3_longitudinal_assist=True,coast_probe=True)
        paired=(control["paired_initial_state"] and
                compare_reset_inputs(episode["reset_order"],probe["reset_order"])["identical"]
                and first["model_action"]==probe["first_model_action"]
                and all(first["ego"][k]==v for k,v in probe["initial_ego"].items()))
        frames=json.loads((args.workspace/label/SCENE_FILE).read_text(encoding="utf-8"))["episodes"][0]["frames"]
        steps=[f["step"] for f in frames if f["return_coast_pre_step"]["throttle_reduction"]>0]
        result=dict(control_label=control["candidate_label"],probe_label=label,
                    control_sha256=control["arm_scene_sha256"]["hazard_response"],
                    probe_sha256=probe["scene_sha256"],trim_steps=steps,paired=paired)
        if paired:
            baseline=dict(collisions=control["collisions_lc3"],out_of_road=control["out_of_road_lc3"])
            result["comparison"]=summarize_directional_evidence("left",probe["lc3_transitions"],
                                             probe["applied_action_trace"],baseline,probe)
            result["comparison"]["evaluated_arm"]="coast_probe_vs_primary"
            result["dynamics"]=arm_dynamics(args.workspace,label,request)
        results.append(result)
        write(args.workspace/"return_coast_probe.json",dict(classification="exploratory only",pairs=results))
    return results


def run_reference_probe(args,selected,controls,executed,model_hashes,*,reentry=False):
    report={"schema":"r2_reentry_v2" if reentry else "r1_stage_b_cubic_reference_v1","model_hashes":model_hashes,
            "classification":"exploratory only, excluded from integrated acceptance",
            "training":False,"reserved_access":False,"directions":{}}
    for side,row in selected.items():
        request,baseline=controls[side]
        primary=executed[side]
        probe=run_candidate(args,row,side,request,baseline,DIRECTIONAL_STEERING_BLEND,
                            reference_probe=True,reentry_probe=reentry)
        require(probe["provenance"]==primary["provenance"] and
                probe["arm_scene_sha256"]["baseline"]==primary["arm_scene_sha256"]["baseline"],
                "unmatched reference comparison")
        report["directions"][side]={
            "primary":primary,"probe":probe,
            "safety_regression_vs_primary":any(probe[k]>primary[k] for k in
                                                ("collisions_lc3","out_of_road_lc3")),
            "dynamics":{name:arm_dynamics(args.workspace,item["candidate_label"],request)
                        for name,item in (("primary",primary),("probe",probe))}}
        if reentry:
            report["support_policy"] = dict(negative_release="zero_with_model_floor",
                                            positive_rate_per_s=REENTRY_RATE_PER_S)
            from r2_feasibility import audit
            for item in (primary, probe):
                scene = json.loads((args.workspace/item["candidate_label"]/SCENE_FILE).read_text(encoding="utf-8"))
                shadow = audit(scene["episodes"][0]["frames"], item["transitions"],
                               DIRECTIONAL_MAX_DURATION_S, request.get("simulation_dt_s", 0.1))
                report["directions"][side][item["evaluated_arm"]+"_attempts"] = shadow["attempts"]
                item["feasibility"] = shadow
            write(args.workspace/"r2_reentry.json",report)
        else:
            write(args.workspace/"unified_reference.json",report)
    return report


def run_timing_pairs(args, model_hashes, *, low_speed=False, replication=False):
    from lane_change_controller import LC3Config
    from r2_timing import CASES, summarize
    from r2_ablation import EXTRA, MODES
    from r2_low_speed import SEEDS, ARMS, audit_low_speed
    cases = tuple(c for c in CASES+EXTRA if not low_speed or c[1] in SEEDS)
    modes = ARMS if low_speed else MODES[:-2]
    if replication:
        from r2_replication import NEW, breakdown, check_isolation
        REGRESSION = (58502,58503,58510)
        cases = (tuple(("dense_progress", s, .28, 10.) for s in range(58601,58605))
                 + tuple(("ramp_merge", s, .14, 9.) for s in range(58605,58609))
                 + tuple(c for c in NEW if c[1] in REGRESSION))
        from r2_reachability import entry_report
        REGRESSION = tuple(c[1] for c in cases)
        cases += (tuple(("dense_progress", s, .28, 10.) for s in range(58701,58704))
                  + tuple(("ramp_merge", s, .14, 9.) for s in range(58704,58706)))
        modes = ("shadow", "pursuit")
    report = dict(schema="r2_low_speed_v1" if low_speed else "r2_ablation_v1", model_hashes=model_hashes, exploratory=True,
                  cases=cases, pairs=[], training=False, reserved_access=False)
    output = args.workspace/("r2_low_speed.json" if low_speed else "r2_ablation.json")
    if replication:
        report["schema"] = "r2_reachability_v1"
        output = args.workspace/"r2_reachability.json"
    write(output, report)
    for scene, seed, density, speed in cases:
        request = custom_request("101", scene, traffic_density=density, target_speed=speed,
                                 max_steps=420, seed_start=seed, episode_count=1)
        pair = dict(scene=scene, seed=seed, paired=True, safety_regression=False, inactive=[])
        report["pairs"].append(pair)
        for arm in modes:
            if not replication and arm != "shadow" and not pair["shadow"]["trigger_steps"][arm]:
                pair["inactive"].append(arm)
                continue
            label = f"ablation-{scene}-{seed}-{arm}"
            run = run_one(label, True, args, request, hazard_response=True, steering_blend=.45,
                          lc3_max_duration_s=10., lc3_longitudinal_assist=True,
                          reference_probe=True, timing_probe=True, ablation=arm)
            data = json.loads((args.workspace/label/SCENE_FILE).read_text(encoding="utf-8"))
            frames = data["episodes"][0]["frames"]
            summary = summarize(frames, run["lc3_transitions"],
                                LC3Config(max_duration_s=10.), request.get("simulation_dt_s", .1))
            steps = {m: [f["step"] for f in frames if m in (f.get("timing_decision") or {}).get("triggers", [])]
                     for m in modes[1:]}
            for mode in ARMS[1:] + ("conditional","pursuit"):
                steps[mode] = [row["selected"] for row in summary["attempts"]]
            if replication:
                pair["group"] = "regression" if seed in REGRESSION else "new"
                check_isolation(frames)
                summary["by_attempt"] = breakdown(frames, summary["attempts"])
                summary["entry_reports"] = [
                    entry_report(frames, row, LC3Config(max_duration_s=10.), request.get("simulation_dt_s",.1))
                    for row in summary["by_attempt"]]
            if low_speed or replication:
                require(not summary["deferred_frames"], "unexpected timing veto")
                summary["low_speed"] = audit_low_speed(frames)
            pair[arm] = dict(summary, label=label, scene_sha256=run["scene_sha256"],
                             collisions=run["collisions"], out_of_road=run["out_of_road"],
                             dynamics=arm_dynamics(args.workspace, label, request), trigger_steps=steps)
            if arm in ARMS[1:] + ("conditional","pursuit"):
                plans = [x["lc3_pre_step"]["provenance"].get("coordination") for x in frames]
                plans = [x for x in plans if x]
                pair[arm]["plan_counts"] = dict(total=len(plans),
                    shortened=sum(x["planned_m"] < x["nominal_m"] for x in plans),
                    pedal_changes=sum(x["planned_pedal"] != x["original_pedal"] for x in plans),
                    slow=sum(x["speed_mps"] < .5 for x in plans))
            if arm == "shadow":
                control = run
                require(not summary["deferred_frames"], "shadow changed selection")
            else:
                matched = (compare_reset_inputs(control["reset_order"], run["reset_order"])["identical"]
                           and control["initial_ego"] == run["initial_ego"]
                           and control["first_model_action"] == run["first_model_action"]
                           and steps[arm][:1] == pair["shadow"]["trigger_steps"][arm][:1])
                regression = any(run[k] > control[k] for k in ("collisions", "out_of_road"))
                pair[arm].update(paired=matched, safety_regression=regression,
                                 lost_completions=max(0,pair["shadow"]["completions"]-summary["completions"]))
                pair["paired"] &= matched
                pair["safety_regression"] |= regression
            write(output, report)
        write(output, report)
    require(all(p["paired"] and not p["safety_regression"] for p in report["pairs"]),
            "timing experiment unmatched or safety regression")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--engine",type=Path,required=True)
    parser.add_argument("--models",type=Path,required=True)
    parser.add_argument("--workspace",type=Path,required=True)
    parser.add_argument("--discovery",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    check_source(args.engine)
    model_hashes=check_models(args.models)
    discovery=json.loads(args.discovery.read_text(encoding="utf-8"))
    selected=select_directional_leads(discovery)
    require(bool(selected),"no eligible directional scenario lead found; retain discovery negatives")
    executed={}
    controls={}
    for side,row in selected.items():
        request=extend_replay_request(row)
        scene=row["scene"]
        seed=row["seed"]
        label=f"direction-paired-{side}-{scene}-{seed}"
        baseline=run_one(label+"-baseline",False,args,request)
        controls[side]=(request,baseline)
        executed[side]=run_candidate(args,row,side,request,baseline,DIRECTIONAL_STEERING_BLEND)
    report={
        "schema":"r1_stage_b_directional_paired_replay_v1",
        "classification":"selected-seed exploratory paired replay of LC3 plus hazard response; not maneuver or release acceptance",
        "selection_rule":"maximum predeclared LC-2 eligible-frame count per direction; tie-break by scene then seed",
        "paired_replay_max_steps":PAIRED_REPLAY_MAX_STEPS,
        "directional_steering_blend":DIRECTIONAL_STEERING_BLEND,
        "directional_max_duration_s":DIRECTIONAL_MAX_DURATION_S,
        "directional_longitudinal_assist":True,
        "horizon_policy":"paired replay extends the discovered seed to allow a complete maneuver/return window; baseline and candidate use identical request; no acceptance threshold is relaxed",
        "model_hashes":model_hashes,
        "selected_leads":{side:{"scene":row["scene"],"seed":row["seed"],
                                "eligible_frames":row["summary"][side+"_eligible_frames"]}
                         for side,row in selected.items()},
        "directional_results":executed,
        "limitations":[
            "at most one seed selected per direction; no repeatability claim",
            "discovery uses its fixed 300-step horizon; paired replay extends to 420 steps solely to avoid truncating post-completion return evidence",
            "LC-2 eligibility at discovery time is not proof of safety",
            "LC-3 plus hazard response does not force the requested direction; zero applied steps is a valid negative result",
            "directional replay uses a predeclared 0.45 blend, 10 s outbound window and bounded longitudinal progress assist gated by target gap, occupied-lane front, verified successors and clear cut-in shadow; completion/gap thresholds remain unchanged",
            "transition labels must be cross-checked against applied-action traces and lane identities",
            "collision/off-road non-regression is necessary but not sufficient for safety"
        ],
        "training":False,"reserved_access":False,
    }
    write(args.output,report)
    print(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False))
    probe=run_steering_probe(args,selected,controls,executed,model_hashes)
    opposition=run_opposition_probe(args,selected,controls,probe)
    survey=run_left_survey(args,discovery,executed,model_hashes)
    reference=run_reference_probe(args,selected,controls,executed,model_hashes)
    cubic = {side: pair["probe"] for side, pair in reference["directions"].items()}
    reentry = run_reference_probe(args,selected,controls,cubic,model_hashes,reentry=True)
    coast=run_coast_probe(args,survey)
    run_timing_pairs(args, model_hashes, replication=True)
    if set(reentry["directions"]) != {"left","right"} or any(
            d["safety_regression_vs_primary"] or d["probe"]["safety_regression_vs_baseline"]
            for d in reentry["directions"].values()):
        raise SystemExit("re-entry comparison incomplete or safety regression")
    if set(reference["directions"])!={"left","right"} or any(
            d["safety_regression_vs_primary"] or d["probe"]["safety_regression_vs_baseline"]
            for d in reference["directions"].values()):
        raise SystemExit("reference comparison incomplete or safety regression")
    if any(not row["paired"] or row["comparison"]["safety_regression_vs_baseline"] for row in coast):
        raise SystemExit("coast comparison detected invalid pair or safety regression")
    if any(row["safety_regression_vs_baseline"] for row in executed.values()):
        raise SystemExit("directional paired replay detected collision/off-road regression")
    if any(row["probe"]["safety_regression_vs_baseline"] for row in probe["directions"].values()):
        raise SystemExit("separate steering sensitivity detected collision/off-road regression")
    if any(row["limited"]["safety_regression_vs_baseline"] for row in opposition["directions"].values()):
        raise SystemExit("approach probe detected collision/off-road regression")
    if any(not pair["paired_initial_state"] or pair["safety_regression_vs_baseline"] for pair in survey["pairs"]):
        raise SystemExit("left return survey detected invalid pair or collision/off-road regression")


if __name__=="__main__":
    main()
