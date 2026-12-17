"""Explicit opt-in MetaDrive action adapter for isolated R1.5 experiments.

This is a pure action transformation. It does not call an environment or actuator.
The steering sign must be calibrated for the pinned MetaDrive build before use.
"""
from __future__ import annotations
import math

from lane_change_controller import LC3Config
from lane_change_policy import DEFAULT_SCREENING

SCHEMA="r1_studio_lc3_action_adapter_v1"
ACTIVE={"change_left","change_right","return"}

def _lane_key(value):
    if (isinstance(value,(tuple,list)) and len(value)==3
            and all(type(v) in (str,int) and str(v) for v in value)):
        return tuple(map(str,value))
    return None


def assist_front_screen(frame, target_lane_id):
    """Additional veto for return initiation and optional pedal support.

    Exact-lane TTC covers the occupied lane. Use projected actor clearance on
    verified successors as a conservative veto, never as positive lane evidence.
    """
    def blocked(reason):
        return {"clear":False,"reason":reason}

    def finite(x):
        return type(x) in (int,float) and math.isfinite(x)

    obs=frame.get("lane_change_observation_v5") or {}
    current=obs.get("current_lane") or {}
    target_key=_lane_key(target_lane_id)
    current_key=_lane_key(current.get("lane_id"))
    targets=[obs[side] for side in ("left","right")
             if _lane_key((obs.get(side) or {}).get("lane_id"))==target_key and target_key]
    if (obs.get("status")!="measured" or not current_key or len(targets)!=1
            or current_key==target_key):
        return blocked("lane_identity_unavailable")
    measured=(frame.get("lane_change_candidates") or {}).get("current") or {}
    if (measured.get("status")!="measured" or "front" not in measured
            or _lane_key(measured.get("lane_id"))!=current_key):
        return blocked("current_front_unavailable")
    min_gap=DEFAULT_SCREENING["min_front_gap_m"]
    min_ttc=DEFAULT_SCREENING["min_front_ttc_s"]
    closing_current=False
    front=measured["front"]
    if front is not None:
        if not isinstance(front,dict):
            return blocked("current_front_unavailable")
        gap,closing,ttc=(front.get(k) for k in ("net_gap_m","closing_speed_mps","ttc_s"))
        if (not finite(gap) or not finite(closing) or (ttc is not None and not finite(ttc))
                or (closing>1e-6 and ttc is None)):
            return blocked("current_front_unavailable")
        if gap<min_gap:
            return blocked("current_front_gap")
        if ttc is not None and ttc<min_ttc:
            return blocked("current_front_ttc")
        closing_current=closing>1e-6

    successors={}
    if obs.get("route_end") is not True:
        for label,lane in (("current",current),("target",targets[0])):
            ids=lane.get("connected_next_lane_ids")
            key=_lane_key(ids[0]) if isinstance(ids,list) and len(ids)==1 else None
            if not key or key in successors:
                return blocked("successor_identity_unavailable")
            successors[key]=label
    actors=(frame.get("dynamic_cut_in_shadow") or {}).get("actors")
    count=(frame.get("native_traffic_diagnostic") or {}).get("native_traffic_count")
    if not isinstance(actors,list) or type(count) is not int or len(actors)!=count:
        return blocked("actor_coverage_unavailable")
    for actor in actors:
        key=_lane_key(actor.get("lane_id")) if isinstance(actor,dict) else None
        if not key:
            return blocked("actor_lane_unavailable")
        if key not in successors:
            continue
        distance,gap,closing=(actor.get(k) for k in (
            "longitudinal_m","longitudinal_clearance_m","longitudinal_closing_speed_mps"))
        if not all(finite(x) for x in (distance,gap,closing)) or distance<=0:
            return blocked("successor_measurement_unavailable")
        label=successors[key]
        if gap<min_gap:
            return blocked(label+"_successor_gap")
        if closing>1e-6:
            if gap/closing<min_ttc:
                return blocked(label+"_successor_ttc")
            if label=="current":
                closing_current=True
    return {"clear":True,"closing_current":closing_current,"reason":"front_screen_clear"}


def _steering_phase(receipt, target_seen):
    if receipt["state"]=="return":
        return "return"
    current,origin,target=(_lane_key(receipt.get(key)) for key in
                           ("current_lane_id","origin_lane_id","target_lane_id"))
    if None in (current,origin,target) or origin==target or current not in (origin,target):
        return "unknown"
    return "settling" if target_seen or current==target else "approach"


def _limit_opposing_model(model, candidate, sign, receipt):
    """Isolated origin-lane probe. Retain the existing heading damping term.

    Only limit an opposing model input when the geometric command is still
    steering toward the adjacent target. Never suppress LC-3 countersteer.
    """
    screen=receipt.get("assist_front_screen")
    errors=receipt.get("tracking_errors")
    if (model*candidate>=0 or receipt.get("target_gap_acceptable") is not True
            or receipt.get("target_gap_measurements_complete") is not True
            or receipt.get("hazard_clear") is not True or not isinstance(screen,dict)
            or screen.get("clear") is not True or not isinstance(errors,dict)):
        return model
    lateral=errors.get("lateral_error_m")
    heading=errors.get("heading_error_rad")
    if not all(type(x) in (int,float) and math.isfinite(x) for x in (lateral,heading)):
        return model
    direction=1 if receipt["state"]=="change_left" else -1
    if lateral*direction<=0 or heading*direction<0 or candidate*sign*direction<=0:
        return model
    damping=LC3Config.heading_kp*abs(heading)
    return math.copysign(min(abs(model),damping),model)


def adapt_metadrive_action(model_action,lc3_receipt,*,enabled=False,steering_sign=None,steering_blend=0.65,longitudinal_assist=False,
                           limit_opposition=False,target_seen=False):
    """Return (final_action, provenance); default path is byte-for-byte model action.

    MetaDrive continuous action is represented here as [steering, longitudinal].
    This adapter blends steering for an explicitly enabled, finite LC-3 candidate.
    Optional longitudinal progress support is separately gated by measured target
    gap, measured speed margin and a clear adjacent cut-in shadow.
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
                "longitudinal_source":"original_model_action","longitudinal_assist_enabled":bool(longitudinal_assist)}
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
    if state=="return" and candidate is None and lc3_receipt.get("reason")=="maneuver_timeout":
        provenance["reason"]="awaiting_origin_tracking"
        return base,provenance
    if type(candidate) not in (int,float) or not math.isfinite(candidate) or abs(candidate)>0.35:
        provenance["reason"]="lc3_candidate_invalid"
        return base,provenance
    signed_candidate=float(candidate)*steering_sign
    phase=_steering_phase(lc3_receipt,target_seen)
    blend_model=base[0]
    if limit_opposition is True and phase=="approach":
        blend_model=_limit_opposing_model(base[0],signed_candidate,steering_sign,lc3_receipt)
    blended=blend_model+float(steering_blend)*(signed_candidate-blend_model)
    # Blend the offline candidate with the model steering instead of abruptly
    # replacing it. The prior full override drove yaw to ~0.30 rad in the
    # right-lane replay and caused the unchanged longitudinal head to brake.
    steering=max(-0.35,min(0.35,blended))
    longitudinal=base[1]
    assist_reason="disabled"
    if longitudinal_assist:
        current_lane=lc3_receipt.get("current_lane_id")
        target_lane=lc3_receipt.get("target_lane_id")
        speed=lc3_receipt.get("ego_speed_mps")
        target_speed=lc3_receipt.get("target_speed_mps")
        eligible=(state in ACTIVE and target_lane is not None and current_lane is not None
                  and target_lane!=current_lane
                  and lc3_receipt.get("target_gap_acceptable") is True
                  and lc3_receipt.get("target_gap_measurements_complete") is True
                  and lc3_receipt.get("hazard_clear") is True
                  and type(speed) in (int,float) and math.isfinite(speed) and speed>=0
                  and type(target_speed) in (int,float) and math.isfinite(target_speed) and target_speed>0)
        screen=lc3_receipt.get("assist_front_screen")
        if not isinstance(screen,dict) or screen.get("clear") is not True:
            assist_reason=screen.get("reason","front_screen_unavailable") if isinstance(screen,dict) else "front_screen_unavailable"
        elif type(screen.get("closing_current")) is not bool:
            assist_reason="front_screen_unavailable"
        elif screen["closing_current"] and longitudinal<0:
            assist_reason="closing_current_preserve_braking"
        elif eligible and target_speed-speed>=1.0:
            support=min(0.08,max(0.0,0.04*(target_speed-speed)))
            longitudinal=max(longitudinal,support)
            assist_reason="gap_and_shadow_clear_speed_support"
        else:
            assist_reason="not_eligible_or_speed_margin_small"
    final=[steering,longitudinal]
    provenance.update(applied=True,reason="lc3_candidate_applied",
                      candidate_steering=float(candidate),
                      signed_candidate_steering=signed_candidate,
                      model_steering=base[0],steering_phase=phase,
                      blend_model_steering=blend_model,opposition_limited=blend_model!=base[0],
                      receipt_state=state,
                      receipt_target_lane_id=lc3_receipt.get("target_lane_id"),
                      receipt_origin_lane_id=lc3_receipt.get("origin_lane_id"),
                      hazard_clear=lc3_receipt.get("hazard_clear") is True,
                      longitudinal_source="lc3_progress_assist" if longitudinal!=base[1] else "original_model_action",
                      final_action=final.copy(),original_longitudinal=base[1],
                      final_longitudinal=longitudinal,longitudinal_assist_reason=assist_reason,
                      longitudinal_assist_applied=longitudinal!=base[1])
    return final,provenance


def cubic_reference(receipt):
    """Replan a lane-local cubic at each measured step, using forward distance."""
    current=_lane_key(receipt.get("current_lane_id"))
    target=_lane_key(receipt.get("target_lane_id"))
    screen=receipt.get("assist_front_screen")
    errors=receipt.get("tracking_errors")
    if (not current or not target or receipt.get("hazard_clear") is not True
            or receipt.get("target_gap_acceptable") is not True
            or receipt.get("target_gap_measurements_complete") is not True
            or not isinstance(errors,dict)):
        return None
    # The adjacent-lane screen is inapplicable after native target entry.
    if current!=target and (not isinstance(screen,dict) or screen.get("clear") is not True):
        return None
    e,h=(errors.get(k) for k in ("lateral_error_m","heading_error_rad"))
    if not all(type(v) in (int,float) and math.isfinite(v) for v in (e,h)) or abs(h)>=math.pi/2:
        return None
    # Left-positive displacement y(0)=0, y'(0)=tan(h), y(L)=e, y'(L)=0.
    # L grows with offset to moderate the approach angle at large displacement.
    length=max(6.,5.5*abs(e))
    slope=math.tan(h)
    quadratic=3*e/length**2-2*slope/length
    cubic=(slope*length-2*e)/length**3
    curvature=2*quadratic/(1+slope*slope)**1.5
    return dict(length_m=length,slope=slope,quadratic=quadratic,cubic=cubic,
                curvature_per_m=curvature,steering=max(-.35,min(.35,4.*curvature)))


class LC3PreStepGate:
    """One-tick causal gate: consume the previous observation's LC-3 receipt.

    The evaluator calls prepare() immediately before env.step(), then observe()
    after the resulting state has been recorded. Default-disabled behavior
    preserves the original model action unchanged.
    """
    def __init__(self, *, enabled=False, steering_sign=None, steering_blend=0.65, longitudinal_assist=False,
                 limit_opposition=False, reference_probe=False):
        self.enabled=bool(enabled)
        self.steering_sign=steering_sign
        self.steering_blend=steering_blend
        self.longitudinal_assist=bool(longitudinal_assist)
        self.pursuit=False
        self.coordination=None
        self.reference_probe=reference_probe
        self.limit_opposition=limit_opposition is True
        self.reset()

    def reset(self):
        self.target_seen=False
        self.pending_receipt=None
        self.last_provenance=None

    def prepare(self, model_action, *, hazard_clear=False):
        receipt=dict(self.pending_receipt) if isinstance(self.pending_receipt,dict) else self.pending_receipt
        if isinstance(receipt,dict):
            receipt["hazard_clear"]=(hazard_clear is True)
        final, provenance=adapt_metadrive_action(
            model_action,receipt,
            enabled=self.enabled,steering_sign=self.steering_sign,
            steering_blend=self.steering_blend,
            longitudinal_assist=self.longitudinal_assist,
            limit_opposition=self.limit_opposition,target_seen=self.target_seen)
        if self.reference_probe and provenance["applied"]:
            reference=cubic_reference(receipt)
            provenance.update(steering_owner="primary_fallback",reference=reference,
                              primary_steering=final[0])
            if reference is not None:
                if self.coordination is not None:
                    from r2_coordination import coordinate
                    reference, pedal = coordinate(receipt, reference, final[1], provenance, *self.coordination)
                else:
                    pedal = final[1]
                plan = None
                if self.pursuit and receipt["state"] in ("change_left", "change_right"):
                    from r2_reachability import pursuit
                    plan = pursuit(receipt)
                final=[self.steering_sign*(plan or reference)["steering"],pedal]
                if plan is not None:
                    provenance.update(steering_owner="pure_pursuit", pursuit=plan, final_action=final.copy())
                else:
                    provenance.update(steering_owner="cubic_reference",final_action=final.copy())
        self.last_provenance=provenance
        # Receipts are single-use and cannot be replayed across steps.
        self.pending_receipt=None
        return final,provenance

    def observe(self, receipt):
        if self.pending_receipt is not None:
            raise RuntimeError("unconsumed LC-3 receipt; step ordering violation")
        # Do not re-arm the approach probe if the vehicle leaves the target
        # again during settling. Keep/return separates successive attempts.
        if not isinstance(receipt,dict) or receipt.get("state") not in ("change_left","change_right"):
            self.target_seen=False
        elif _steering_phase(receipt,False)=="settling":
            self.target_seen=True
        self.pending_receipt=receipt
