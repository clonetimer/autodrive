"""Reaccept exact existing #46 archives; never instantiate simulator or teacher."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from audit_r1_gpl_v43_p3_archives import stage_zip,ROOT
from audit_r1_progress_training_support import require

SOURCE=ROOT/"docs/r1_dense_label_archive_sources.json"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archives",type=Path,required=True)
    p.add_argument("--work",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    source=json.loads(SOURCE.read_text())
    require(source["schema"]=="r1_dense_label_archive_sources_v1"
            and source["run"]==46283414451
            and source["head"]=="6867453e63ee9a301b7f65d343fa73c84abaceb7","wrong frozen source")
    expected={f"r1-progress-conflict-labels-{l}" for l in (101,202,303)}
    require(len(source["artifacts"])==3 and {x["name"] for x in source["artifacts"]}==expected
            and len({x["id"] for x in source["artifacts"]})==3,"wrong archive roster")
    a.archives.mkdir(parents=True,exist_ok=True)
    require(not a.work.exists() or not any(a.work.iterdir()),"choose empty work")
    for item in source["artifacts"]:
        stage_zip(item,a.work/item["name"],a.archives)
    subprocess.run([sys.executable,str(ROOT/"scripts/aggregate_r1_progress_conflict_labels.py"),
                    "--input",str(a.work),"--output",str(a.output)],check=True)
    result=json.loads(a.output.read_text())
    require(result["schema"]=="r1_progress_conflict_label_pilot_v1"
            and result["status"]=="collection_audited_labels_not_approved"
            and result["collection_episodes"]==21 and result["unique_training_scenarios"]==7
            and all(result[k] is False for k in ("teacher_labels_approved_for_training","policy_training_performed",
                                                "development_states_used","final_accessed","promoted")),
            "unexpected recovered summary")
    result["source_archive_receipt"]=source
    result["all_source_archive_bytes_verified"]=True
    result["new_rollouts"]=0
    result["new_teacher_queries"]=0
    result["recovery_fix"]="JSON lists vs Python tuples in visible_proxy receipts only; no numerical tolerance or gate change."
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"total":result["total"],"geometry_totals":result["geometry_totals"],
                      "original_support_gate_all":result["original_support_gate_all"],
                      "geometry_support_gate_all":result["geometry_support_gate_all"],
                      "new_rollouts":0,"new_teacher_queries":0,"final_accessed":False},indent=2))

if __name__=="__main__":main()
