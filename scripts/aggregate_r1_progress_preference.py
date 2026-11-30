"""Validate actual branches and create context-level, masked outcome preferences."""
import argparse,json,hashlib
from pathlib import Path
import numpy as np
from r1_progress_preference_contract import *
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS

def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    rows=[];locks=set();world=0;queries=0;branch_steps=0;excluded=[]
    for l in LINEAGES:
        root=a.input/f"r1-progress-preferences-{l}"
        cp=root/"cases/cases.json";roster=read(cp)
        inp=read(root/"inputs/input_receipt.json")
        lock=sha(root/"reports/runtime/pip-freeze.txt");locks.add(lock)
        require(lock==inp["runtime_lock_sha256"] and tuple(inp["model_sha256"])==FROZEN_ANCHORS[l]
                and roster["schema"]=="r1_progress_preference_cases_v1" and roster["lineage"]==l
                and roster["accepted_summary"]==DENSE_SUMMARY and roster["crossing_source"]==CROSSING_SOURCE
                and roster["short_source"]==SHORT_SOURCE and roster["development_states_used"] is False
                and roster["final_accessed"] is False,"input receipt mismatch")
        require(tuple((c["seed"],c["step"]) for c in roster["cases"])==CASES[l],"wrong case roster")
        require({e["seed"] for e in roster["excluded"]}==set(SEEDS)-{s for s,_ in CASES[l]},"wrong exclusions")
        excluded.extend({"lineage":l,**e} for e in roster["excluded"])
        for case in roster["cases"]:
            seed,step=case["seed"],case["step"]
            require(case["split"]==split(seed),"seed grouping mismatch")
            source=root/"cases"/f"{seed}-{step}"
            require(sha(source/"prefix.npz")==case["prefix_sha256"] and sha(source/"geometry.json")==case["geometry_sha256"],"reference bytes changed")
            with np.load(source/"prefix.npz",allow_pickle=False) as z:
                target=z["entry"];ref_history=z["history"]
                require(len(z["state"])==len(z["action"])==step-1
                        and np.array_equal(ref_history[-1],target),"source prefix invalid")
            reference=read(source/"geometry.json");branches={}
            for arm in ARMS:
                folder=root/"outputs/branches"/f"{seed}-{step}"/arm;p=folder/"branch.json";r=read(p);m=read(folder/"complete.json")
                require(m["status"]=="complete" and m["sha256"]==sha(p)
                        and r["schema"]=="r1_progress_preference_branch_v1" and r["lineage"]==l
                        and r["case"]==case and r["arm"]==arm and r["source_cases_sha256"]==sha(cp)
                        and tuple(r["frozen_hashes"])==FROZEN_ANCHORS[l] and r["teacher_actions_executed"]==0
                        and all(r[k] is False for k in ("training_performed","development_states_used","validation_accessed",
                                                      "release_accessed","final_accessed","labels_approved")),"invalid branch receipt")
                require(0<=r["prefix_steps"]<=step-1 and r["teacher_prefix_queries"]==r["prefix_steps"],"resource mismatch")
                if r["entry_state"] is not None:
                    em=match_entry(r["entry_state"],r["entry_geometry"],target,reference)
                    hm=history_match(r["entry_history"],ref_history)
                    require(hm==r["history_check"],"history receipt mismatch")
                    if not hm["match"]:em["match"]=False;em["differences"].append("entry_history")
                    require(em==r["entry_match"],"entry receipt mismatch")
                if r["entry_match"]["match"]:
                    require(r["prefix_steps"]==step-1 and r["frames"] and np.array_equal(
                            np.asarray(r["entry_state"],np.float32),np.asarray(r["frames"][0]["pre_state"],np.float32)),"missing accepted entry")
                    for frame in r["frames"]:
                        require(np.array_equal(branch_action(frame["frozen_action"],arm,frame["offset"]),np.asarray(frame["applied_action"],np.float32))
                                and actual_clearance(frame["post_geometry"])==frame["clearance_m"],"branch action or clearance mismatch")
                    require(branch_metrics(r["frames"],r["entry_geometry"])==r["metrics"],"metric mismatch")
                else:require(not r["frames"] and r["metrics"] is None,"unmatched intervention")
                world+=r["prefix_steps"]+len(r["frames"]);queries+=r["teacher_prefix_queries"];branch_steps+=len(r["frames"])
                branches[arm]=r
            matched=all(r["entry_match"]["match"] for r in branches.values())
            if matched:
                f=branches["frozen"]
                matched=all(match_entry(r["entry_state"],r["entry_geometry"],f["entry_state"],f["entry_geometry"])["match"]
                            and history_match(r["entry_history"],f["entry_history"])["match"] for r in branches.values())
            metrics={k:r["metrics"] for k,r in branches.items()}
            rows.append({"lineage":l,"seed":seed,"step":step,"split":case["split"],"matched":matched,
                         "source":case,"entry_state":branches["frozen"]["entry_state"] if matched else None,
                         "entry_history":branches["frozen"]["entry_history"] if matched else None,
                         "frozen_entry_action":branches["frozen"]["frames"][0]["frozen_action"] if matched else None,
                         "checks":{k:{"entry":r["entry_match"],"history":r["history_check"]} for k,r in branches.items()},
                         "metrics":metrics,"preferences":comparisons(metrics) if matched else []})
    require(len(rows)==18 and len(excluded)==3 and len(locks)==1,"wrong fixed matrix")
    supports={str(l):support([r for r in rows if r["lineage"]==l]) for l in LINEAGES}
    counts={reason:sum(p["reason"]==reason for r in rows for p in r["preferences"]) for reason in
            ("observed_catastrophe_avoidance","observed_route_success","sustained_progress_advantage","incomplete_horizon","both_catastrophic","no_supported_preference")}
    result=dict(schema="r1_progress_preference_data_v1",status="training_only_outcome_preferences_not_approved_for_fitting",
                source_dense=DENSE_SUMMARY,source_crossing=CROSSING_SOURCE,source_short=SHORT_SOURCE,
                unique_seed_ids=list(SEEDS),excluded=excluded,planned_contexts=18,planned_branches=72,
                matched_contexts=sum(r["matched"] for r in rows),world_steps=world,teacher_prefix_queries=queries,
                branch_steps=branch_steps,preference_counts=counts,lineage_support=supports,rows=rows,
                support_all=all(s["exploratory_preference_support"] for s in supports.values()),
                wait_safety_support_all=all(s["direct_wait_safety_support"] for s in supports.values()),
                training_performed=False,labels_approved=False,development_states_used=False,final_accessed=False,promoted=False,
                claim_boundary="Schedule preferences on observed matched entry histories, not per-step action labels, right of way or generalization. Internal seed groups are old gradient-training domains, not independent test.")
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps({k:v for k,v in result.items() if k!="rows"},indent=2))
    print(json.dumps([{"lineage":r["lineage"],"seed":r["seed"],"step":r["step"],"matched":r["matched"],
                       "metrics":r["metrics"],"preferences":r["preferences"]} for r in rows],indent=2))
if __name__=="__main__":main()
