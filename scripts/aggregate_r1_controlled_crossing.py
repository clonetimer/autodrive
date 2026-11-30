"""Verify actual fixture rows, matched initial states, and report class support only."""
import argparse,hashlib,json
from pathlib import Path
import numpy as np
from r1_controlled_crossing_contract import *
from r1_progress_intervention_contract import match_entry,actual_clearance
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS

def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    rows=[];locks=set();total=0
    for l in LINEAGES:
        root=a.input/f"r1-controlled-crossing-{l}";inp=root/"inputs/input_receipt.json";i=read(inp)
        lock=sha(root/"reports/runtime/pip-freeze.txt");locks.add(lock)
        require(lock==i["runtime_lock_sha256"] and i["prior_intervention_source"]==SOURCE and tuple(i["model_sha256"])==FROZEN_ANCHORS[l]
                and i["synthetic_training_only"] is True,"wrong input")
        for profile in PROFILES:
            records={}
            for arm in ARMS:
                folder=root/"outputs/branches"/profile/arm;p=folder/"branch.json";r=read(p);m=read(folder/"complete.json")
                require(m["status"]=="complete" and m["sha256"]==sha(p)
                        and r["schema"]=="r1_controlled_crossing_branch_v1" and (r["lineage"],r["profile"],r["arm"])==(l,profile,arm)
                        and tuple(r["frozen_hashes"])==FROZEN_ANCHORS[l] and r["input_sha256"]==sha(inp)
                        and r["synthetic_training_only"] is True and r["real_metadrive"] is True
                        and r["teacher_queries"]==0 and all(r[k] is False for k in ("background_reactive","training_performed","labels_approved",
                                        "development_states_used","validation_accessed","release_accessed","final_accessed")),"invalid fixture branch")
                require(sha(folder/"fixture/sd_r1_fixture.pkl")==r["fixture_sha256"],"fixture bytes mismatch")
                require(r["coordinate_receipt"]==coordinate_receipt({"old_origin_in_current_coordinate":r["coordinate_receipt"]["source_origin_in_runtime_xy"]}),"coordinate provenance mismatch")
                require(initial_check(r["initial_geometry"],profile)==r["initial_receipt"],"initial receipt drift")
                for f in r["frames"]:
                    require(np.array_equal(action_for(f["frozen_action"],arm,f["offset"]),np.asarray(f["applied_action"],np.float32))
                            and actual_clearance(f["geometry"])==f["clearance_m"]
                            and scene_receipt(f["geometry"],profile,f["offset"]+1)==f["traffic_receipt"],"raw trace mismatch")
                require(metrics(r["frames"],r["initial_geometry"])==r["metrics"],"metric mismatch")
                total+=len(r["frames"]);records[arm]=r
            b=records["frozen"]
            matched=len({r["fixture_sha256"] for r in records.values()})==1 and all(match_entry(
                r["initial_state"],r["initial_geometry"],b["initial_state"],b["initial_geometry"])["match"] for r in records.values())
            rows.append(dict(lineage=l,profile=profile,matched=matched,metrics={k:r["metrics"] for k,r in records.items()}))
    require(len(rows)==12 and len(locks)==1,"matrix incomplete")
    # Do not count unmatched cells as paired evidence. Fixed observable outcome
    # contrasts are diagnostics only; no labels are constructed here.
    usable=[r for r in rows if r["matched"]]
    unsafe=lambda x:x["collision"] or x["offroad"]
    progress_contrasts=[r for r in usable if r["profile"]=="clear" and not unsafe(r["metrics"]["moderate"])
                        and r["metrics"]["moderate"]["progress_m"]-r["metrics"]["frozen"]["progress_m"]>=1.]
    wait_contrasts=[r for r in usable if r["profile"]!="clear" and unsafe(r["metrics"]["maximum"])
                    and not unsafe(r["metrics"]["wait_then_moderate"])]
    result=dict(schema="r1_controlled_crossing_pilot_v1",status="diagnostic_only_labels_blocked",
                unique_synthetic_fixtures=4,lineage_fixture_pairs=12,branches=60,world_steps=total,
                matched_pairs=len(usable),clear_progress_contrasts=len(progress_contrasts),
                wait_vs_maximum_catastrophic_contrasts=len(wait_contrasts),
                rows=rows,teacher_queries=0,new_training=False,labels_approved=False,final_accessed=False,promoted=False,
                claim_boundary="Synthetic controlled crossing in real MetaDrive ScenarioEnv; nonreactive traffic replay, not independent procedural performance or validated right-of-way. No model fitting or promotion.")
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps(result,indent=2))

if __name__=="__main__":main()
