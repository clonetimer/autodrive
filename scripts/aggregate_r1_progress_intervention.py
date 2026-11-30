"""Reconstruct branch intervention evidence; never turn a short branch into a label."""
import argparse,json,hashlib
from pathlib import Path
import numpy as np
from r1_progress_intervention_contract import *
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS

def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    cases=[];locks=set();steps=0;queries=0;branch_steps=0
    for l,seed,step,kind in CASES:
        root=a.input/f"r1-progress-intervention-{l}"
        cases_path=root/"cases/cases.json";roster=read(cases_path)
        inp=read(root/"inputs/input_receipt.json");lock=sha(root/"reports/runtime/pip-freeze.txt");locks.add(lock)
        require(lock==inp["runtime_lock_sha256"] and tuple(inp["model_sha256"])==FROZEN_ANCHORS[l]
                and roster["accepted_summary"]==DENSE_SUMMARY and roster["final_accessed"] is False,"input receipt mismatch")
        case=next(c for c in roster["cases"] if (c["seed"],c["step"],c["kind"])==(seed,step,kind))
        branches={}
        for arm in ARMS:
            folder=root/"outputs/branches"/f"{seed}-{step}"/arm;path=folder/"branch.json";r=read(path);m=read(folder/"complete.json")
            require(m["status"]=="complete" and m["sha256"]==sha(path)
                    and r["schema"]=="r1_progress_intervention_branch_v1"
                    and r["lineage"]==l and r["case"]==case and r["arm"]==arm
                    and r["source_cases_sha256"]==sha(cases_path) and tuple(r["frozen_hashes"])==FROZEN_ANCHORS[l]
                    and all(r[k] is False for k in ("training_performed","development_states_used","validation_accessed","release_accessed","final_accessed","labels_approved"))
                    and r["teacher_actions_executed"]==0,"invalid branch receipt")
            require(0<=r["prefix_steps"]<=step-1 and r["teacher_prefix_queries"]==r["prefix_steps"],"bad prefix resources")
            if r["entry_match"]["match"]:
                require(r["prefix_steps"]==step-1 and r["entry_state"] is not None and r["frames"],"missing accepted branch")
                for f in r["frames"]:
                    require(np.array_equal(branch_action(f["frozen_action"],arm,f["offset"]),np.asarray(f["applied_action"],np.float32)),"branch intervention mismatch")
                    require(actual_clearance(f["post_geometry"])==f["clearance_m"],"clearance mismatch")
                require(branch_metrics(r["frames"],r["entry_geometry"])==r["metrics"],"branch metrics mismatch")
            else:
                require(not r["frames"] and r["metrics"] is None,"intervention despite entry mismatch")
            steps+=r["prefix_steps"]+len(r["frames"]);queries+=r["teacher_prefix_queries"];branch_steps+=len(r["frames"])
            branches[arm]=r
        pair_match=all(r["entry_match"]["match"] for r in branches.values())
        if pair_match:
            ref=branches["frozen"]
            pair_match=all(match_entry(r["entry_state"],r["entry_geometry"],ref["entry_state"],ref["entry_geometry"])["match"] for r in branches.values())
        cases.append({"lineage":l,"seed":seed,"step":step,"kind":kind,"all_four_matched":pair_match,
                      "entry_checks":{k:v["entry_match"] for k,v in branches.items()},
                      "metrics":{k:v["metrics"] for k,v in branches.items()},"interpretable":pair_match})
    require(len(cases)==5 and len(locks)==1,"wrong matrix")
    report=dict(schema="r1_progress_intervention_pilot_v1",status="diagnostic_only_labels_blocked",
                cases=cases,planned_branches=20,matched_cases=sum(c["all_four_matched"] for c in cases),
                world_steps=steps,prefix_teacher_queries=queries,intervention_and_followup_steps=branch_steps,
                new_training=False,labels_approved=False,final_accessed=False,promoted=False,
                claim_boundary="Matched observed state and physical scene within preregistered engineering tolerances, not identical hidden simulator state. Short interventions are not ground truth right of way or long-run driving metrics. Unmatched cases cannot support paired comparisons.")
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps(report,indent=2))

if __name__=="__main__":main()
