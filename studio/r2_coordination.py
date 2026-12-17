"""Exploratory MetaDrive outbound tracking only. Inputs are previous-step observations."""
import math


def coordinate(receipt, reference, pedal, meta, config, dt, mode="coordinate"):
    if mode not in ("coordinate","steering_only","support_only"):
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
    if (mode != "steering_only" and meta.get("longitudinal_assist_applied") and
            meta.get("longitudinal_assist_reason") == "gap_and_shadow_clear_speed_support"):
        base = meta["original_longitudinal"]
        pedal = min(original, max(base, 0., .04*(goal-v)))
        meta.update(final_longitudinal=pedal, longitudinal_assist_applied=pedal > base,
                    longitudinal_source="coordinated_support" if pedal > base else "original_model_action")
    meta["coordination"] = dict(mode=mode, remaining_s=seconds, speed_goal_mps=goal, nominal_m=nominal,
                                planned_m=length, original_pedal=original, planned_pedal=pedal,
                                nominal_steering=reference["steering"], speed_mps=v)
    return result, pedal
