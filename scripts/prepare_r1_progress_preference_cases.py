"""Pin the accepted sources and build one fixed earliest held-state case per eligible original seed."""
import argparse,gzip,json
from pathlib import Path
import numpy as np
from audit_r1_gpl_v43_p3_archives import stage_zip,ROOT
from audit_r1_progress_training_support import digest,coverage_masks
from r1_progress_preference_contract import *

def read(p):return json.loads(Path(p).read_text())

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lineage",type=int,choices=LINEAGES,required=True)
    p.add_argument("--archives",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();a.archives.mkdir(parents=True,exist_ok=True);a.output.mkdir(parents=True,exist_ok=True)
    stage_zip(CROSSING_SOURCE,a.output/"crossing",a.archives)
    cross=read(a.output/"crossing/r1_controlled_crossing.json")
    require(cross["schema"]=="r1_controlled_crossing_pilot_v1" and cross["branches"]==60
            and cross["matched_pairs"]==12 and cross["world_steps"]==5258
            and cross["clear_progress_contrasts"]==0 and cross["wait_vs_maximum_catastrophic_contrasts"]==5
            and cross["labels_approved"] is False and cross["new_training"] is False and cross["final_accessed"] is False,
            "wrong accepted synthetic result")
    stage_zip(SHORT_SOURCE,a.output/"short",a.archives)
    short=read(a.output/"short/r1_progress_intervention.json")
    require(short["planned_branches"]==20 and short["matched_cases"]==5 and short["world_steps"]==8052
            and short["labels_approved"] is False and short["final_accessed"] is False,"wrong accepted short pilot")
    manifest=read(ROOT/"docs/r1_dense_label_archive_sources.json")
    require(manifest["run"]==46283414451 and manifest["head"]=="6867453e63ee9a301b7f65d343fa73c84abaceb7","wrong original dense archive")
    stage_zip(DENSE_SUMMARY,a.output/"accepted",a.archives)
    summary=read(a.output/"accepted/r1_progress_conflict_labels.json")
    require(summary["source_archive_receipt"]==manifest and summary["all_source_archive_bytes_verified"] is True
            and summary["total"]["held"]==2925 and summary["total"]["nonpositive_teacher_candidates"]==0
            and summary["teacher_labels_approved_for_training"] is False and summary["final_accessed"] is False,
            "wrong original dense acceptance")
    item=next(r for r in manifest["artifacts"] if r["name"]==f"r1-progress-conflict-labels-{a.lineage}")
    stage_zip(item,a.output/"original",a.archives)
    f=a.output/"original/outputs/labels/intersection_stress_dense"
    receipt=read(f/"stage.json")
    data=f/"training_labels.npz";geo=f/"pre_step_geometry.jsonl.gz"
    require(digest(data.read_bytes())==receipt["data_sha256"] and digest(geo.read_bytes())==receipt["geometry_sha256"]
            and receipt["lineage"]==a.lineage,"original dense data changed")
    with np.load(data,allow_pickle=False) as z:arr={k:z[k] for k in z.files}
    require(set(map(int,arr["seed"]))==set(SEEDS),"source seed roster mismatch")
    _,_,waited,_=coverage_masks(arr["state"],arr["seed"],arr["step"])
    held=waited&(arr["base_action"][:,1]<=0)&(abs(arr["policy_action"][:,1]-arr["base_action"][:,1])<=.05)
    eligible=held&(arr["step"]<=801-HORIZON)
    selected=[]
    exclusions=[]
    for seed in SEEDS:
        idx=np.flatnonzero(eligible&(arr["seed"]==seed))
        if not len(idx):
            exclusions.append({"seed":seed,"reason":"no_eligible_held_state_with_100_steps_remaining"})
            continue
        i=int(idx[0]);selected.append((seed,int(arr["step"][i]),i))
    require(tuple((s,k) for s,k,_ in selected)==CASES[a.lineage],"fixed earliest-eligible roster changed")
    wanted={(s,k) for s,k,_ in selected};records={}
    with gzip.open(geo,"rt") as stream:
        for line in stream:
            g=json.loads(line);key=(g["seed"],g["step"])
            if key in wanted:
                require(key not in records,"duplicate geometry key")
                records[key]=g
    require(set(records)==wanted,"missing entry geometry")
    roster=[]
    for seed,step,i in selected:
        prefix=np.flatnonzero((arr["seed"]==seed)&(arr["step"]<step))
        require(len(prefix)==step-1 and np.array_equal(arr["step"][prefix],np.arange(1,step)),"prefix not contiguous")
        history=np.concatenate([arr["state"][prefix[-(HISTORY-1):]],arr["state"][i:i+1]],axis=0)
        require(history.shape==(HISTORY,62),"entry history not available")
        dst=a.output/f"{seed}-{step}";dst.mkdir()
        np.savez_compressed(dst/"prefix.npz",action=arr["executed_action"][prefix],state=arr["state"][prefix],
                           entry=arr["state"][i],history=history)
        (dst/"geometry.json").write_text(json.dumps(records[seed,step],allow_nan=False))
        roster.append({"seed":seed,"step":step,"split":split(seed),
                       "prefix_sha256":digest((dst/"prefix.npz").read_bytes()),
                       "geometry_sha256":digest((dst/"geometry.json").read_bytes())})
    (a.output/"cases.json").write_text(json.dumps({"schema":"r1_progress_preference_cases_v1","lineage":a.lineage,
         "source":item,"accepted_summary":DENSE_SUMMARY,"crossing_source":CROSSING_SOURCE,"short_source":SHORT_SOURCE,
         "cases":roster,"excluded":exclusions,"development_states_used":False,"final_accessed":False},indent=2)+"\n")
if __name__=="__main__":main()
