"""Check all six training-only stage receipts and reconstruct label coverage from NPZ rows."""
import argparse
import hashlib
import json
from pathlib import Path
import numpy as np
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS
from r1_progress_training_label_contract import STAGES,LINEAGES,FIELDS,summarize_arrays,coverage_gate,require
from prepare_r1_progress_training_labels import SUPPORT

def read(p): return json.loads(p.read_text())
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();rows={};locks=set()
    for lineage in LINEAGES:
        root=a.input/f"r1-progress-training-labels-{lineage}"
        inp=root/"inputs/input_receipt.json";source=read(inp)
        require(source["lineage"]==lineage and source["support_artifact"]==SUPPORT
                and tuple(source["model_sha256"])==FROZEN_ANCHORS[lineage]
                and source["development_states_used"] is False and source["final_accessed"] is False,
                "input receipt mismatch")
        require(source["selection"]["selected_seeds"]=={k:list(v["seeds"]) for k,v in STAGES.items()},"seed receipt mismatch")
        lock=sha(root/"reports/runtime/pip-freeze.txt")
        require(lock==source["runtime_lock_sha256"],"runtime lock mismatch");locks.add(lock)
        stats={}
        for stage,spec in STAGES.items():
            folder=root/"outputs/labels"/stage;path=folder/"stage.json";r=read(path);m=read(folder/"complete.json")
            require(m["status"]=="complete" and m["stage_sha256"]==sha(path)
                    and r["schema"]=="r1_progress_training_label_stage_v1"
                    and (r["lineage"],r["stage"])==(lineage,stage)
                    and tuple(r["frozen_hashes"])==FROZEN_ANCHORS[lineage]
                    and r["input_receipt_sha256"]==sha(inp),"stage receipt mismatch")
            require(r["spec"]==dict(name=stage,**{**spec,"seeds":list(spec["seeds"])}),"training scenario changed")
            require(r["collection_only"] is True and r["teacher_actions_executed"]==0
                    and all(r[k] is False for k in ("runtime_assist","teacher_labels_approved_for_training",
                            "policy_training_performed","development_states_used","validation_accessed","release_accessed","final_accessed")),
                    "teacher action or forbidden access")
            data=folder/"training_labels.npz";require(sha(data)==r["data_sha256"],"data hash mismatch")
            with np.load(data,allow_pickle=False) as z:
                require(tuple(z.files)==FIELDS,"NPZ fields changed")
                computed=summarize_arrays({k:z[k] for k in z.files},stage)
            require(computed==r["stats"] and r["teacher_queries"]==computed["samples"],"coverage/teacher receipt mismatch")
            stats[stage]=computed
        episodes=[e for s in stats.values() for e in s["episodes"]]
        require(len(episodes)==10,"pilot episode count mismatch")
        rows[str(lineage)]=dict(stages=stats,coverage=coverage_gate(episodes))
    require(len(locks)==1,"runtime lock drift")
    total={k:sum(s[k] for l in rows.values() for s in l["stages"].values())
           for k in ("samples","teacher_valid","post_wait","held","positive_candidates",
                     "low_risk_proxy_positive_candidates","nonpositive_teacher_candidates")}
    result=dict(schema="r1_progress_training_label_pilot_v1",status="collection_audited_not_approved_for_training",
                unique_training_scenarios=10,training_collections=30,total=total,lineages=rows,
                all_lineage_exploratory_support_gate_pass=all(r["coverage"]["exploratory_support_gate_pass"] for r in rows.values()),
                teacher_actions_executed=0,policy_training_performed=False,development_states_used=False,final_accessed=False,
                teacher_labels_approved_for_training=False,promoted=False,
                claim_boundary="Observed teacher suggestions only; road-tangent risk is not intersection clearance. Collection is not raw policy evaluation. Teacher validity and conflict-label audit must precede any fitting.")
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"total":total,"coverage":{k:v["coverage"] for k,v in rows.items()},
                      "all_lineage_exploratory_support_gate_pass":result["all_lineage_exploratory_support_gate_pass"],
                      "final_accessed":False},indent=2))

if __name__=="__main__": main()
