"""Read-only audit: compare two existing raw frozen R1 repetitions, not new rollouts."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
import statistics

from audit_r1_gpl_v43_p3_archives import ROOT, stage_zip
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS, check_stage_receipts, digest, read, require
from r1_intersection_shadow_analysis import STAGES, LINEAGES, EPS, PHYSICAL, TAIL_FIELDS

SOURCE=ROOT/"docs/r1_intersection_reproducibility_sources.json"
OUTCOMES=("success","collision","out_of_road","truncated")


def close(a,b):
    return math.isclose(float(a),float(b),rel_tol=EPS,abs_tol=EPS)


def compare_raw(a,b,ta,tb):
    require(a["seed"]==b["seed"] and a["agent"]==b["agent"],"misaligned raw episodes")
    categorical=[key for key in OUTCOMES if a[key]!=b[key]]
    physical=[key for key in PHYSICAL if not close(a[key],b[key])]
    if a["steps"]!=b["steps"]: physical.append("steps")
    tail_diffs=[]
    compared=0
    if ta is None or tb is None:
        if not (ta is None and tb is None): tail_diffs.append("tail_availability")
    else:
        x={r["step"]:r for r in ta["trace"]}; y={r["step"]:r for r in tb["trace"]}
        require(len(x)==len(ta["trace"]) and len(y)==len(tb["trace"]),"duplicate tail step")
        if set(x)!=set(y): tail_diffs.append("tail_step_roster")
        for step in sorted(set(x)&set(y)):
            p,q=x[step],y[step]
            compared+=1
            if any(not close(p[k],q[k]) for k in TAIL_FIELDS): tail_diffs.append("tail_physics")
            if len(p["action"])!=2 or len(q["action"])!=2 or any(not close(i,j) for i,j in zip(p["action"],q["action"])):
                tail_diffs.append("tail_action")
    return {"categorical_match":not categorical,"episode_metric_match":not categorical and not physical,
            "strict_receipt_match":not categorical and not physical and not tail_diffs,
            "outcome_differences":categorical,"episode_metric_differences":physical,
            "failure_tail_differences":sorted(set(tail_diffs)),"failure_tail_samples_compared":compared}


def raw_tail_hold(tail):
    if tail is None:
        return None
    t=tail["trace"]
    require(t and all(x["dt"]>0 for x in t),"empty or invalid trace")
    require(all(a["step"]+1==b["step"] for a,b in zip(t,t[1:])),"noncontiguous raw tail")
    def held(x):
        return (x["speed"]<.5 and x["route_completion"]<.95
                and x["learned_adapter_base_longitudinal"]<=0
                and abs(x["learned_adapter_applied_longitudinal"]-x["learned_adapter_base_longitudinal"])<=.05
                and x["risk"]["front_risk"]<=.1 and x["risk"]["rear_risk"]<=.1)
    def avg(k): return statistics.fmean(x[k] for x in t)
    return {"samples":len(t),"observed_time_span_s":t[-1]["time"]-t[0]["time"],
            "hold_proxy_samples":sum(held(x) for x in t),"all_tail_samples_hold_proxy":all(held(x) for x in t),
            "mean_speed_mps":avg("speed"),"end_route_completion":t[-1]["route_completion"],
            "mean_base_pedal":avg("learned_adapter_base_longitudinal"),
            "mean_abs_applied_gpl_delta":statistics.fmean(abs(x["learned_adapter_applied_longitudinal"]-x["learned_adapter_base_longitudinal"]) for x in t),
            "max_front_risk":max(x["risk"]["front_risk"] for x in t),
            "max_rear_risk":max(x["risk"]["rear_risk"] for x in t),
            "navigation_commands":sorted({x.get("navigation_command","unknown") for x in t})}


def load_raw(root,lineage,suite):
    folder=root/"outputs"/str(lineage)/"v42"/suite
    p=folder/"suite_report.json"; report=read(p)
    require(report.get("schema")=="r1_gpl_v43_dev_suite_v1"
            and report["status"]=="development_evaluation_complete_not_promoted"
            and (report["lineage"],report["arm"],report["suite"])==(lineage,"v42",suite)
            and report["cohort_id"]=="R1-GPL-v43-P3-DEV-66000-66026"
            and tuple(report[k] for k in ("base_model_sha256","curve_adapter_sha256","longitudinal_adapter_sha256"))==FROZEN_ANCHORS[lineage]
            and report["teacher_calls"]==0
            and all(report.get(k) is False for k in ("runtime_safety_supervisor","route_assist","validation_accessed","release_accessed","final_accessed","promoted")),
            "raw frozen reference identity mismatch")
    check_stage_receipts(p,report,suite)
    return folder,digest(root/"reports/runtime/pip-freeze.txt")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archives",type=Path,required=True)
    p.add_argument("--work",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    source=read(SOURCE)
    require(source["schema"]=="r1_intersection_reproducibility_sources_v1"
            and [r["run"] for r in source["raw_repetitions"]]==[46259598989,46259834794]
            and source["shadow"]["run"]==46277086104,"wrong immutable source roster")
    expected={f"r1-gpl-v43-dev-{l}-v42-{s}" for l in LINEAGES for s in ("capability","interaction")}
    a.archives.mkdir(parents=True,exist_ok=True)
    require(not a.work.exists() or not any(a.work.iterdir()),"choose empty work")
    roots={}
    for run in source["raw_repetitions"]:
        require(len(run["artifacts"])==6 and {r["name"] for r in run["artifacts"]}==expected,"missing raw reference arm")
        for item in run["artifacts"]:
            root=a.work/str(run["run"])/item["name"]
            stage_zip(item,root,a.archives);roots[run["run"],item["name"]]=root
    stage_zip(source["shadow"]["summary"],a.work/"shadow",a.archives)
    shadow=read(a.work/"shadow/r1_intersection_shadow.json")
    require(shadow["schema"]=="r1_intersection_shadow_aggregate_v1"
            and shadow["status"]=="diagnostic_evidence_blocked" and shadow["rollouts"]==18
            and shadow["source_eval_run"]==46259834794 and shadow["teacher_actions_executed"]==0
            and shadow["training_performed"] is False and shadow["final_accessed"] is False,"unexpected shadow receipt")
    shadow_rows={(r["lineage"],r["stage"],r["episode"]["seed"]):r for r in shadow["results"]}
    require(len(shadow_rows)==18,"incomplete shadow roster")
    comparisons=[];locks=set()
    for lineage in LINEAGES:
        for stage,(suite,seeds) in STAGES.items():
            stages=[]
            for run in source["raw_repetitions"]:
                folder,lock=load_raw(roots[run["run"],f"r1-gpl-v43-dev-{lineage}-v42-{suite}"],lineage,suite)
                locks.add(lock)
                ev=read(folder/stage/"evaluation.json")
                tails={r["seed"]:r for r in read(folder/stage/"failure_traces.json")}
                stages.append((ev,tails))
            require(stages[0][0]["env_config"]==stages[1][0]["env_config"],"raw environment differs")
            episodes=[{r["seed"]:r for r in ev["episodes"]} for ev,_ in stages]
            require(all(set(e)==set(seeds) for e in episodes),"seed mismatch")
            for seed in seeds:
                x,y=episodes[0][seed],episodes[1][seed]
                tx,ty=stages[0][1].get(seed),stages[1][1].get(seed)
                s=shadow_rows[lineage,stage,seed]
                require(all(s["original_episode"][k]==y[k] for k in ("steps",*OUTCOMES,*PHYSICAL)),
                        "shadow references wrong original raw episode")
                c=compare_raw(x,y,tx,ty)
                comparisons.append({"lineage":lineage,"stage":stage,"seed":seed,
                  "raw_comparison":c,"raw_outcomes":[{k:e[k] for k in OUTCOMES} for e in (x,y)],
                  "raw_steps":[x["steps"],y["steps"]],"raw_completion":[x["route_completion"],y["route_completion"]],
                  "raw_terminal_hold_proxy":[raw_tail_hold(tx),raw_tail_hold(ty)],
                  "shadow_strict_receipt_match":s["replay_equivalence"]["match"],
                  "shadow_outcome_match":all(s["episode"][k]==y[k] for k in OUTCOMES),
                  "shadow_idm_coverage":s["teacher_disagreement"]["idm_coverage"],
                  "shadow_longest_progress_disagreement_s":s["teacher_disagreement"]["teacher_progress_disagreement_longest_seconds"]})
    require(len(comparisons)==18 and len(locks)==1,"incomplete raw matrix or runtime lock drift")
    persistent=[{"lineage":r["lineage"],"seed":r["seed"]} for r in comparisons
                if all(t is not None and t["all_tail_samples_hold_proxy"] and t["observed_time_span_s"]>=3.9
                       for t in r["raw_terminal_hold_proxy"])]
    result={"schema":"r1_intersection_reproducibility_audit_v1","status":"archive_audit_complete",
            "source":source,"unique_scenarios":6,"paired_lineage_scene_keys":18,
            "raw_categorical_matches":sum(r["raw_comparison"]["categorical_match"] for r in comparisons),
            "raw_episode_metric_matches":sum(r["raw_comparison"]["episode_metric_match"] for r in comparisons),
            "raw_strict_receipt_matches":sum(r["raw_comparison"]["strict_receipt_match"] for r in comparisons),
            "shadow_categorical_matches":sum(r["shadow_outcome_match"] for r in comparisons),
            "shadow_strict_receipt_matches":sum(r["shadow_strict_receipt_match"] for r in comparisons),
            "persistent_raw_terminal_hold_proxy":persistent,"comparisons":comparisons,
            "shadow_acceptance":"blocked_unchanged",
            "claim_boundary":"Repeated raw receipt differences do not identify the source of simulator variation or establish whether teacher calls affect dynamics. Terminal raw risk is a road-tangent proxy; it is not right-of-way clearance. Full success trajectories were not archived. No causal or performance promotion.",
            "new_rollouts":0,"new_training":False,"final_accessed":False,"promoted":False}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({k:v for k,v in result.items() if k not in ("comparisons","source")},indent=2))

if __name__=="__main__":
    main()
