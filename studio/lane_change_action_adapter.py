"""Explicit opt-in MetaDrive action adapter for isolated R1.5 experiments.

This is a pure action transformation. It does not call an environment or actuator.
The steering sign must be calibrated for the pinned MetaDrive build before use.
"""
from __future__ import annotations
import math

SCHEMA="r1_studio_lc3_action_adapter_v1"
ACTIVE={"change_left","change_right","return"}

def adapt_metadrive_action(model_action,lc3_receipt,*,enabled=False,steering_sign=None,steering_blend=0.65):
    """Return (final_action, provenance); default path is byte-for-byte model action.

    MetaDrive continuous action is represented here as [steering, longitudinal].
    This adapter only replaces steering for an explicitly enabled, finite LC-3
    candidate. It preserves the model's longitudinal command unchanged.
    """
    if type(steering_blend) not in (int,float) or not math.isfinite(steering_blend) or not 0.0<steering_blend<=1.0:
        raise ValueError("steering_blend must be finite and in (0,1]")
    if not isinstance(model_action,(list,tuple)) or len(model_action)!=2:
        raise ValueError("MetaDrive action must be a two-element [steering, longitudinal] vector")
    base=[float(model_action[0]),float(model_action[1])]
    if not all(math.isfinite(v) for v in base):
        raise ValueError("model action contains non-finite values")
    if any(abs(v)>1.0 for v in base):
        raise ValueError("model action exceeds MetaDrive normalized action range")
    provenance={"schema":SCHEMA,"enabled":bool(enabled),"applied":False,
                "reason":"lc3_disabled","model_action":base,
                "final_action":base.copy(),"steering_sign":steering_sign,
                "steering_blend":float(steering_blend),
                "longitudinal_source":"original_model_action"}
    if not enabled:
        return base,provenance
    if type(steering_sign) is not int or steering_sign not in (-1,1):
        provenance["reason"]="steering_sign_not_calibrated"
        return base,provenance
    if not isinstance(lc3_receipt,dict) or lc3_receipt.get("schema")!="r1_lane_change_lc3_candidate_v1":
        provenance["reason"]="lc3_receipt_unavailable"
        return base,provenance
    if lc3_receipt.get("actuator_execution")!="not_executed":
        provenance["reason"]="receipt_is_not_offline_candidate"
        return base,provenance
    state=lc3_receipt.get("state")
    candidate=lc3_receipt.get("steering_candidate")
    if state not in ACTIVE:
        provenance["reason"]="lc3_not_in_active_maneuver"
        return base,provenance
    if type(candidate) not in (int,float) or not math.isfinite(candidate) or abs(candidate)>0.35:
        provenance["reason"]="lc3_candidate_invalid"
        return base,provenance
    signed_candidate=float(candidate)*steering_sign
    blended=base[0]+float(steering_blend)*(signed_candidate-base[0])
    # Blend the offline candidate with the model steering instead of abruptly
    # replacing it. The prior full override drove yaw to ~0.30 rad in the
    # right-lane replay and caused the unchanged longitudinal head to brake.
    steering=max(-0.35,min(0.35,blended))
    final=[steering,base[1]]
    provenance.update(applied=True,reason="lc3_candidate_applied",
                      candidate_steering=float(candidate),
                      signed_candidate_steering=signed_candidate,
                      model_steering=base[0],
                      receipt_state=state,
                      receipt_target_lane_id=lc3_receipt.get("target_lane_id"),
                      receipt_origin_lane_id=lc3_receipt.get("origin_lane_id"),
                      final_action=final.copy())
    return final,provenance


class LC3PreStepGate:
    """One-tick causal gate: consume the previous observation's LC-3 receipt.

    The evaluator calls prepare() immediately before env.step(), then observe()
    after the resulting state has been recorded. Default-disabled behavior
    preserves the original model action unchanged.
    """
    def __init__(self, *, enabled=False, steering_sign=None, steering_blend=0.65):
        self.enabled=bool(enabled)
        self.steering_sign=steering_sign
        self.steering_blend=steering_blend
        self.pending_receipt=None
        self.last_provenance=None

    def reset(self):
        self.pending_receipt=None
        self.last_provenance=None

    def prepare(self, model_action):
        final, provenance=adapt_metadrive_action(
            model_action,self.pending_receipt,
            enabled=self.enabled,steering_sign=self.steering_sign,
            steering_blend=self.steering_blend)
        self.last_provenance=provenance
        # Receipts are single-use and cannot be replayed across steps.
        self.pending_receipt=None
        return final,provenance

    def observe(self, receipt):
        if self.pending_receipt is not None:
            raise RuntimeError("unconsumed LC-3 receipt; step ordering violation")
        self.pending_receipt=receipt
