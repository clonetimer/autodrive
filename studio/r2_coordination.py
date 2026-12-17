"""Exploratory MetaDrive outbound tracking only. Inputs are previous-step observations."""
import math


def coordinate(receipt, reference, pedal, meta, config, dt, mode="coordinate"):
    if mode not in ("coordinate","steering_only","support_only","conditional"):
        raise ValueError("unknown coordination mode")
    if (receipt.get("state") not in ("change_left", "change_right")
            or receipt.get("current_lane_id") == receipt.get("target_lane_id")
            or receipt.get("hazard_clear") is not True):
        return reference, pedal
    v, elapsed, target = (receipt.get(k) for k in ("ego_speed_mps", "elapsed_s", "target_speed_mps"))
    if not all(type(x) in (int, float) and math.isfinite(x) and x >= 0
               for x in (v, elapsed, target, dt)) or not dt or not target:
        return reference, pedal
    seconds = config.max_duration_s - elapsed - dt * config.completion_stable_frames
    if seconds <= 0:
        return reference, pedal
    offset = receipt["tracking_errors"]["lateral_error_m"]
    nominal = reference["length_m"]
    # Keep the cubic's 6 m floor and at least three longitudinal metres per lateral metre.
    length = min(nominal, max(6., 3.*abs(offset), v*seconds))
    weight = receipt.get("recovery_weight", 0.) if mode == "conditional" else 1.
    if mode == "conditional":
        length = nominal + weight*(length-nominal)
    goal = min(target, nominal/seconds)
    slope = reference["slope"]
    q = 3*offset/length**2 - 2*slope/length
    c = (slope*length - 2*offset)/length**3
    curvature = 2*q/(1+slope*slope)**1.5
    result = dict(reference, length_m=length, quadratic=q, cubic=c, curvature_per_m=curvature,
                  steering=max(-.35, min(.35, 4*curvature)))
    if mode == "support_only":
        result, length = reference, nominal
    original = pedal
    if (mode not in ("steering_only","conditional") and meta.get("longitudinal_assist_applied") and
            meta.get("longitudinal_assist_reason") == "gap_and_shadow_clear_speed_support"):
        base = meta["original_longitudinal"]
        pedal = min(original, max(base, 0., .04*(goal-v)))
        meta.update(final_longitudinal=pedal, longitudinal_assist_applied=pedal > base,
                    longitudinal_source="coordinated_support" if pedal > base else "original_model_action")
    meta["coordination"] = dict(mode=mode, recovery_weight=weight, remaining_s=seconds, speed_goal_mps=goal, nominal_m=nominal,
                                planned_m=length, original_pedal=original, planned_pedal=pedal,
                                nominal_steering=reference["steering"], speed_mps=v)
    return result, pedal


def recovery_weight(frames, dt):
    """Use only the last half-second of completed actions in this outbound attempt."""
    if not math.isfinite(dt) or dt <= 0:
        return 0.
    count = math.ceil(.5/dt)
    history = frames[-count-1:]
    if len(history) != count+1:
        return 0.
    start = history[0]["lane_change_lc3_candidate"]
    if start["state"] not in ("change_left","change_right"):
        return 0.
    speed = history[0]["ego"]["speed"]
    if not math.isfinite(speed) or speed < 0:
        return 0.
    for frame in history[1:]:
        c = frame["lane_change_lc3_candidate"]
        v = frame["ego"]["speed"]
        if (c["state"] != start["state"] or c["target_lane_id"] != start["target_lane_id"]
                or frame["hazard_response_pre_step"]["applied"] or frame["action"][1] < 0
                or not math.isfinite(v) or v < speed):
            return 0.
        speed = v
    return min(1.,speed/.5)
