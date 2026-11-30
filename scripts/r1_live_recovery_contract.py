"""R1 live randomized recovery option experiment.

No historic-state replay or teacher. One decision at the first eligible live
stall, followed by a fixed 100-step measured outcome window. Recovery is an
experimental bounded proposal, not a road-safety certificate.
"""
from __future__ import annotations
import hashlib
import json
import math
from collections import defaultdict
import numpy as np

LINEAGES=(101,202,303)
SEEDS=(50807,51804,51806,51807,52800,52806,52809)
CHECK_SEEDS=(51806,52806)
REPS=4
MAX_STEPS=800
WINDOW=100
ACTIVE=30
HISTORY=11
FEATURE_NAMES=("mean_speed_scaled","mean_acceleration_scaled","lane_offset","remaining_route",
               "route_first_lateral","nearest_distance_scaled","nearby_lateral_motion_scaled","frozen_pedal")
AUTHORITY_MAX=.1
INCREMENT=.5
CAP=.25
MARGIN=.1
RIDGE=1.
RANDOMIZATION_SEED=20261130

def require(ok,msg):
    if not ok:raise ValueError(msg)

def grouping(seed):
    require(seed in SEEDS,"nontraining seed")
    return "internal_check" if seed in CHECK_SEEDS else "fit"

def assignment(lineage,seed):
    require(lineage in LINEAGES and seed in SEEDS,"bad block")
    # Uniform random permutation of 2 keep and 2 restart assignments.
    # Marginal assignment probability .5; not independent within a block.
    rng=np.random.default_rng(np.random.SeedSequence([RANDOMIZATION_SEED,lineage,seed]))
    return tuple(map(int,rng.permutation([0,0,1,1])))

def validate_frame(f):
    s=np.asarray(f["state"],np.float32);a=np.asarray(f["frozen_action"],np.float32);b=np.asarray(f["applied_action"],np.float32)
    require(s.shape==(62,) and a.shape==b.shape==(2,) and all(np.isfinite(x).all() for x in (s,a,b))
            and (abs(a)<=1).all() and (abs(b)<=1).all(),"bad state/action")
    require(all(math.isfinite(float(f[k])) for k in ("base_pedal","authority","progress_m","post_speed","post_completion"))
            and 0<=f["authority"]<=1 and abs(f["base_pedal"])<=1 and f["post_speed"]>=0
            and 0<=f["post_completion"]<=1,"bad diagnostics")
    require(all(type(f[k]) is bool for k in ("collision","offroad","success","terminated","truncated")),"bad flags")

def guard(state,frozen,base,authority,speed_limit):
    s=np.asarray(state,np.float32)
    p=float(frozen[1]);base=float(base);authority=float(authority)
    # Preserve any original negative GPL correction, and leave its active
    # authority alone. This is a limited experimental veto, not a proof of safety.
    return bool(0<=float(s[0])*30<speed_limit and s[9]>.05 and p<=0 and base<=0
                and authority<=AUTHORITY_MAX and abs(p-base)<=.05 and p-base>=-1e-6)

def eligible(history,frozen,base,authority,offset):
    return bool(offset<=MAX_STEPS-WINDOW and len(history)==HISTORY and
                all(0<=float(s[0])*30<.5 and s[9]>.05 for s in history) and
                guard(history[-1],frozen,base,authority,.5))

def action_for(state,frozen,base,authority,arm,age):
    a=np.asarray(frozen,np.float32).copy()
    require(a.shape==(2,) and np.isfinite(a).all() and (abs(a)<=1).all() and arm in (0,1),"bad action")
    if arm==1 and age is not None and 0<=age<ACTIVE and guard(state,a,base,authority,2.):
        a[1]=np.float32(min(CAP,float(a[1])+INCREMENT))
    return a

def features(history,frozen):
    h=np.asarray(history,dtype=np.float64)
    require(h.shape==(HISTORY,62) and np.isfinite(h).all(),"bad history")
    s=h[-1];neighbors=s[20:].reshape(6,7);m=neighbors[:,6]>.5
    xy=neighbors[m,:2]*[60.,20.]
    d=np.linalg.norm(xy,axis=1)
    near=d<=30.
    nearest=min(30.,float(d.min()))/30. if len(d) else 1.
    lateral=min(30.,float(np.max(abs(neighbors[m,3][near]*30.))))/30. if near.any() else 0.
    x=np.array([h[:,0].mean(),h[:,4].mean(),s[3],s[9],s[13],nearest,lateral,float(frozen[1])])
    require(np.isfinite(x).all(),"nonfinite features")
    return x.tolist()

def audit_episode(frames,lineage,seed,rep):
    require(0<len(frames)<=MAX_STEPS and [f["offset"] for f in frames]==list(range(len(frames))),"bad episode roster")
    arm=assignment(lineage,seed)[rep];history=[];trigger=None;context=None;changed=positive=0
    for k,f in enumerate(frames):
        validate_frame(f)
        history=(history+[f["state"]])[-HISTORY:]
        if trigger is None and eligible(history,f["frozen_action"],f["base_pedal"],f["authority"],k):
            trigger=k;context=features(history,f["frozen_action"])
        age=None if trigger is None else k-trigger
        expect=action_for(f["state"],f["frozen_action"],f["base_pedal"],f["authority"],arm,age)
        require(np.array_equal(expect,np.asarray(f["applied_action"],np.float32)),"applied action differs from declared option")
        if expect[1]!=np.float32(f["frozen_action"][1]):
            changed+=1;positive+=int(expect[1]>0)
        terminal=f["collision"] or f["offroad"] or f["success"] or f["terminated"] or f["truncated"]
        stop=terminal or (trigger is not None and k-trigger+1==WINDOW) or k+1==MAX_STEPS
        require(stop==(k==len(frames)-1),"missing/extra episode steps")
    window=[] if trigger is None else frames[trigger:]
    cat=any(f["collision"] or f["offroad"] for f in window)
    success=any(f["success"] for f in window) and not cat
    complete=bool(window and (len(window)==WINDOW or cat or success))
    tail=window[-20:]
    progress=sum(f["progress_m"] for f in window)
    tail_progress=sum(f["progress_m"] for f in tail)
    tail_speed=float(np.mean([f["post_speed"] for f in tail])) if tail else None
    durable=bool(complete and not cat and (success or (len(tail)==20 and tail_progress>=1. and tail_speed>=.5)))
    # Explicit bounded measured return, with catastrophe dominating any progress.
    reward=None if not complete else (-1. if cat else 1. if success else
                .25+.25*math.tanh(max(0.,progress)/20.) if durable else 0.)
    return dict(lineage=lineage,seed=seed,rep=rep,split=grouping(seed),assigned_arm=arm,
                marginal_propensity=.5,trigger=trigger,features=context,world_steps=len(frames),
                outcome_steps=len(window),complete_outcome=complete,changed_steps=changed,positive_changed_steps=positive,
                catastrophic=bool(cat),success=bool(success),durable=durable,progress_m=progress,
                tail_progress_m=tail_progress,tail_mean_speed_mps=tail_speed,reward=reward,
                episode_collision=any(f["collision"] for f in frames),episode_offroad=any(f["offroad"] for f in frames))

def complete_rows(rows):
    return [r for r in rows if r["complete_outcome"]]

def support(rows):
    fit=defaultdict(lambda:{0:[],1:[]});check=defaultdict(lambda:{0:[],1:[]})
    for r in complete_rows(rows):
        (fit if r["split"]=="fit" else check)[r["seed"]][r["assigned_arm"]].append(r)
    differences={};positive=[];negative=[];both=[]
    for seed,arms in sorted(fit.items()):
        if not arms[0] or not arms[1]:continue
        both.append(seed)
        diff=float(np.mean([r["reward"] for r in arms[1]])-np.mean([r["reward"] for r in arms[0]]))
        differences[str(seed)]=diff
        # Intention-to-treat: never filter return based on realized action.
        # Count effective support separately before permitting any fitting.
        if any(r["positive_changed_steps"]>0 for r in arms[1]):
            if diff>=MARGIN:positive.append(seed)
            elif diff<=-MARGIN:negative.append(seed)
    check_both=sorted(s for s,a in check.items() if a[0] and a[1])
    effect_seeds=sorted(s for s,a in fit.items() if any(r["positive_changed_steps"]>0 for r in a[1]))
    gate=len(positive)>=2 and len(negative)>=2 and set(check_both)==set(CHECK_SEEDS)
    return dict(fit_both_assignment_seeds=both,fit_effective_restart_seeds=effect_seeds,
                fit_mean_return_contrast_by_seed=differences,fit_restart_supported_seeds=positive,
                fit_keep_supported_seeds=negative,internal_check_both_assignment_seeds=check_both,
                feasibility_gate=gate)

def weighted_rows(rows):
    counts=defaultdict(int)
    for r in rows:counts[r["seed"]]+=1
    w=np.array([1./counts[r["seed"]] for r in rows],dtype=np.float64);return w/w.sum()

def fit_contrast(rows):
    """Fixed ridge on randomized transformed returns; no historical labels.

    2*(2*A-1)*R is an unbiased contrast target under marginal randomization
    in this acquisition design. Seed weights prevent prolific episodes from
    dominating; no independence or generalization claim.
    """
    require(support(rows)["feasibility_gate"],"live outcome support gate failed")
    fit=[r for r in complete_rows(rows) if r["split"]=="fit"]
    x=np.asarray([r["features"] for r in fit],dtype=float)
    y=np.asarray([2*(2*r["assigned_arm"]-1)*r["reward"] for r in fit],dtype=float)
    w=weighted_rows(fit)
    mean=(w[:,None]*x).sum(axis=0)
    scale=np.sqrt((w[:,None]*(x-mean)**2).sum(axis=0));scale=np.where(scale>=.01,scale,1.)
    z=np.column_stack([np.ones(len(x)),(x-mean)/scale])
    penalty=np.diag([0.]+[RIDGE]*x.shape[1])
    beta=np.linalg.solve(z.T@(w[:,None]*z)+penalty,z.T@(w*y))
    intercept=float(w@y)
    digest=hashlib.sha256(json.dumps(fit,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
    model=dict(schema="r1_live_recovery_offline_contrast_v1",feature_names=list(FEATURE_NAMES),mean=mean.tolist(),scale=scale.tolist(),
               coefficients=beta.tolist(),intercept_only_control=intercept,decision_margin=MARGIN,ridge=RIDGE,
               fit_rows=len(fit),fit_seed_ids=sorted({r["seed"] for r in fit}),fit_data_sha256=digest)
    check=[r for r in complete_rows(rows) if r["split"]=="internal_check"];weights=weighted_rows(check)
    def choices(r):
        pred=float(beta[0]+np.dot(beta[1:],(np.asarray(r["features"])-mean)/scale))
        return {"keep":0,"intercept_only":int(intercept>MARGIN),"conditional":int(pred>MARGIN)}
    evaluation={}
    for name in ("keep","intercept_only","conditional"):
        selected=np.array([choices(r)[name] for r in check])
        assigned=np.array([r["assigned_arm"] for r in check]);reward=np.array([r["reward"] for r in check])
        evaluation[name]={"matched_assignment_rows":int((selected==assigned).sum()),
                          "restart_selected_rows":int(selected.sum()),
                          "exploratory_ipw_value":float(weights@(2*(selected==assigned)*reward))}
    return model,{"rows":len(check),"seed_ids":sorted({r["seed"] for r in check}),"policies":evaluation,
                  "claim_boundary":"Internal logged-policy diagnostic only, not actual candidate rollouts or independent validation."}
