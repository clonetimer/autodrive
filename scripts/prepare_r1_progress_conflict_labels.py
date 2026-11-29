"""Require the accepted blocked #45 audit before dense training collection."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import subprocess
import sys
from audit_r1_progress_training_support import archive, j, require, digest
from r1_progress_conflict_label_contract import QUALITY_SOURCE,STAGES

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lineage",type=int,choices=(101,202,303),required=True)
    p.add_argument("--archives",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();a.archives.mkdir(parents=True,exist_ok=True)
    with archive(QUALITY_SOURCE,a.archives) as z:
        report=j(z,"r1_progress_label_quality.json")
    require(report["schema"]=="r1_progress_label_quality_audit_v1"
            and report["status"]=="audit_complete_labels_blocked"
            and report["totals"]["positive"]==report["totals"]["positive_at_maximum"]==2482
            and report["totals"]["negative"]==0
            and report["teacher_labels_approved_for_training"] is False and report["final_accessed"] is False,
            "wrong label-quality audit or prior gate unexpectedly passed")
    subprocess.run([sys.executable,str(Path(__file__).with_name("prepare_r1_progress_training_labels.py")),
                   "--lineage",str(a.lineage),"--archives",str(a.archives),"--output",str(a.output)],check=True)
    path=a.output/"input_receipt.json"
    r=json.loads(path.read_text())
    require(r["selection"]["selected_seeds"]["intersection_stress"]==list(STAGES["intersection_stress_dense"]["seeds"]),
            "dense pilot changes gradient-domain seeds")
    r["label_quality_source"]=QUALITY_SOURCE
    r["new_training_profiles"]={k:{**v,"seeds":list(v["seeds"])} for k,v in STAGES.items()}
    path.write_text(json.dumps(r,indent=2,allow_nan=False)+"\n")

if __name__=="__main__": main()
