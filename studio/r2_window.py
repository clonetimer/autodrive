"""Constant-relative-speed window for isolated simulator proposals only."""
import math
from lane_change_policy import DEFAULT_SCREENING


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def project(side, gap, closing, duration):
    """First time either existing gap or TTC screen would become violated."""
    if not all(map(finite, (gap, closing, duration))) or gap < 0 or duration <= 0:
        return None
    floor = DEFAULT_SCREENING["min_" + side + "_gap_m"]
    ttc_floor = DEFAULT_SCREENING["min_" + side + "_ttc_s"]
    ttc = gap / closing if closing > 1e-6 else None
    end = gap - closing * duration
    until = None
    if closing > 0:
        until = (gap - floor) / closing
        if ttc is not None:
            until = min(until, ttc - ttc_floor)
    elif gap < floor:
        until = 0.
    return dict(side=side, gap_m=gap, closing_mps=closing, ttc_s=ttc,
                end_gap_m=end, end_ttc_s=None if ttc is None else max(0., ttc-duration),
                window_s=None if until is None else max(0., until),
                blocked=until is not None and until < duration)


def lane_key(value):
    if isinstance(value, (tuple, list)) and len(value) == 3:
        return tuple(map(str, value))
    return value


def predict(frame, side, target, budget, config, dt, offset=None):
    result = dict(blocked=False, projections=[], missing=[])
    if budget["advice"] == "unknown" or not target:
        return dict(result, missing=["longitudinal_budget"])
    measured = (frame.get("lane_change_candidates") or {}).get(side) or {}
    observed = (frame.get("lane_change_observation_v5") or {}).get(side) or {}
    speed = measured.get("ego_speed_along_lane_mps")
    if (measured.get("status") != "measured" or lane_key(measured.get("lane_id")) != lane_key(target)
            or lane_key(observed.get("lane_id")) != lane_key(target) or not finite(speed)):
        return dict(result, missing=["target_identity_or_speed"])
    # Reserve the full maneuver deadline when following space or speed is scarce.
    horizon = config.max_duration_s
    if budget["advice"] == "both_cover" and speed > 0:
        horizon = min(horizon, budget["reference_m"]/speed + config.completion_stable_frames*dt)
    result["duration_s"] = horizon

    def add(label, position, gap, closing):
        item = project(position, gap, closing, horizon)
        if item is None:
            result["missing"].append(label)
        else:
            result["projections"].append(dict(item, source=label))
            result["blocked"] |= item["blocked"]

    for position in ("front", "rear"):
        actor = measured.get(position)
        present = (observed.get("field_validity") or {}).get(position)
        if position not in measured or present is not (actor is not None):
            result["missing"].append(position)
        elif actor is not None:
            add(position, position, actor.get("net_gap_m"), actor.get("closing_speed_mps"))
    links = observed.get("connected_next_lane_ids")
    actors = (frame.get("dynamic_cut_in_shadow") or {}).get("actors")
    count = (frame.get("native_traffic_diagnostic") or {}).get("native_traffic_count")
    if (not isinstance(links, list) or len(links) != 1 or not links[0]
            or not isinstance(actors, list) or len(actors) != count):
        result["missing"].append("successor")
    else:
        for actor in actors:
            if lane_key(actor.get("lane_id")) != lane_key(links[0]):
                continue
            x = actor.get("longitudinal_m")
            if not finite(x) or x <= 0:
                result["missing"].append("successor_position")
                continue
            add("successor", "front", actor.get("longitudinal_clearance_m"),
                actor.get("longitudinal_closing_speed_mps"))
    # A vehicle still on our own lane may cross the shared boundary first.
    # Assume locally parallel lanes and extrapolate only over the existing
    # front TTC screen. This is a veto signal, never evidence of clearance.
    current = (frame.get("lane_change_observation_v5") or {}).get("current_lane") or {}
    origin = lane_key(current.get("lane_id"))
    if origin and finite(offset) and offset != 0 and isinstance(actors, list) and len(actors) == count:
        for actor in actors:
            if lane_key(actor.get("lane_id")) != origin:
                continue
            x, y, dy, gap, closing = (actor.get(k) for k in (
                "longitudinal_m", "lateral_m", "lateral_closing_speed_mps",
                "longitudinal_clearance_m", "longitudinal_closing_speed_mps"))
            if not all(map(finite, (x, y, dy, gap, closing))):
                result["missing"].append("crossing_motion")
                continue
            if x <= 0 or y * offset <= 0 or dy >= 0:
                continue
            arrival = max(0., abs(offset)/2 - abs(y)) / -dy
            if arrival >= min(horizon, DEFAULT_SCREENING["min_front_ttc_s"]):
                continue
            projection = project("front", max(0., gap-closing*arrival), closing, horizon-arrival)
            result["projections"].append(dict(projection, source="crossing", arrival_s=arrival))
            result["blocked"] |= projection["blocked"]
    return result
