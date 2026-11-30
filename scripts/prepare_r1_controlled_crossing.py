"""Require prior matched training intervention receipt before constructing new fixture."""
import argparse,json,sys,subprocess
from pathlib import Path
from r1_controlled_crossing_contract import SOURCE,require
from audit_r1_gpl_v43_p3_archives import stage_zip

def main():
    p=argparse.ArgumentParser();p.add_argument("--lineage",required=True,type=int,choices=(101,202,303))
    p.add_argument("--archives",required=True,type=Path);p.add_argument("--output",required=True,type=Path);a=p.parse_args()
    a.archives.mkdir(parents=True,exist_ok=True)
    dst=a.output.parent/"intervention_receipt";stage_zip(SOURCE,dst,a.archives)
    r=json.loads((dst/"r1_progress_intervention.json").read_text())
    require(r["schema"]=="r1_progress_intervention_pilot_v1" and r["matched_cases"]==5
            and r["planned_branches"]==20 and r["world_steps"]==8052 and r["labels_approved"] is False
            and r["new_training"] is False and r["final_accessed"] is False,"wrong prior intervention receipt")
    require(all(c["all_four_matched"] and all(not v["collision"] and not v["offroad"] for v in c["metrics"].values()) for c in r["cases"]),"unexpected prior branch outcomes")
    subprocess.run([sys.executable,str(Path(__file__).with_name("prepare_r1_progress_conflict_labels.py")),
         "--lineage",str(a.lineage),"--archives",str(a.archives),"--output",str(a.output)],check=True)
    path=a.output/"input_receipt.json";d=json.loads(path.read_text());d["prior_intervention_source"]=SOURCE
    d["synthetic_training_only"]=True;path.write_text(json.dumps(d,indent=2,allow_nan=False)+"\n")

if __name__=="__main__":main()
