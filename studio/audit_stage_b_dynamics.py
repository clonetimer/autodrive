"""B5.1 physical dynamics and progress audit for paired Stage-B episodes.

Metrics are derived from recorded MetaDrive frames. Normalized pedal is never
reported as acceleration; acceleration and jerk come from measured speed.
The route field is a moving local horizon, so world-position path length and
environment route-completion delta are reported separately.
"""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def route_projection(point, route):
    """Return nearest local route station and tangent angle for this frame only."""
    best_distance2 = None
    best_station = None
    best_angle = None
    cumulative = 0.0
    for a, b in zip(route, route[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length2 = dx * dx + dy * dy
        length = math.sqrt(length2)
        if length <= 1e-9:
            continue
        u = max(0.0, min(1.0, ((point[0]-a[0])*dx + (point[1]-a[1])*dy) / length2))
        px, py = a[0] + u*dx, a[1] + u*dy
        distance2 = (point[0]-px)**2 + (point[1]-py)**2
        if best_distance2 is None or distance2 < best_distance2:
            best_distance2 = distance2
            best_station = cumulative + u * length
            best_angle = math.atan2(dy, dx)
        cumulative += length
    return (best_station, best_angle) if best_distance2 is not None else (None, None)


def rms(values):
    return math.sqrt(sum(v*v for v in values) / len(values)) if values else None


def summarize_actor_association(frames):
    """Report exact-lane actor assignment coverage without treating unknown as empty."""
    result = {
        "topology_unknown_frames": 0,
        "native_inventory_unknown_frames": 0,
        "left": {"known_lane_frames": 0, "no_adjacent_lane_frames": 0, "unknown_frames": 0,
                 "raw_exact_lane_actor_samples": 0, "assigned_actor_samples": 0,
                 "unmatched_raw_actor_samples": 0, "unmatched_actor_frames": 0,
                 "observation_count_unknown_frames": 0},
        "right": {"known_lane_frames": 0, "no_adjacent_lane_frames": 0, "unknown_frames": 0,
                  "raw_exact_lane_actor_samples": 0, "assigned_actor_samples": 0,
                  "unmatched_raw_actor_samples": 0, "unmatched_actor_frames": 0,
                  "observation_count_unknown_frames": 0},
        "interpretation": "Exact native-lane assignment coverage only. Connected predecessor/successor segments are not proven covered; unknown is not equivalent to an empty lane."
    }
    for frame in frames:
        topology = frame.get("lane_topology") or {}
        inventory = frame.get("native_traffic_diagnostic") or {}
        raw = inventory.get("native_traffic_lanes")
        if topology.get("status") != "available":
            result["topology_unknown_frames"] += 1
        if not isinstance(raw, list):
            result["native_inventory_unknown_frames"] += 1
        raw = raw if isinstance(raw, list) else []
        observation = frame.get("lane_change_observation_v5") or {}
        for side in ("left", "right"):
            metrics = result[side]
            lane = topology.get(side)
            if topology.get("status") != "available" or not isinstance(inventory.get("native_traffic_lanes"), list):
                metrics["unknown_frames"] += 1
                continue
            if lane is None:
                metrics["no_adjacent_lane_frames"] += 1
                continue
            lane_id = lane.get("lane_id")
            assigned = lane.get("assigned_vehicle_ids")
            if not isinstance(lane_id, list) or not isinstance(assigned, list):
                metrics["unknown_frames"] += 1
                continue
            lane_key = json.dumps(lane_id, separators=(",", ":"))
            raw_ids = {
                item.get("vehicle_id") for item in raw
                if isinstance(item, dict) and item.get("vehicle_id")
                and isinstance(item.get("lane_id"), list)
                and json.dumps(item["lane_id"], separators=(",", ":")) == lane_key
            }
            assigned_ids = {str(value) for value in assigned if value}
            unmatched = raw_ids - assigned_ids
            metrics["known_lane_frames"] += 1
            metrics["raw_exact_lane_actor_samples"] += len(raw_ids)
            metrics["assigned_actor_samples"] += len(assigned_ids)
            metrics["unmatched_raw_actor_samples"] += len(unmatched)
            if unmatched:
                metrics["unmatched_actor_frames"] += 1
            side_observation = observation.get(side) or {}
            if type(side_observation.get("observed_same_lane_actor_count")) is not int:
                metrics["observation_count_unknown_frames"] += 1
    return result


def summarize_frames(frames):
    require(isinstance(frames, list) and len(frames) >= 2, "at least two recorded frames are required")
    times, speeds, lateral_velocities, steer, positions, route_completions = [], [], [], [], [], []
    interventions = 0
    intervention_flags = []
    for frame in frames:
        t = frame.get("time")
        ego = frame.get("ego") or {}
        speed, yaw = ego.get("speed"), ego.get("yaw")
        x, y = ego.get("x"), ego.get("y")
        require(finite(t) and finite(speed) and speed >= 0 and finite(yaw)
                and finite(x) and finite(y), "frame time/ego pose/speed missing or non-finite")
        times.append(float(t)); speeds.append(float(speed))
        positions.append((float(x), float(y)))
        action = frame.get("action")
        if isinstance(action, list) and action and finite(action[0]):
            steer.append(float(action[0]))
        else:
            steer.append(None)
        route = frame.get("route")
        if isinstance(route, list) and len(route) >= 2:
            _, tangent = route_projection((float(x), float(y)), route)
            lateral_velocities.append(float(speed) * math.sin(float(yaw)-tangent)
                                      if tangent is not None else None)
        else:
            lateral_velocities.append(None)
        completion = frame.get("route_completion")
        route_completions.append(float(completion) if finite(completion) else None)
        hazard = frame.get("hazard_response_pre_step") or {}
        applied = hazard.get("applied") is True
        interventions += int(applied)
        intervention_flags.append(applied)
    dts = [b-a for a,b in zip(times,times[1:])]
    require(all(finite(dt) and dt > 0 for dt in dts), "frame timestamps must be strictly increasing")
    accelerations = [(speeds[i+1]-speeds[i])/dts[i] for i in range(len(dts))]
    jerks = [(accelerations[i+1]-accelerations[i]) /
             ((dts[i]+dts[i+1])/2) for i in range(len(accelerations)-1)]
    lateral_accels = [(lateral_velocities[i+1]-lateral_velocities[i])/dts[i]
                      for i in range(len(dts))
                      if lateral_velocities[i] is not None and lateral_velocities[i+1] is not None]
    steering_rates = [(steer[i+1]-steer[i])/dts[i]
                      for i in range(len(dts)) if steer[i] is not None and steer[i+1] is not None]
    valid_completion = [v for v in route_completions if finite(v)]
    ordered_speeds = sorted(speeds)
    p10 = ordered_speeds[max(0, math.ceil(0.10*len(ordered_speeds))-1)]
    median_speed = (ordered_speeds[(len(ordered_speeds)-1)//2] + ordered_speeds[len(ordered_speeds)//2]) / 2
    duration = times[-1]-times[0]
    segment_distances = [math.hypot(positions[i+1][0]-positions[i][0],
                                    positions[i+1][1]-positions[i][1])
                         for i in range(len(positions)-1)]
    cumulative_distance = [0.0]
    for distance in segment_distances:
        cumulative_distance.append(cumulative_distance[-1] + distance)
    time_to_10m_travel = next((times[i]-times[0] for i, distance in enumerate(cumulative_distance)
                               if distance >= 10.0), None)
    intervention_duration = sum(dt for dt, applied in zip(dts, intervention_flags[:-1]) if applied)
    route_delta = (valid_completion[-1]-valid_completion[0]
                   if len(valid_completion)==len(route_completions) else None)
    actor_association = summarize_actor_association(frames)
    return {
        "actor_association_coverage": actor_association,
        "frames": len(frames), "duration_s": duration,
        "mean_speed_mps": sum(speeds)/len(speeds), "median_speed_mps": median_speed, "p10_speed_mps": p10,
        "min_speed_mps": min(speeds), "max_speed_mps": max(speeds),
        "stopped_time_fraction": sum(dt for dt,s in zip(dts,speeds[:-1]) if s < 0.5)/duration,
        "ego_path_length_m": cumulative_distance[-1], "time_to_10m_travel_s": time_to_10m_travel,
        "route_completion_start": valid_completion[0] if len(valid_completion)==len(route_completions) else None,
        "route_completion_end": valid_completion[-1] if len(valid_completion)==len(route_completions) else None,
        "route_completion_delta": route_delta,
        "mean_acceleration_mps2": sum(accelerations)/len(accelerations) if accelerations else None,
        "max_acceleration_mps2": max(accelerations) if accelerations else None,
        "max_deceleration_mps2": min(accelerations) if accelerations else None,
        "mean_abs_longitudinal_jerk_mps3": sum(abs(v) for v in jerks)/len(jerks) if jerks else None,
        "rms_longitudinal_jerk_mps3": rms(jerks),
        "max_abs_lateral_acceleration_mps2": max((abs(v) for v in lateral_accels), default=None),
        "max_abs_steering_rate_per_s": max((abs(v) for v in steering_rates), default=None),
        "hazard_intervention_steps": interventions, "hazard_intervention_duration_s": intervention_duration,
        "metric_notes": [
            "acceleration and jerk are finite differences of measured ego speed",
            "normalized pedal is not interpreted as acceleration",
            "lateral acceleration is estimated relative to the per-frame local route tangent; it is not a tire-force measurement",
            "ego path length is cumulative world-position displacement and includes lateral motion",
            "route_completion_delta is the environment-provided route progress measure",
            "the recorded route is a moving local horizon; per-frame route station differences are not valid episode progress",
            "missing route-completion or steering samples remain unavailable"
        ]
    }


def audit(workspace, receipt):
    require(receipt.get("schema") == "r1_studio_lc3_pre_step_paired_smoke_v2",
            "unexpected paired smoke receipt schema")
    results=[]
    for pair in receipt.get("pairs", []):
        scene=pair["request"]["scene"]
        seed=pair["request"]["profile"]["seeds"][0]
        arms={}
        for arm, suffix in (("baseline","disabled"),("lc3_only","enabled"),("lc3_hazard","hazard")):
            label=f"{scene}-{seed}-{suffix}"
            path=Path(workspace)/label/"scene_record.json"
            require(path.is_file(), f"missing scene archive: {path}")
            data=json.loads(path.read_text(encoding="utf-8"))
            episodes=data.get("episodes")
            require(isinstance(episodes,list) and len(episodes)==1, f"expected one episode in {path}")
            arms[arm]=summarize_frames(episodes[0].get("frames"))
        baseline=arms["baseline"]
        candidate=arms["lc3_hazard"]
        compare_keys=("mean_speed_mps","ego_path_length_m","route_completion_delta",
                      "stopped_time_fraction","rms_longitudinal_jerk_mps3")
        deltas={}
        for key in compare_keys:
            left,right=candidate.get(key),baseline.get(key)
            deltas[key+"_delta_vs_baseline"]=(left-right if finite(left) and finite(right) else None)
        results.append({"scene":scene,"seed":seed,"arms":arms,
                        "lc3_hazard_vs_baseline":deltas})
    require(bool(results), "paired receipt contains no scenes")
    return {
        "schema":"r1_studio_stage_b_dynamics_audit_v1",
        "classification":"exploratory_dynamics_diagnostic_not_release_acceptance",
        "scenes":results,
        "interpretation":"Compare the enhanced LC3+hazard candidate with its same-seed baseline. Keep LC3-only as an explicit negative control; do not hide its regression or use it as the enhanced candidate.",
        "limitations":["fixed exploratory seeds only","no generalized safety claim","ego path length includes lateral motion and is not route progress","route completion is environment-provided","comfort estimates require validated simulator sampling"]
    }


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--workspace",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    report=audit(args.workspace,json.loads(args.receipt.read_text(encoding="utf-8")))
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
