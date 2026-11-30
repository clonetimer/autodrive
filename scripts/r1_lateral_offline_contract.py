"""Fixed offline lateral head-only contrast, no deployment or simulator."""
from __future__ import annotations
import numpy as np

LINEAGES=(101,202,303)
ARMS=("continuation_control","intersection_supervision")
BC_SEEDS=tuple(range(55000,55030))
CURVE_SEEDS=tuple(range(56000,56012))
CHECK_SEEDS=tuple(BC_SEEDS[2::3])+tuple(CURVE_SEEDS[2::3])
INTERSECTION_SEEDS=tuple(range(55018,55024))
EPOCHS=12
BATCH=256
LR=3e-4
ANCHOR_COEF=.1
STRONG_TURN=.1
MIN_REL_GAIN=.05
MAX_OTHER_MAE_REGRESSION=.005

def require(ok,msg):
    if not ok:raise ValueError(msg)

def split(seeds):
    a=np.asarray(seeds)
    require(set(map(int,a))==set(BC_SEEDS+CURVE_SEEDS),"wrong original seed roster")
    check=np.isin(a,CHECK_SEEDS)
    return np.flatnonzero(~check),np.flatnonzero(check)

def projected(target,base,maximum):
    require(0<maximum<=.5,"invalid original correction limit")
    return np.clip(target,np.maximum(-1.,base-maximum),np.minimum(1.,base+maximum)).astype(np.float32)

def construct_targets(raw,base,frozen,group,maximum,arm):
    require(arm in ARMS,"unknown arm")
    raw,base,frozen,group=map(np.asarray,(raw,base,frozen,group))
    require(raw.shape==base.shape==frozen.shape==group.shape,"misaligned target arrays")
    require(set(group)=={"curve_route_teacher","bc_intersection_idm","bc_other_idm"},"wrong source groups")
    learn=(group=="curve_route_teacher")
    if arm=="intersection_supervision":learn|=group=="bc_intersection_idm"
    target=frozen.astype(np.float32,copy=True)
    target[learn]=projected(raw[learn],base[learn],maximum)
    return target

def report_metric(pred,target,mask):
    pred=np.asarray(pred);target=np.asarray(target);mask=np.asarray(mask,bool)
    require(pred.shape==target.shape==mask.shape and mask.any(),"empty/misaligned metric")
    error=pred[mask]-target[mask]
    return {"rows":int(mask.sum()),"mae":float(np.mean(abs(error))),"mse":float(np.mean(error**2))}

def metrics(pred,target,seed,group,idx):
    p=np.asarray(pred);t=np.asarray(target);s=np.asarray(seed);g=np.asarray(group)
    mask=np.zeros(len(s),bool);mask[idx]=True
    inter=mask&(g=="bc_intersection_idm")
    strong=inter&(abs(t)>STRONG_TURN)
    by_seed={str(k):report_metric(p,t,strong&(s==k)) for k in sorted(set(map(int,s[inter])))}
    return {"intersection":report_metric(p,t,inter),"intersection_strong":report_metric(p,t,strong),
            "intersection_strong_by_seed":by_seed,
            "curve_teacher":report_metric(p,t,mask&(g=="curve_route_teacher")),
            "other_bc_teacher":report_metric(p,t,mask&(g=="bc_other_idm"))}

def offline_gate(frozen,control,treatment):
    a,b,c=(x["intersection_strong"]["mae"] for x in (frozen,control,treatment))
    gain_a=(a-c)/max(a,1e-12);gain_b=(b-c)/max(b,1e-12)
    seeds=set(frozen["intersection_strong_by_seed"])
    require(seeds==set(control["intersection_strong_by_seed"])==set(treatment["intersection_strong_by_seed"])
            =={"55020","55023"},"wrong internal intersection check seeds")
    improved=all(treatment["intersection_strong_by_seed"][s]["mae"]<min(
                frozen["intersection_strong_by_seed"][s]["mae"],control["intersection_strong_by_seed"][s]["mae"]) for s in seeds)
    regressions={k:treatment[k]["mae"]-frozen[k]["mae"] for k in ("curve_teacher","other_bc_teacher")}
    return {"relative_strong_turn_mae_gain_vs_frozen":gain_a,"relative_strong_turn_mae_gain_vs_matched_control":gain_b,
            "both_internal_seeds_improve":improved,"preservation_mae_delta":regressions,
            "exploratory_offline_gate":gain_a>=MIN_REL_GAIN and gain_b>=MIN_REL_GAIN and improved
                    and all(d<=MAX_OTHER_MAE_REGRESSION for d in regressions.values())}
