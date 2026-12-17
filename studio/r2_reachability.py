"""Exploratory lane-local pure pursuit and retrospective attempt diagnostics."""
import math


def pursuit(receipt):
    errors = receipt["tracking_errors"]
    e, h = errors["lateral_error_m"], errors["heading_error_rad"]
    v = receipt.get("ego_speed_mps")
    if not all(type(x) in (float,int) and math.isfinite(x) for x in (v,e,h)) or v < 0:
        return None
    # Tangent-plane approximation, forward distance in lane coordinates.
    ahead = max(4., 1.5*v)
    x = ahead*math.cos(h) + e*math.sin(h)
    y = e*math.cos(h) - ahead*math.sin(h)
    if x <= 0:
        return None
    curvature = 2*y/(x*x+y*y)
    return dict(ahead_m=ahead, x_m=x, y_m=y, curvature_per_m=curvature,
                steering=max(-.35,min(.35,4.*curvature)))


def entry_report(frames, attempt, config, dt):
    start, end = attempt["start"], attempt["end"]
    w = frames[start-1:end]
    entry = None
    distance = 0.
    best = consecutive = missing = 0
    for i, f in enumerate(w):
        c = f["lane_change_lc3_candidate"]
        terminal = next((t for t in c["transitions"] if t["from"] in
                         ("change_left","change_right") and t["to"] in ("return","keep")), None)
        target = (terminal or c).get("target_lane_id")
        actual = (f.get("lane_change_observation_v5") or {}).get("ego",{}).get("lane_id")
        if i:
            prev = w[i-1]["ego"]
            distance += math.hypot(f["ego"]["x"]-prev["x"], f["ego"]["y"]-prev["y"])
        if not target or not actual:
            missing += 1
        if not actual or actual != target:
            consecutive = 0
            continue
        t = (f.get("lane_tracking_errors") or {}).get("current") or {}
        lat, heading = t.get("lateral_error_m"), t.get("heading_error_rad")
        valid = t.get("lane_id")==target and all(isinstance(x,(int,float)) and math.isfinite(x)
                                                for x in (lat,heading))
        if entry is None:
            entry = dict(step=f["step"], remaining_s=max(0.,config.max_duration_s-i*dt),
                         distance_m=distance, speed_mps=f["ego"]["speed"],
                         lateral_m=lat if valid else None, heading_rad=heading if valid else None)
        inside = valid and abs(lat)<=config.completion_lateral_error_m and abs(heading)<=config.completion_heading_error_rad
        consecutive = consecutive+1 if inside else 0
        best = max(best,consecutive)
    reason = attempt["outcome"]
    if reason=="timeout":
        if not entry:
            reason = "unknown_entry" if missing else "no_entry"
        elif end-entry["step"]+1 < config.completion_stable_frames:
            reason = "late_entry"
        else:
            reason = "not_settled"
    if reason=="stable" and consecutive < config.completion_stable_frames:
        raise ValueError("unverified native completion")
    owners = [f["lc3_pre_step"]["provenance"].get("steering_owner") for f in w[1:]]
    return dict(start=start, outcome=reason, entry=entry, path_m=distance, longest_hold=best,
                missing_identity=missing, pursuit_steps=owners.count("pure_pursuit"),
                cubic_steps=owners.count("cubic_reference"), fallback_steps=owners.count("primary_fallback"))
