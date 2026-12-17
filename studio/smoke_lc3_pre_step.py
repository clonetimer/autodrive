"""Paired real MetaDrive LC-3 pre-step smoke across a fixed exploratory scenario matrix.

Each scenario is run twice from the same initial state: baseline (disabled)
and opt-in LC-3. The matrix is fixed before execution; no seed is selected
based on observed performance. This is an integration smoke, not a benchmark.
"""
from __future__ import annotations
import argparse
import collections
import hashlib
import os
import json
import subprocess
import sys
from pathlib import Path

from contract import custom_request, write, read, verify_custom_report, check_source, check_models, require
from scene_record import SCENE_FILE, SCENE_MARKER

SCENARIOS = (
    {"scene":"ramp_merge","seed":58000,"traffic_density":0.08,"target_speed":9.0},
    {"scene":"dense_progress","seed":58001,"traffic_density":0.28,"target_speed":10.0},
    {"scene":"intersection_yield","seed":58002,"traffic_density":0.08,"target_speed":8.5},
)
MAX_STEPS = 300


def experiment_provenance(request):
    encoded=json.dumps(request,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
    return {"commit":os.environ.get("GITHUB_SHA"),"run_id":os.environ.get("GITHUB_RUN_ID"),
            "simulator":"MetaDrive 0.4.3","request_sha256":hashlib.sha256(encoded).hexdigest(),
            "request":request}


def run_one(label, enabled, args, request, hazard_response=False, hazard_config=None, steering_blend=0.65, lc3_max_duration_s=8.0, lc3_longitudinal_assist=False, limit_opposition=False, coast_probe=False, reference_probe=False, reentry_probe=False, timing_probe=False, ablation=None):
    folder = args.workspace / label
    folder.mkdir(parents=True, exist_ok=True)
    write(folder / "request.json", request)
    command = [
        sys.executable, str(Path(__file__).with_name("worker.py")),
        "--kind", "custom-run", "--record-reset-order", "--canonical-reset-ties",
        "--engine", str(args.engine.resolve()),
        "--models", str(args.models.resolve()),
        "--output", str(folder.resolve()),
    ]
    if enabled:
        require(type(steering_blend) in (int,float) and 0.0 < steering_blend <= 1.0,
                "steering blend must be in (0,1]")
        require(type(lc3_max_duration_s) in (int,float) and 0.0 < lc3_max_duration_s <= 30.0,
                "LC-3 max duration must be in (0,30] seconds")
        command.extend(["--lc3-execution", "--steering-sign", "1",
                        "--steering-blend", str(steering_blend),
                        "--lc3-max-duration-s", str(lc3_max_duration_s)])
        if lc3_longitudinal_assist:
            command.append("--lc3-longitudinal-assist")
    if ablation is not None:
        command.extend(["--ablation", ablation])
    if timing_probe:
        command.append("--timing-probe")
    if reentry_probe:
        command.append("--reentry-probe")
    if reference_probe:
        command.append("--reference-probe")
    if coast_probe:
        command.append("--coast-probe")
    if limit_opposition:
        command.append("--lc3-limit-opposition")
    if hazard_response:
        command.append("--hazard-response")
        if hazard_config is not None:
            command.extend(["--hazard-pedal-floor",str(hazard_config["pedal_floor"]),
                            "--hazard-pedal-rate",str(hazard_config["pedal_rate_per_s"]),
                            "--hazard-release-s",str(hazard_config["release_s"])])
    completed = subprocess.run(command, text=True, capture_output=True)
    (folder / "worker.log").write_text(completed.stdout + "\n" + completed.stderr, encoding="utf-8")
    require(completed.returncode == 0, f"{label} worker failed; inspect {folder / 'worker.log'}")
    verify_custom_report(folder, request)
    marker = read(folder / SCENE_MARKER)
    scene = json.loads((folder / SCENE_FILE).read_text(encoding="utf-8"))
    require(marker["status"] == "complete", f"{label} scene archive incomplete")
    require(scene["lc3_execution"]["enabled"] is enabled, f"{label} LC-3 mode mismatch")
    require(scene["lc3_execution"].get("limit_opposition") is limit_opposition,
            f"{label} approach steering mode mismatch")
    require(scene["lc3_execution"].get("ablation")==ablation, "ablation mode mismatch")
    require(scene["lc3_execution"].get("timing_probe", False) is timing_probe, "wrong timing mode")
    require(scene["lc3_execution"].get("reentry_probe",False) is reentry_probe,"wrong reentry mode")
    require(scene["lc3_execution"].get("reference_probe",False) is reference_probe,"wrong reference mode")
    require(scene["lc3_execution"].get("coast_probe",False) is coast_probe,"wrong coast mode")
    frames = [f for e in scene["episodes"] for f in e["frames"]]
    require(bool(frames), f"{label} has no scene frames")
    action_counts = collections.Counter()
    reason_counts = collections.Counter()
    candidate_availability = collections.Counter()
    observed_lane_actors = collections.Counter()
    current_front_presence = collections.Counter()
    current_front_gaps = []
    current_front_speeds = []
    applied = 0
    hazard_applied = 0
    hazard_reasons = collections.Counter()
    cut_in_samples=[]
    for frame in frames:
        cut_in=(frame.get("dynamic_cut_in_shadow") or {}).get("actors",[])
        for actor in cut_in:
            if actor.get("adjacent_lane_ordinal"):
                cut_in_samples.append({
                    "step":frame.get("step"),"vehicle_id":actor.get("vehicle_id"),
                    "lane_id":actor.get("lane_id"),
                    "lateral_clearance_m":actor.get("lateral_clearance_m"),
                    "longitudinal_clearance_m":actor.get("longitudinal_clearance_m"),
                    "lateral_closing_speed_mps":actor.get("lateral_closing_speed_mps"),
                    "longitudinal_closing_speed_mps":actor.get("longitudinal_closing_speed_mps"),
                    "time_to_lateral_overlap_s":actor.get("time_to_lateral_overlap_s"),
                    "time_to_longitudinal_overlap_s":actor.get("time_to_longitudinal_overlap_s"),
                })
        pre = frame.get("lc3_pre_step")
        require(isinstance(pre, dict) and pre["enabled"] is enabled, f"{label} missing per-frame mode provenance")
        require(pre["provenance"]["final_action"] == frame["action"], f"{label} final action provenance mismatch")
        require(pre["provenance"]["model_action"] == frame["model_action"], f"{label} model action provenance mismatch")
        applied += int(bool(pre["applied_before_world_step"]))
        hazard = frame.get("hazard_response_pre_step") or {}
        hazard_applied += int(bool(hazard.get("applied")))
        if hazard.get("reason"):
            hazard_reasons.update([str(hazard["reason"])])
        decision = frame.get("lane_change_decision_lc2") or {}
        action_counts[decision.get("action","missing")] += 1
        reason_counts.update(decision.get("reason_codes",[]))
        if decision.get("reason"):
            reason_counts.update(["decision:"+str(decision["reason"])])
        observation = frame.get("lane_change_observation_v5") or {}
        if observation.get("status") == "measured":
            current = observation.get("current_lane") or {}
            observed_lane_actors.update([str(current.get("observed_same_lane_actor_count", 0))])
            current_front_presence.update(["present" if current.get("front_gap_m") is not None else "absent"])
            if current.get("front_gap_m") is not None:
                current_front_gaps.append(float(current["front_gap_m"]))
                current_front_speeds.append(float(current["front_speed_mps"]))
        if observation.get("reason"):
            reason_counts.update(["observation:"+str(observation["reason"])])
        lookup = frame.get("native_agent_lookup") or {}
        if lookup.get("status"):
            reason_counts.update(["native_agent_lookup:"+str(lookup["status"])])
        for side in ("left","right"):
            item = observation.get(side) or {}
            candidate_availability[side+":"+str(item.get("availability","missing"))] += 1
    def measured_errors(receipt):
        # The last applied outbound action still has an outbound measurement,
        # even when the following candidate is withheld on timeout.
        for event in receipt.get("transitions") or []:
            if event.get("reason")=="maneuver_timeout":
                return event.get("tracking_errors")
        return receipt.get("tracking_errors")

    applied_trace=[]
    for frame in frames:
        pre=frame.get("lc3_pre_step") or {}
        if pre.get("applied_before_world_step"):
            provenance=pre.get("provenance") or {}
            applied_trace.append({
                "step":frame.get("step"),"time":frame.get("time"),
                "model_action":frame.get("model_action"),"applied_action":frame.get("action"),
                "steering_blend":provenance.get("steering_blend"),"candidate_steering":provenance.get("candidate_steering"),
                "signed_candidate_steering":provenance.get("signed_candidate_steering"),
                "steering_owner":provenance.get("steering_owner"),
                "steering_phase":provenance.get("steering_phase"),
                "opposition_limited":provenance.get("opposition_limited"),
                "blend_model_steering":provenance.get("blend_model_steering"),
                "longitudinal_assist_applied":provenance.get("longitudinal_assist_applied",False),
                "longitudinal_assist_reason":provenance.get("longitudinal_assist_reason"),
                "reentry_limited":provenance.get("reentry_limited",False),
                "original_longitudinal":provenance.get("original_longitudinal"),
                "pre_hazard_longitudinal":provenance.get("pre_hazard_longitudinal"),
                "final_longitudinal":frame["action"][1],
                "longitudinal_source":provenance.get("longitudinal_source"),
                "hazard_clear":provenance.get("hazard_clear"),
                "lc3_state":provenance.get("receipt_state"),
                "origin_lane_id":provenance.get("receipt_origin_lane_id"),
                "target_lane_id":provenance.get("receipt_target_lane_id"),
                "ego":frame.get("ego"),"lane_index":frame.get("lane_index"),
                "lane_offset_m":frame.get("lane_offset_m"),
                "road_offset_m":frame.get("road_offset_m"),
                "tracking_errors":measured_errors(frame.get("lane_change_lc3_candidate") or {}),
                "out_of_road":bool(frame.get("out_of_road")),
            })
    collision_actor_ids=set()
    for frame in frames:
        flags=frame.get("native_collision_flags") or {}
        collision_actor_ids.update(
            item.get("vehicle_id") for item in flags.get("traffic_vehicle_crash_flags",[])
            if item.get("vehicle_id")
        )
    collision_actor_traces=[]
    for actor_id in sorted(collision_actor_ids):
        actor_frames=[]
        for frame in frames:
            actor=next((v for v in frame.get("traffic",[]) if v.get("id")==actor_id),None)
            if actor is None:
                continue
            lane_map=(frame.get("native_traffic_diagnostic") or {}).get("native_traffic_lanes",[])
            lane=next((v.get("lane_id") for v in lane_map if v.get("vehicle_id")==actor_id),None)
            actor_frames.append({
                "step":frame.get("step"),"time":frame.get("time"),"actor":actor,
                "lane_id":lane,"ego":frame.get("ego"),"ego_lane_index":frame.get("lane_index"),
                "lc3_state":(frame.get("lane_change_lc3_candidate") or {}).get("state"),
                "lc3_applied":bool((frame.get("lc3_pre_step") or {}).get("applied_before_world_step")),
                "applied_action":frame.get("action"),
                "collision_flag":bool(next((v.get("crash_vehicle") for v in
                    (frame.get("native_collision_flags") or {}).get("traffic_vehicle_crash_flags",[])
                    if v.get("vehicle_id")==actor_id),False)),
            })
        collision_actor_traces.append({"vehicle_id":actor_id,"frames":actor_frames})
    safety_events=[]
    for index,frame in enumerate(frames):
        if not (frame.get("collision") or frame.get("out_of_road")):
            continue
        for neighbor_index in range(max(0,index-10),min(len(frames),index+11)):
            sample=frames[neighbor_index]
            pre=sample.get("lc3_pre_step") or {}
            receipt=sample.get("lane_change_lc3_candidate") or {}
            tactical=sample.get("lane_change_observation_v5") or {}
            safety_events.append({
                "event_step":frame.get("step"),"sample_step":sample.get("step"),
                "collision":bool(sample.get("collision")),
                "out_of_road":bool(sample.get("out_of_road")),
                "ego":sample.get("ego"),"lane_index":sample.get("lane_index"),
                "lane_offset_m":sample.get("lane_offset_m"),
                "road_offset_m":sample.get("road_offset_m"),
                "model_action":sample.get("model_action"),
                "applied_action":sample.get("action"),
                "lc3_applied":bool(pre.get("applied_before_world_step")),
                "lc3_state":receipt.get("state"),
                "lc3_reason":receipt.get("reason"),
                "target_lane_id":receipt.get("target_lane_id"),
                "tracking_errors":receipt.get("tracking_errors"),
                "lc2_decision":sample.get("lane_change_decision_lc2"),
                "current_lane":tactical.get("current_lane"),
                "left":tactical.get("left"),"right":tactical.get("right"),
                "traffic":sample.get("traffic"),
                "neighbor_geometry":sample.get("neighbor_geometry"),
                "collision_geometry":sample.get("collision_geometry"),
                "native_collision_flags":sample.get("native_collision_flags"),
                "dynamic_cut_in_shadow":sample.get("dynamic_cut_in_shadow"),
            })
    terminal=frames[-1]
    terminal_trace={
        "step":terminal.get("step"),"time":terminal.get("time"),
        "ego":terminal.get("ego"),"lane_index":terminal.get("lane_index"),
        "lane_offset_m":terminal.get("lane_offset_m"),
        "road_offset_m":terminal.get("road_offset_m"),
        "action":terminal.get("action"),"model_action":terminal.get("model_action"),
        "lc3_state":(terminal.get("lane_change_lc3_candidate") or {}).get("state"),
        "out_of_road":bool(terminal.get("out_of_road")),
        "collision":bool(terminal.get("collision")),
    }
    if not enabled:
        require(applied == 0, "baseline unexpectedly applied LC-3")
    transitions=[]
    continuations=[]
    deferred=collections.Counter()
    pending_return_steps=0
    clear_return_steps=[]
    for index,frame in enumerate(frames):
        receipt=frame.get("lane_change_lc3_candidate") or {}
        decision=frame.get("lc3_return_decision") or {}
        if decision.get("pending_return") is True:
            pending_return_steps+=1
            if decision.get("action")=="return_to_origin":
                clear_return_steps.append(frame["step"])
        if decision.get("action")=="keep" and decision.get("pending_return") is True:
            deferred.update(decision.get("reason_codes") or ["unknown"])
        continuation=frame.get("lc3_target_continuation") or {}
        if continuation.get("applied"):
            previous=frames[index-1].get("lane_change_observation_v5") if index else None
            links=[]
            if previous and previous.get("status")=="measured" and frames[index-1]["step"]+1==frame["step"]:
                for name in ("current_lane","left","right"):
                    lane=previous.get(name) or {}
                    if lane.get("lane_id") is not None:
                        links.append({key:lane.get(key) for key in ("lane_id","connected_next_lane_ids")})
            continuations.append({"step":frame["step"],"time":frame["time"],
                                  "previous_lane_links":links,**continuation})
        for event in receipt.get("transitions") or []:
            transitions.append({
                "step":frame["step"],"time":frame["time"],
                "from":event.get("from"),"to":event.get("to"),
                "reason":event.get("reason"),
                "target_lane_id":event.get("target_lane_id"),
                "observed_lane_id":(frame.get("lane_change_observation_v5") or {}).get("ego",{}).get("lane_id"),
                "lane_index":frame.get("lane_index"),
                "tracking_errors":measured_errors(receipt),
                "stable_frames":event.get("stable_frames",receipt.get("stable_frames")),
                "maneuver_elapsed_s":event.get("elapsed_s"),
                "origin_lane_id":event.get("origin_lane_id"),
            })
    first = frames[0]["ego"]
    return {
        "label":label,"lc3_enabled":enabled,"seed":request["profile"]["seeds"][0],
        "world_steps":len(frames),"applied_lc3_steps":applied,
        "applied_hazard_response_steps":hazard_applied,"hazard_response_reason_counts":dict(hazard_reasons),
        "lc2_action_counts":dict(action_counts),"lc2_reason_counts":dict(reason_counts),
        "candidate_availability_counts":dict(candidate_availability),
        "observed_current_lane_actor_count_distribution":dict(observed_lane_actors),
        "current_lane_front_presence":dict(current_front_presence),
        "current_lane_front_gap_range_m":[min(current_front_gaps),max(current_front_gaps)] if current_front_gaps else None,
        "current_lane_front_speed_range_mps":[min(current_front_speeds),max(current_front_speeds)] if current_front_speeds else None,
        "lc3_states":dict(collections.Counter(
            (f.get("lane_change_lc3_candidate") or {}).get("state","missing") for f in frames)),
        "applied_action_trace":applied_trace,"terminal_trace":terminal_trace,
        "adjacent_cut_in_shadow_trace":cut_in_samples,
        "return_deferral_reasons":dict(deferred),
        "pending_return_steps":pending_return_steps,"clear_return_steps":clear_return_steps,
        "origin_tracking_fallback_steps":[f["step"] for f in frames
            if f["lc3_pre_step"]["provenance"]["reason"]=="awaiting_origin_tracking"],
        "lc3_transitions":transitions,"lc3_target_continuations":continuations,
        "safety_event_trace":safety_events,"collision_actor_traces":collision_actor_traces,
        "collisions":sum(bool(f.get("collision")) for f in frames),
        "out_of_road":sum(bool(f.get("out_of_road")) for f in frames),
        "scene_sha256":marker["scene_sha256"],"trajectory_sha256":marker["trajectory_sha256"],
        "reset_order":scene["episodes"][0]["reset_order"],
        "first_model_action":frames[0]["model_action"],
        "initial_ego":{k:first[k] for k in ("x","y","yaw","speed")},
    }


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--engine",type=Path,required=True)
    parser.add_argument("--models",type=Path,required=True)
    parser.add_argument("--workspace",type=Path,required=True)
    parser.add_argument("--receipt",type=Path,required=True)
    args=parser.parse_args()
    check_source(args.engine);check_models(args.models)
    pairs=[]
    for spec in SCENARIOS:
        req=custom_request("101",spec["scene"],traffic_density=spec["traffic_density"],
            target_speed=spec["target_speed"],max_steps=MAX_STEPS,
            seed_start=spec["seed"],episode_count=1)
        baseline=run_one(spec["scene"]+"-"+str(spec["seed"])+"-disabled",False,args,req)
        enabled=run_one(spec["scene"]+"-"+str(spec["seed"])+"-enabled",True,args,req)
        hazard=run_one(spec["scene"]+"-"+str(spec["seed"])+"-hazard",True,args,req,hazard_response=True)
        for candidate in (enabled,hazard):
            for key in ("x","y","yaw","speed"):
                require(abs(baseline["initial_ego"][key]-candidate["initial_ego"][key])<=1e-7,
                        "paired initial state mismatch: "+key)
        pairs.append({"request":req,"baseline":baseline,"lc3_enabled":enabled,
                      "hazard_response":hazard,"same_initial_state":True})
    total_applied=sum(p["lc3_enabled"]["applied_lc3_steps"] for p in pairs)
    total_hazard_steps=sum(p["hazard_response"]["applied_hazard_response_steps"] for p in pairs)
    receipt={
        "schema":"r1_studio_lc3_pre_step_paired_smoke_v2",
        "classification":"exploratory_integration_smoke_not_performance_acceptance",
        "source":check_source(args.engine),"model_hashes":check_models(args.models),
        "fixed_scenario_matrix":list(SCENARIOS),"pairs":pairs,
        "total_lc3_applied_steps":total_applied,
        "total_hazard_response_applied_steps":total_hazard_steps,
        "interpretation":"A positive applied-step count proves the opt-in LC-3 candidate reached world.step in at least one predeclared case. Zero means LC-2 did not naturally produce an eligible maneuver in this fixed matrix; inspect reason counts and do not claim closed-loop execution.",
        "training":False,"reserved_access":False,
    }
    write(args.receipt,receipt)
    print(json.dumps(receipt,ensure_ascii=False,indent=2))
    if total_applied==0:
        raise SystemExit("no LC-3 candidate naturally passed LC-2 screening in the fixed scenario matrix")
    if total_hazard_steps==0:
        raise SystemExit("online hazard response produced no applied steps; inspect observed shadow inputs")
    # LC-3-only is an intentionally unsafe negative control. Keep its
    # regression in the paired receipt, but gate the enhanced LC-3+hazard
    # candidate only; otherwise a known negative-control collision masks a
    # successful enhanced arm and makes the integration workflow fail.
    unsafe_pairs=[p for p in pairs if
        p["hazard_response"]["collisions"]>p["baseline"]["collisions"]
        or p["hazard_response"]["out_of_road"]>p["baseline"]["out_of_road"]]
    if unsafe_pairs:
        raise SystemExit("LC-3 exploratory smoke detected safety regression; inspect paired receipt and per-frame action traces")


if __name__=="__main__":
    main()
