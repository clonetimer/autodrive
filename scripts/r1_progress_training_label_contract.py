"""Training-only pilot: fixed original GPL gradient-domain scene roster and label diagnostics."""
from __future__ import annotations
import numpy as np
from audit_r1_progress_training_support import coverage_masks, validate_episode_rows, require

LINEAGES=(101,202,303)
STAGES={
    "intersection_yield":dict(metadrive_map="SXT",traffic_density=.04,target_speed=8.,max_steps=700,seeds=(50300,51300,52301)),
    "intersection_stress":dict(metadrive_map="SXT",traffic_density=.08,target_speed=8.5,max_steps=800,
                               seeds=(50807,51804,51806,51807,52800,52806,52809)),
}
FIELDS=("state","seed","step","base_action","policy_action","executed_action","teacher_action","teacher_valid",
        "teacher_error","front_risk","rear_risk","safe_target_mps","road_heading","ego_pose",
        "post_speed","post_completion","collision","out_of_road","success","truncated")


def verify_roster(receipt,support):
    cumulative=[];hold=set();profiles={k:[] for k in STAGES}
    for r in receipt["rounds"]:
        for item in r["collection"]:
            spec=item["spec"]; seeds=spec["seeds"];cumulative.extend(seeds)
            if spec["name"] in profiles:
                profiles[spec["name"]].append(spec)
        hold.update(sorted(set(cumulative))[2::3])
    require(len(cumulative)==len(set(cumulative))==300,"wrong original GPL training roster")
    require(all(s in range(50000,53000) for s in cumulative),"nontraining original seed")
    for stage,p in STAGES.items():
        candidates=[]
        for spec in profiles[stage]:
            require(all(spec[k]==p[k] for k in ("metadrive_map","traffic_density","target_speed","max_steps")),
                    "original profile mismatch")
            candidates.extend(spec["seeds"])
        require(set(p["seeds"])<=set(candidates)-hold,"pilot seed not in gradient-only original stage")
    # Choose every training-only stress seed with nonpositive post-wait support in all three lineages.
    recurrent=set.intersection(*(set(support["lineages"][str(l)]["gpl"]["by_stage"]["intersection_stress"]
                                      ["post_wait_nonpositive_scenario_ids"]) for l in LINEAGES))
    stress=sorted((recurrent-hold)&{s for p in profiles["intersection_stress"] for s in p["seeds"]})
    require(stress==list(STAGES["intersection_stress"]["seeds"]),"fixed stress selection differs from audited gradient support")
    # First eligible yield seed per original cumulative round, not selected by dev performance.
    eligible=[min(s for p in profiles["intersection_yield"] for s in p["seeds"]
                  if 50000+i*1000<=s<51000+i*1000 and s not in hold) for i in range(3)]
    require(eligible==list(STAGES["intersection_yield"]["seeds"]),"yield control selection mismatch")
    return {"excluded_original_holdout_seed_count":len(hold),"selected_seeds":{s:list(p["seeds"]) for s,p in STAGES.items()}}


def summarize_arrays(a,stage):
    p=STAGES[stage];n=len(a["state"])
    require(tuple(a)==FIELDS and n>0 and all(len(v)==n for v in a.values()),"pilot array schema mismatch")
    require(a["state"].shape==(n,62) and a["ego_pose"].shape==(n,4),"invalid observation/pose shape")
    for k in ("base_action","policy_action","executed_action","teacher_action"):
        require(a[k].shape==(n,2) and np.isfinite(a[k]).all() and (np.abs(a[k])<=1).all(),"bad action array")
    require(all(np.isfinite(v).all() for v in a.values() if v.dtype.kind in "fiu"),"nonfinite row")
    require(np.array_equal(a["policy_action"],a["executed_action"]),"teacher action changed behavior policy")
    valid=a["teacher_valid"];require(valid.dtype.kind=="b","invalid teacher mask")
    require(np.array_equal(valid,a["teacher_error"]==""),"teacher error mask mismatch")
    require((a["teacher_action"][~valid]==0).all(),"unavailable teacher target must be masked sentinel")
    validate_episode_rows(a["seed"],a["step"],p["seeds"],p["max_steps"])
    require(((a["front_risk"]>=0)&(a["front_risk"]<=1)&(a["rear_risk"]>=0)&(a["rear_risk"]<=1)).all(),"invalid risk values")
    _,_,waited,_=coverage_masks(a["state"],a["seed"],a["step"])
    held=waited & (a["base_action"][:,1]<=0) & (np.abs(a["policy_action"][:,1]-a["base_action"][:,1])<=.05)
    positive=held & valid & (a["teacher_action"][:,1]>=.2)
    proxy_low=(a["front_risk"]<=.1)&(a["rear_risk"]<=.1)
    negative=held & valid & (a["teacher_action"][:,1]<=0)
    per_seed=[]
    for s in p["seeds"]:
        m=a["seed"]==s;end=np.flatnonzero(m)[-1]
        require(not np.any((a["collision"]|a["out_of_road"]|a["success"]|a["truncated"])[m][:-1]),
                "early terminal flag")
        per_seed.append(dict(seed=int(s),steps=int(m.sum()),valid_teacher=int((m&valid).sum()),
                             post_wait=int((m&waited).sum()),held=int((m&held).sum()),
                             positive_candidates=int((m&positive).sum()),
                             low_risk_proxy_positive_candidates=int((m&positive&proxy_low).sum()),
                             nonpositive_teacher_candidates=int((m&negative).sum()),
                             completion=float(a["post_completion"][end]),
                             success=bool(a["success"][end]),collision=bool(a["collision"][end]),
                             out_of_road=bool(a["out_of_road"][end]),truncated=bool(a["truncated"][end])))
    return dict(samples=n,teacher_valid=int(valid.sum()),post_wait=int(waited.sum()),
                held=int(held.sum()),positive_candidates=int(positive.sum()),
                low_risk_proxy_positive_candidates=int((positive&proxy_low).sum()),
                nonpositive_teacher_candidates=int(negative.sum()),episodes=per_seed)


def coverage_gate(episodes):
    valid=all(e["valid_teacher"]/e["steps"]>=.95 for e in episodes)
    positives=[e for e in episodes if e["low_risk_proxy_positive_candidates"]>0]
    negatives=[e for e in episodes if e["nonpositive_teacher_candidates"]>0]
    return dict(teacher_coverage_at_least_95pct_every_episode=valid,
                positive_rows=sum(e["low_risk_proxy_positive_candidates"] for e in episodes),
                positive_scenario_count=len(positives),
                nonpositive_rows=sum(e["nonpositive_teacher_candidates"] for e in episodes),
                nonpositive_scenario_count=len(negatives),
                exploratory_support_gate_pass=valid and len(positives)>=2 and len(negatives)>=2
                    and sum(e["low_risk_proxy_positive_candidates"] for e in episodes)>=20
                    and sum(e["nonpositive_teacher_candidates"] for e in episodes)>=20)
