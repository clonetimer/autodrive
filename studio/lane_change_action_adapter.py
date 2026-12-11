"""Explicit opt-in MetaDrive action adapter for isolated R1.5 experiments.

This is a pure action transformation. It does not call an environment or actuator.
The steering sign must be calibrated for the pinned MetaDrive build before use.
"""
from __future__ import annotations
import math

SCHEMA="r1_studio_lc3_action_adapter_v1"
ACTIVE={"change_left","change_right","return"}

def adapt_metadrive_action(model_action,lc3_receipt,*,enabled=False,steering_sign=None):
    """Return (final_action, provenance); default path is byte-for-byte model action.

    MetaDrive continuous action is represented here as [steering, longitudinal].
    This adapter only replaces steering for an explicitly enabled, finite LC-3
    candidate. It preserves the model's longitudinal command unchanged.
    """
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
    steering=max(-1.0,min(1.0,float(candidate)*steering_sign))
    final=[steering,base[1]]
    provenance.update(applied=True,reason="lc3_candidate_applied",
                      candidate_steering=float(candidate),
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
    def __init__(self, *, enabled=False, steering_sign=None):
        self.enabled=bool(enabled)
        self.steering_sign=steering_sign
        self.pending_receipt=None
        self.last_provenance=None

    def reset(self):
        self.pending_receipt=None
        self.last_provenance=None

    def prepare(self, model_action):
        final, provenance=adapt_metadrive_action(
            model_action,self.pending_receipt,
            enabled=self.enabled,steering_sign=self.steering_sign)
        self.last_provenance=provenance
        # Receipts are single-use and cannot be replayed across steps.
        self.pending_receipt=None
        return final,provenance

    def observe(self, receipt):
        if self.pending_receipt is not None:
            raise RuntimeError("unconsumed LC-3 receipt; step ordering violation")
        self.pending_receipt=receipt
