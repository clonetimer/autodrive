"""Read-only aggregate of new dense training collections. Preserve blocked labels."""
import argparse,json,hashlib
from pathlib import Path
import numpy as np
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS
from r1_progress_conflict_label_contract import STAGES,LINEAGES,FIELDS,QUALITY_SOURCE,summarize_arrays,inspect_geometry,require
from r1_progress_training_label_contract import coverage_gate

def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def json_receipt(value):
    """Normalize only JSON container representation; preserve every key/value."""
    return json.loads(json.dumps(value,allow_nan=False))

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();result={};locks=set()
    expected={k:{**v,"seeds":list(v["seeds"])} for k,v in STAGES.items()}
    for l in LINEAGES:
        root=a.input/f"r1-progress-conflict-labels-{l}"
        inp=root/"inputs/input_receipt.json";source=read(inp)
        require(source["lineage"]==l and tuple(source["model_sha256"])==FROZEN_ANCHORS[l]
                and source["label_quality_source"]==QUALITY_SOURCE and source["new_training_profiles"]==expected
                and source["development_states_used"] is False and source["final_accessed"] is False,"input provenance mismatch")
        lock=sha(root/"reports/runtime/pip-freeze.txt");locks.add(lock)
        require(lock==source["runtime_lock_sha256"],"runtime lock mismatch")
        stage="intersection_stress_dense";folder=root/"outputs/labels"/stage
        r=read(folder/"stage.json");marker=read(folder/"complete.json")
        require(marker["status"]=="complete" and marker["stage_sha256"]==sha(folder/"stage.json")
                and r["schema"]=="r1_progress_conflict_label_stage_v1" and (r["lineage"],r["stage"])==(l,stage)
                and r["spec"]==dict(name=stage,**expected[stage])
                and tuple(r["frozen_hashes"])==FROZEN_ANCHORS[l] and r["input_receipt_sha256"]==sha(inp),
                "wrong collection stage")
        env=r["env_config"]
        require(env["backend"]=="metadrive" and env["observation"]=="state"
                and env["metadrive_traffic_density"]==.22 and env["metadrive_map"]=="SXT"
                and env["state_schema_version"]==4 and env["dt"]==.1
                and env["num_agents"]==1 and env["neighbors"]==6 and env["dataset"] is None
                and env["safety_supervisor"] is False and env["route_assist"] is False,
                "wrong simulation profile")
        require(r["collection_only"] is True and r["teacher_actions_executed"]==0
                and all(r[k] is False for k in ("runtime_assist","teacher_labels_approved_for_training",
                          "policy_training_performed","development_states_used","validation_accessed","release_accessed","final_accessed")),
                "forbidden action or access")
        data=folder/"training_labels.npz";geo=folder/"pre_step_geometry.jsonl.gz"
        require(sha(data)==r["data_sha256"] and sha(geo)==r["geometry_sha256"],"NPZ or geometry digest mismatch")
        with np.load(data,allow_pickle=False) as z:
            require(tuple(z.files)==FIELDS,"unexpected arrays")
            arr={k:z[k] for k in FIELDS}
        stats=summarize_arrays(arr,stage);geometry=inspect_geometry(arr,geo)
        require(json_receipt(stats)==r["stats"] and json_receipt(geometry)==r["geometry_stats"] and r["teacher_queries"]==stats["samples"],
                "stored diagnostic mismatches reconstructed rows")
        result[str(l)]={"stats":stats,"geometry":geometry,"original_support_gate":coverage_gate(stats["episodes"])}
    require(len(locks)==1,"runtime lock drift")
    totals={k:sum(x["stats"][k] for x in result.values()) for k in
           ("samples","teacher_valid","post_wait","held","positive_candidates","low_risk_proxy_positive_candidates","nonpositive_teacher_candidates")}
    geometry_totals={k:sum(x["geometry"]["counts"][k] for x in result.values())
                     for k in result["101"]["geometry"]["counts"]}
    report=dict(schema="r1_progress_conflict_label_pilot_v1",status="collection_audited_labels_not_approved",
                source_quality=QUALITY_SOURCE,profile=expected,unique_training_scenarios=7,collection_episodes=21,
                total=totals,geometry_totals=geometry_totals,lineages=result,
                original_support_gate_all=all(x["original_support_gate"]["exploratory_support_gate_pass"] for x in result.values()),
                geometry_support_gate_all=all(x["geometry"]["exploratory_geometry_support_gate"] for x in result.values()),
                teacher_actions_executed=0,teacher_labels_approved_for_training=False,policy_training_performed=False,
                development_states_used=False,final_accessed=False,promoted=False,
                claim_boundary="New traffic profile on gradient-only seeds. Full geometry witnesses are approximate, not right-of-way labels. No training or raw performance claim.")
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"total":totals,"geometry_totals":geometry_totals,
                      "lineage_support":{l:{"original":v["original_support_gate"],
                        "geometry_gate":v["geometry"]["exploratory_geometry_support_gate"],
                        "distinct_seed_counts":v["geometry"]["distinct_seed_counts"]} for l,v in result.items()},
                      "original_support_gate_all":report["original_support_gate_all"],
                      "geometry_support_gate_all":report["geometry_support_gate_all"],
                      "final_accessed":False},indent=2))

if __name__=="__main__":main()
