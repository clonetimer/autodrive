"""Read-only decision-disagreement diagnostics for already consumed R1 intersections."""
from __future__ import annotations
import math
import statistics

STAGES = {
    "intersection_yield": ("capability", (66009,66010,66011)),
    "intersection_stress": ("interaction", (66021,66022,66023)),
}
LINEAGES = (101,202,303)
EPS = 1e-5
CATEGORICAL = ("seed","agent","steps","success","collision","out_of_road","truncated")
PHYSICAL = ("route_completion","avg_speed_mps","lane_abs_error_m","stall_time_fraction",
            "jerk_mean_abs_mps3","forward_progress_mps")
TAIL_FIELDS = ("time","x","y","speed","lane_offset","route_completion")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def close(a,b):
    return math.isclose(float(a),float(b),rel_tol=EPS,abs_tol=EPS)


def compare_original(episode, frames, original, original_tail):
    """Match episode metrics and all archived failure-tail samples, excluding timing."""
    differences = []
    for key in CATEGORICAL:
        if episode[key] != original[key]:
            differences.append(key)
    for key in PHYSICAL:
        if not close(episode[key],original[key]):
            differences.append(key)
    if original["success"]:
        require(original_tail is None,"unexpected success failure trace")
        compared = 0
    else:
        require(original_tail is not None,"missing original failure trace")
        lookup = {f["step"]:f for f in frames}
        compared = 0
        for ref in original_tail["trace"]:
            row = lookup.get(ref["step"])
            if row is None:
                differences.append("missing_failure_tail_step")
                continue
            compared += 1
            if any(not close(row["post"][k],ref[k]) for k in TAIL_FIELDS):
                differences.append("failure_tail_physics")
            if any(not close(a,b) for a,b in zip(row["executed_action"],ref["action"])):
                differences.append("failure_tail_action")
    return {"match":not differences,"differences":sorted(set(differences)),
            "archived_failure_tail_samples_compared":compared,
            "comparison_tolerance":EPS,
            "scope":"episode outcome, physical metrics, steps and archived failure-tail actions/positions; not complete success-trajectory identity"}


def longest_run(frames, predicate):
    current = best = 0.0
    for f in frames:
        if predicate(f):
            current += f["dt"]
            best = max(best,current)
        else:
            current = 0.0
    return best


def mean(values):
    values=list(values)
    return statistics.fmean(values) if values else None


def stalled_pre(f):
    return f["pre"]["speed"] < 0.5 and f["pre"]["route_completion"] < 0.95


def low_risk_proxy(f):
    # This road-tangent risk does not establish intersection right-of-way.
    return f["pre"]["risk"]["front_risk"] <= .1 and f["pre"]["risk"]["rear_risk"] <= .1


def upstream_hold(f):
    return stalled_pre(f) and low_risk_proxy(f) and f["base_action"][1] <= 0 and abs(f["gpl_delta"]) <= .05


def teacher_progress_disagreement(f):
    return upstream_hold(f) and f["idm_action"] is not None and f["idm_action"][1] >= .2


def summarize(episode, frames):
    require(len(frames)==episode["steps"] and len(frames)>0,"frame roster mismatch")
    require([f["step"] for f in frames]==list(range(1,len(frames)+1)),"noncontiguous frame roster")
    require(all(f["dt"]>0 and len(f["state"])==62 and f["executed_action"]==f["policy_action"]
                for f in frames),"invalid frame or teacher action contamination")
    end=frames[-1]["post"]["time"]
    tail=[f for f in frames if f["post"]["time"]>=end-4-1e-7]
    valid=[f for f in frames if f["idm_action"] is not None]
    disagreement=[f for f in frames if teacher_progress_disagreement(f)]
    stalled=[f for f in frames if stalled_pre(f)]
    teacher_lateral_delta=[f["policy_action"][0]-f["route_teacher_target"] for f in tail]
    return {
        "steps":len(frames),"idm_queries":len(frames),"idm_valid":len(valid),
        "idm_coverage":len(valid)/len(frames),
        "route_teacher_queries":len(frames),
        "stall_pre_seconds":sum(f["dt"] for f in stalled),
        "low_risk_upstream_hold_seconds":sum(f["dt"] for f in frames if upstream_hold(f)),
        "low_risk_upstream_hold_longest_seconds":longest_run(frames,upstream_hold),
        "teacher_progress_disagreement_seconds":sum(f["dt"] for f in disagreement),
        "teacher_progress_disagreement_longest_seconds":longest_run(frames,teacher_progress_disagreement),
        "sustained_teacher_progress_disagreement":longest_run(frames,teacher_progress_disagreement)>=1-1e-7,
        "tail_mean_base_pedal":mean(f["base_action"][1] for f in tail),
        "tail_mean_signed_gpl_delta":mean(f["gpl_delta"] for f in tail),
        "tail_mean_abs_gpl_delta":mean(abs(f["gpl_delta"]) for f in tail),
        "tail_mean_idm_pedal":mean(f["idm_action"][1] for f in tail if f["idm_action"] is not None),
        "tail_mean_signed_route_teacher_error":mean(teacher_lateral_delta),
        "tail_mean_abs_route_teacher_error":mean(abs(x) for x in teacher_lateral_delta),
        "tail_mean_abs_base_route_teacher_error":mean(abs(f["base_action"][0]-f["route_teacher_target"]) for f in tail),
        "tail_lateral_teacher_error_ge_005_seconds":sum(f["dt"] for f in tail if abs(f["policy_action"][0]-f["route_teacher_target"])>=.05),
        "tail_mean_signed_idm_steering_error":mean(f["policy_action"][0]-f["idm_action"][0] for f in tail if f["idm_action"] is not None),
        "tail_mean_abs_lane_offset_m":mean(abs(f["pre"]["lane_offset"]) for f in tail),
        "tail_max_abs_lane_offset_m":max(abs(f["pre"]["lane_offset"]) for f in tail),
        "tail_mean_speed_mps":mean(f["pre"]["speed"] for f in tail),
        "tail_max_front_risk":max(f["pre"]["risk"]["front_risk"] for f in tail),
        "tail_max_rear_risk":max(f["pre"]["risk"]["rear_risk"] for f in tail),
        "tail_first_preview_behind_seconds":sum(f["dt"] for f in tail if f["state"][12]<=0),
        "tail_samples":len(tail),
    }
