"""Evidence-based steering-sign calibration for MetaDrive 0.4.3.

This module only evaluates measured lane-local displacement from paired probes.
It never assumes a steering sign from coordinate convention or source comments.
"""
from __future__ import annotations
import math

def infer_steering_sign(positive_action_lateral_delta_m,negative_action_lateral_delta_m,
                        *,min_abs_delta_m=0.05,max_magnitude_ratio=3.0):
    """Return action->lane-lateral sign only when paired probes are decisive.

    Inputs are median signed lane-local lateral displacement from identical
    reset states under +u and -u steering probes. The returned sign maps a
    desired lane-local correction sign to normalized MetaDrive steering.
    """
    values=(positive_action_lateral_delta_m,negative_action_lateral_delta_m,
            min_abs_delta_m,max_magnitude_ratio)
    if any(type(v) not in (int,float) or not math.isfinite(v) for v in values):
        raise ValueError("calibration measurements must be finite numeric values")
    if min_abs_delta_m<=0 or max_magnitude_ratio<1:
        raise ValueError("invalid calibration quality thresholds")
    pos=float(positive_action_lateral_delta_m);neg=float(negative_action_lateral_delta_m)
    if abs(pos)<min_abs_delta_m or abs(neg)<min_abs_delta_m:
        return {"status":"inconclusive","steering_sign":None,"reason":"probe_displacement_below_minimum"}
    if pos*neg>=0:
        return {"status":"inconclusive","steering_sign":None,"reason":"paired_probes_not_opposite"}
    ratio=max(abs(pos),abs(neg))/min(abs(pos),abs(neg))
    if ratio>max_magnitude_ratio:
        return {"status":"inconclusive","steering_sign":None,"reason":"probe_asymmetry_exceeds_limit","magnitude_ratio":ratio}
    # Positive action moves lateral coordinate negative => action sign is
    # opposite to desired positive lane-local correction, so adapter multiplier=-1.
    sign=-1 if pos>0 else 1
    return {"status":"calibrated","steering_sign":sign,"positive_action_delta_m":pos,
            "negative_action_delta_m":neg,"magnitude_ratio":ratio,
            "method":"paired_same-seed_reset_lane-local_lateral_displacement"}

def validate_probe_trace(samples,*,minimum_samples=8):
    """Validate a probe trace of signed lane-local lateral deltas."""
    if not isinstance(samples,list) or len(samples)<minimum_samples:
        raise ValueError("insufficient steering probe samples")
    values=[]
    for item in samples:
        if not isinstance(item,dict) or item.get("status")!="measured":
            raise ValueError("probe trace contains unavailable lane measurement")
        value=item.get("lateral_delta_m")
        if type(value) not in (int,float) or not math.isfinite(value):
            raise ValueError("probe trace contains invalid lateral displacement")
        values.append(float(value))
    values.sort()
    mid=len(values)//2
    median=values[mid] if len(values)%2 else (values[mid-1]+values[mid])/2
    return {"sample_count":len(values),"median_lateral_delta_m":median,
            "min_lateral_delta_m":min(values),"max_lateral_delta_m":max(values)}
