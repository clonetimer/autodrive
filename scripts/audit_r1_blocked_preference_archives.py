"""Rebuild the failed #53 feasibility gate from immutable archives, without simulation."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from audit_r1_gpl_v43_p3_archives import stage_zip,ROOT
from audit_r1_progress_training_support import require,digest

SOURCE=ROOT/"docs/r1_blocked_preference_archive_sources.json"

def read(p):return json.loads(p.read_text())

def main():
    p=argparse.ArgumentParser();p.add_argument("--archives",type=Path,required=True);p.add_argument("--work",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    src=read(SOURCE)
    require(src["schema"]=="r1_blocked_preference_archive_v1" and src["run"]==46349151756
            and src["head"]=="33397e08afd1adcce30e3125d68dc2c27cb36e34","wrong blocked preference source")
    expected={f"r1-progress-preferences-{l}" for l in (101,202,303)}|{"r1-progress-preferences-summary"}
    require(len(src["artifacts"])==4 and {v["name"] for v in src["artifacts"]}==expected,"wrong archive roster")
    a.archives.mkdir(parents=True,exist_ok=True)
    require(not a.work.exists() or not any(a.work.iterdir()),"choose empty work")
    for item in src["artifacts"]:stage_zip(item,a.work/item["name"],a.archives)
    original=read(a.work/"r1-progress-preferences-summary/r1_progress_preference.json")
    computed=a.work/"reconstructed.json"
    # Original aggregate validates all source case, branch and history receipts.
    subprocess.run([sys.executable,str(ROOT/"scripts/aggregate_r1_progress_preference.py"),
                    "--input",str(a.work),"--output",str(computed)],check=True,stdout=subprocess.DEVNULL)
    require(read(computed)==original,"original blocked summary not reproduced")
    require(original["matched_contexts"]==6 and original["planned_contexts"]==18
            and original["planned_branches"]==72 and original["world_steps"]==24272
            and original["preference_counts"]["sustained_progress_advantage"]==17
            and original["preference_counts"]["observed_catastrophe_avoidance"]==0
            and original["support_all"] is False and original["wait_safety_support_all"] is False
            and original["training_performed"] is False and original["labels_approved"] is False
            and original["final_accessed"] is False,"not original blocked study")
    counts=Counter(k for r in original["rows"] if not r["matched"] for k in r["checks"]["frozen"]["entry"]["differences"])
    require(dict(counts)=={"ego":1,"traffic":11,"route":1,"state":9,"entry_history":11},"mismatch count drift")
    result={"schema":"r1_blocked_preference_reacceptance_v1","source":src,"source_summary_sha256":digest(computed.read_bytes()),
            "matched_contexts":6,"blocked_contexts":12,"frozen_branch_mismatch_counts":dict(counts),
            "support_all":False,"wait_safety_support_all":False,"prior_labels_approved":False,
            "new_rollouts":0,"new_teacher_queries":0,"training_performed":False,"final_accessed":False}
    a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps(result,indent=2))
if __name__=="__main__":main()
