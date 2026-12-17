"""Retrospective simulator diagnostics, aligned to the applied command."""
from collections import Counter, defaultdict
from math import isfinite

SEEDS = (58007, 58232, 58451, 58452)
ARMS = ("shadow", "steering_only", "support_only", "coordinate")


def audit_low_speed(frames):
    counts = Counter()
    response = defaultdict(list)
    reasons = Counter()
    for prev, frame in zip(frames, frames[1:]):
        receipt = prev["lane_change_lc3_candidate"]
        if receipt["state"] not in ("change_left", "change_right"):
            continue
        speed = prev["ego"]["speed"]
        if speed >= .5:
            continue
        dt = frame["time"] - prev["time"]
        dv = frame["ego"]["speed"] - speed
        if dt <= 0 or not all(map(isfinite, (dv, dt, speed))):
            raise ValueError("invalid kinematics")
        meta = frame["lc3_pre_step"]["provenance"]
        pedal = frame["action"][1]
        reason = meta.get("longitudinal_assist_reason") or "unavailable"
        reasons[reason] += 1
        if frame["hazard_response_pre_step"]["applied"]:
            key = "hazard_override"
        elif meta.get("longitudinal_assist_applied"):
            key = "support_ceiling" if abs(pedal-.08) < 1e-6 else "support_below_ceiling"
        elif pedal < 0:
            key = "preserved_brake" if reason == "closing_current_preserve_braking" else "model_brake"
        else:
            key = "model_nonnegative"
        counts[key] += 1
        response[key].append(dv/dt)
    return dict(samples=sum(counts.values()), counts=dict(counts), reasons=dict(reasons),
                mean_dv_dt_mps2={k:sum(values)/len(values) for k,values in response.items()})
