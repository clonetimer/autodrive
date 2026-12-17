"""R2.1 shadow diagnostics. Never modify the simulated action or LC-2 decision."""
import math
from lane_change_controller import LC3Config
from lane_change_policy import DEFAULT_SCREENING
from r2_attempts import attempts


def forecast(receipt, observation, config, dt):
    """Two scenarios, not bounds. No future samples or outcome labels."""
    def unknown(reason):
        return dict(advice="unknown", reason=reason)

    def finite(*values):
        return all(type(x) in (int, float) and math.isfinite(x) for x in values)

    if not isinstance(receipt, dict) or not isinstance(observation, dict):
        return unknown("missing_inputs")
    lane = observation.get("current_lane")
    errors = receipt.get("tracking_errors")
    target = receipt.get("target_lane_id")
    if (observation.get("status") != "measured" or not isinstance(lane, dict)
            or not lane.get("lane_id") or lane["lane_id"] != receipt.get("current_lane_id")
            or not target or not isinstance(errors, dict)
            or receipt.get("state") not in ("change_left", "change_right")):
        return unknown("identity_or_tracking")
    if target == lane["lane_id"]:
        return unknown("already_in_target")
    speed = receipt.get("ego_speed_mps")
    elapsed = receipt.get("elapsed_s")
    offset = errors.get("lateral_error_m")
    if (not finite(speed, elapsed, offset, dt) or speed < 0 or elapsed < 0 or dt <= 0):
        return unknown("invalid_kinematics")
    # Same planning length as cubic_reference. A proxy, not a physical minimum.
    length = max(6., 5.5 * abs(offset))
    seconds = max(0., config.max_duration_s - elapsed - config.completion_stable_frames * dt)
    free = speed * seconds
    gap, lead = lane.get("front_gap_m"), lane.get("front_speed_mps")
    out = dict(reference_m=length, available_s=seconds, constant_speed_m=free,
               required_mean_mps=length / seconds if seconds else None)
    if not finite(gap, lead) or min(gap, lead) < 0:
        return dict(out, **unknown("missing_lead"))
    # Hypothetical continued following until the hold window. A faster lead can
    # open more space than the ego could cover at its present speed.
    space = max(0., gap + lead * seconds - DEFAULT_SCREENING["min_front_gap_m"])
    out.update(lead_space_m=space, speed_margin_m=free-length, space_margin_m=space-length)
    if not all(receipt.get(k) is True for k in (
            "target_gap_acceptable", "target_gap_measurements_complete", "hazard_clear")):
        return dict(out, **unknown("existing_screen"))
    if free < length and space < length:
        advice = "defer" if elapsed == 0 else "shortfall"
    elif space < length:
        advice = "lead_limited"
    elif free < length:
        advice = "speed_limited"
    else:
        advice = "both_cover"
    return dict(out, advice=advice)


def audit(frames, events, duration, dt):
    config = LC3Config(max_duration_s=duration)
    config.validate()
    predictions = {}
    effective = []
    for frame in frames:
        step = frame["step"]
        c = frame.get("lane_change_lc3_candidate") or {}
        if c.get("state") in ("change_left", "change_right"):
            predictions[step] = forecast(c, frame.get("lane_change_observation_v5"), config, dt)
        p = frame.get("lc3_pre_step", {}).get("provenance") or {}
        if "reentry_requested" in p and not math.isclose(
                p["reentry_requested"], p["pre_hazard_longitudinal"], abs_tol=1e-7):
            effective.append(step)
    rows = attempts(events)
    for row in rows:
        start = row["selected"]
        end = min(row.get(k, math.inf) for k in ("completed", "timeout_step", "cancelled_step"))
        row["selection"] = predictions[start]
        row["first_shortfall"] = next((i for i, p in predictions.items()
                                       if start < i < end and p["advice"] == "shortfall"), None)
    return dict(shadow_only=True, attempts=rows, effective_support_steps=effective,
                suggested_deferrals=sum(r["selection"]["advice"] == "defer" for r in rows),
                successful_attempts_flagged=sum(r["selection"]["advice"] == "defer"
                                                and r["outbound"] == "stable" for r in rows))
