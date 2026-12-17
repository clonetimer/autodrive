"""Isolated timing experiment. Reconsider only fresh LC-2 proposals."""
from r2_feasibility import forecast
from r2_attempts import attempts
from r2_window import predict

CASES = (
    ("dense_progress", 58006, .28, 10.),
    ("dense_progress", 58007, .28, 10.),
    ("dense_progress", 58121, .28, 10.),
    ("dense_progress", 58122, .28, 10.),
    ("ramp_merge", 58123, .08, 9.),
    ("intersection_yield", 58124, .08, 8.5),
    ("dense_progress", 58231, .32, 10.),
    ("dense_progress", 58232, .32, 10.),
    ("ramp_merge", 58233, .14, 9.),
    ("bottleneck_yield", 58234, .17, 9.),
)


def consider(controller, adapted, observation, speed, hazard_clear, dt, *, frame, mode="combined"):
    action = (adapted.get("lc2_reference") or {}).get("action")
    if (controller.state != "keep" or controller.return_available
            or adapted.get("status") != "measured" or action not in ("change_left", "change_right")):
        return adapted, None
    lane = adapted.get("target_lane") or {}
    candidate = adapted.get(action[7:]) or {}
    if (lane.get("availability") != "candidate" or not lane.get("route_compatible")
            or lane.get("lane_id") != candidate.get("lane_id")):
        return adapted, None
    receipt = dict(state=action, elapsed_s=0., ego_speed_mps=speed, hazard_clear=hazard_clear,
                   current_lane_id=adapted["current_lane"]["lane_id"], target_lane_id=lane["lane_id"],
                   target_gap_acceptable=lane.get("gap_acceptable"),
                   target_gap_measurements_complete=lane.get("gap_measurements_complete"),
                   tracking_errors=dict(lateral_error_m=adapted.get("target_lateral_error_m")))
    info = forecast(receipt, observation, controller.config, dt)
    # Pure veto. Never create, queue or redirect a maneuver.
    window = predict(frame, action[7:], lane["lane_id"], info, controller.config, dt, adapted.get("target_lateral_error_m"))
    from r2_ablation import triggers
    flags, arcs = triggers(info, window, frame, action[7:], lane["lane_id"])
    defer = (info["advice"] == "defer" or window["blocked"]) if mode == "combined" else mode in flags
    record = dict(info, mode=mode, triggers=flags, arcs=arcs, window=window, action=action, target=lane["lane_id"], deferred=defer)
    if defer:
        return dict(adapted, lc2_reference={"action": "keep"}), record
    return adapted, record


def summarize(frames, events, config, dt):
    rows = attempts(events)
    deferred, sustained = [], []
    count = 0
    for frame in frames:
        decision = frame.get("timing_decision") or {}
        if decision.get("deferred"):
            deferred.append(dict(step=frame["step"], **decision))
        receipt = frame.get("lane_change_lc3_candidate") or {}
        info = forecast(receipt, frame.get("lane_change_observation_v5"), config, dt)
        count = count + 1 if info["advice"] == "shortfall" else 0
        if (count-1)*dt < .5 <= count*dt:
            sustained.append(frame["step"])
    by_step = {f["step"]: f for f in frames}
    for row in rows:
        c = by_step[row["selected"]]["lane_change_lc3_candidate"]
        row["direction"] = c["state"]
        row["target"] = c["target_lane_id"]
    for d in deferred:
        later = next((r for r in rows if r["selected"] > d["step"]
                      and r["target"] == d["target"] and r["direction"] == d["action"]), None)
        d["next_same_target"] = later["selected"] if later else None
    return dict(attempts=rows, deferred_frames=deferred, sustained_shortfalls=sustained,
                completions=sum(r["outbound"] == "stable" for r in rows),
                timeouts=sum(r["outbound"] == "timeout" for r in rows),
                returns=sum(r["return_status"] == "stable" for r in rows))
