"""Training-only counterfactual preference contract; not a runtime controller.

A preference compares complete measured consequences of a *schedule* on the
same observed entry state. It is not a per-frame action target or safe-passage
certificate. No preference is emitted for an unmatched or ambiguous pair.
"""
from __future__ import annotations
from itertools import combinations
import math
import numpy as np

from r1_progress_intervention_contract import match_entry,actual_clearance,STATE_ATOL,require,DENSE_SUMMARY

LINEAGES=(101,202,303)
SEEDS=(50807,51804,51806,51807,52800,52806,52809)
CASES={101:((51804,405),(51806,397),(51807,309),(52806,388),(52809,330)),
       202:((50807,458),(51804,222),(51806,246),(51807,243),(52800,246),(52806,240),(52809,224)),
       303:((51804,252),(51806,261),(51807,258),(52800,290),(52806,251),(52809,466))}
ARMS=("frozen","wait","moderate","wait_then_moderate")
# Seed-level grouping in the existing gradient-only domain, NOT a new test set.
INTERNAL_CHECK_SEEDS=(51806,52806)
HORIZON=100
INTERVENTION_STEPS=30
HISTORY=11
TAIL=20
CROSSING_SOURCE={"id":15343953841,"sha256":"935092de24a12d72b3d1a7692f304c20a7871d7e0210d5474f586e1d40a132ce"}
SHORT_SOURCE={"id":15341860080,"sha256":"c37b561dfbfb79d0e29f7ffc1265642193eb590e0bdb6af4c8bb6556f6048b3c"}

def split(seed):
    require(seed in SEEDS,"unknown seed")
    return "internal_check" if seed in INTERNAL_CHECK_SEEDS else "fit"

def branch_action(frozen,arm,offset):
    a=np.asarray(frozen,dtype=np.float32).copy()
    require(a.shape==(2,) and np.isfinite(a).all() and (abs(a)<=1).all(),"invalid policy action")
    require(arm in ARMS and 0<=offset<HORIZON,"invalid schedule")
    if arm=="wait_then_moderate":
        if offset<30:a[1]=-.2
        elif offset<60:a[1]=.25
    elif arm!="frozen" and offset<30:
        a[1]={"wait":-.2,"moderate":.25}[arm]
    return a

def history_match(a,b):
    x=np.asarray(a,dtype=np.float64);y=np.asarray(b,dtype=np.float64)
    require(x.shape==y.shape==(HISTORY,62) and np.isfinite(x).all() and np.isfinite(y).all(),"invalid entry history")
    delta=float(np.max(abs(x-y)))
    return {"match":delta<=STATE_ATOL,"max_abs_delta":delta}

def branch_metrics(frames,entry):
    require(0<len(frames)<=HORIZON and [f["offset"] for f in frames]==list(range(len(frames))),"invalid frame roster")
    require(all(len(f["pre_state"])==62 and np.isfinite(f["pre_state"]).all() for f in frames),"bad policy observations")
    catastrophic=any(f["collision"] or f["offroad"] for f in frames)
    success=any(f["success"] for f in frames) and not catastrophic
    require(not any(f["collision"] or f["offroad"] or f["terminated"] or f["truncated"] or f["success"] for f in frames[:-1]),"nonterminal prefix contains terminal flag")
    completed=(len(frames)==HORIZON or success or catastrophic)
    tail=frames[-TAIL:]
    tail_progress=sum(f["progress_m"] for f in tail)
    tail_speed=float(np.mean([f["speed"] for f in tail]))
    durable=not catastrophic and completed and (success or
           (len(tail)==TAIL and tail_progress>=1. and tail_speed>=.5))
    clear=[f["clearance_m"] for f in frames if f["clearance_m"] is not None]
    return {"steps":len(frames),"complete_comparison_horizon":completed,
            "collision":any(f["collision"] for f in frames),"offroad":any(f["offroad"] for f in frames),
            "success":success,"catastrophic":catastrophic,"durable_progress":durable,
            "signed_progress_m":sum(f["progress_m"] for f in frames),
            "completion_delta":frames[-1]["post_geometry"]["completion"]-entry["completion"],
            "tail_progress_m":tail_progress,"tail_mean_speed_mps":tail_speed,
            "end_speed_mps":frames[-1]["speed"],"min_circle_clearance_m":min(clear) if clear else None}

def preference(a,b):
    """Return a direct measured pairwise preference or an explicit abstention."""
    if not a["complete_comparison_horizon"] or not b["complete_comparison_horizon"]:
        return None,"incomplete_horizon"
    if a["catastrophic"]!=b["catastrophic"]:
        return ("a" if not a["catastrophic"] else "b"),"observed_catastrophe_avoidance"
    if a["catastrophic"]:
        return None,"both_catastrophic"
    if a["success"]!=b["success"]:
        return ("a" if a["success"] else "b"),"observed_route_success"
    gain=a["signed_progress_m"]-b["signed_progress_m"]
    if gain>=1. and a["durable_progress"]:
        return "a","sustained_progress_advantage"
    if gain<=-1. and b["durable_progress"]:
        return "b","sustained_progress_advantage"
    return None,"no_supported_preference"

def comparisons(metrics):
    rows=[]
    for a,b in combinations(ARMS,2):
        pick,reason=preference(metrics[a],metrics[b])
        rows.append({"arm_a":a,"arm_b":b,"preferred":a if pick=="a" else b if pick=="b" else None,
                     "reason":reason})
    return rows

def support(rows):
    # Count distinct scenario IDs, never correlated pairs or lineage repeats
    # as independent scenes. An exploratory feasibility gate, not promotion.
    up=set();keep=set();wait_safety=set();check_up=set();check_keep=set()
    for r in rows:
        if not r["matched"]:continue
        for p in r["preferences"]:
            if p["preferred"] is None:continue
            arms={p["arm_a"],p["arm_b"]}
            seed=r["seed"];fitting=r["split"]=="fit"
            if "frozen" in arms:
                if p["preferred"]=="frozen":(keep if fitting else check_keep).add(seed)
                else:(up if fitting else check_up).add(seed)
            if fitting and "moderate" in arms and p["preferred"] in ("wait","wait_then_moderate") and p["reason"]=="observed_catastrophe_avoidance":
                wait_safety.add(seed)
    return {"fit_change_seeds":sorted(up),"fit_preserve_seeds":sorted(keep),
            "fit_wait_safety_seeds":sorted(wait_safety),"internal_check_change_seeds":sorted(check_up),
            "internal_check_preserve_seeds":sorted(check_keep),
            "exploratory_preference_support":len(up)>=2 and len(keep)>=2 and bool(check_up or check_keep),
            "direct_wait_safety_support":len(wait_safety)>=2}
