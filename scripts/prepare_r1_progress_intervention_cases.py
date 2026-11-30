"""Verify original dense collections, extract fixed state/prefix targets, never inspect final data."""
import argparse,gzip,json
from pathlib import Path
import numpy as np
from audit_r1_gpl_v43_p3_archives import stage_zip,ROOT
from audit_r1_progress_training_support import require,digest,coverage_masks
from r1_progress_conflict_label_contract import full_scene_proxy,HYPOTHESES
from audit_r1_progress_label_quality import sweep_proxy
from r1_progress_intervention_contract import CASES,DENSE_SUMMARY
from prepare_r1_progress_conflict_labels import main as _unused

def read(p):return json.loads(p.read_text())

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lineage",type=int,choices=(101,202,303),required=True)
    p.add_argument("--archives",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();a.archives.mkdir(parents=True,exist_ok=True);a.output.mkdir(parents=True,exist_ok=True)
    manifest=read(ROOT/"docs/r1_dense_label_archive_sources.json")
    require(manifest["run"]==46283414451 and manifest["head"]=="6867453e63ee9a301b7f65d343fa73c84abaceb7","wrong dense source")
    summary_dir=a.output/"accepted"
    stage_zip(DENSE_SUMMARY,summary_dir,a.archives)
    s=read(summary_dir/"r1_progress_conflict_labels.json")
    require(s["source_archive_receipt"]==manifest and s["all_source_archive_bytes_verified"] is True
            and s["total"]["held"]==2925 and s["total"]["nonpositive_teacher_candidates"]==0
            and s["original_support_gate_all"] is False and s["geometry_support_gate_all"] is False
            and s["teacher_labels_approved_for_training"] is False and s["final_accessed"] is False,"incorrect accepted stop gate")
    item=next(r for r in manifest["artifacts"] if r["name"]==f"r1-progress-conflict-labels-{a.lineage}")
    raw=a.output/"original"
    stage_zip(item,raw,a.archives)
    f=raw/"outputs/labels/intersection_stress_dense";receipt=read(f/"stage.json")
    data=f/"training_labels.npz";geo=f/"pre_step_geometry.jsonl.gz"
    require(digest(data.read_bytes())==receipt["data_sha256"] and digest(geo.read_bytes())==receipt["geometry_sha256"],"source arrays changed")
    with np.load(data,allow_pickle=False) as z:arr={k:z[k] for k in z.files}
    _,_,waited,_=coverage_masks(arr["state"],arr["seed"],arr["step"])
    held=waited&(arr["base_action"][:,1]<=0)&(abs(arr["policy_action"][:,1]-arr["base_action"][:,1])<=.05)
    pos=held&arr["teacher_valid"]&(arr["teacher_action"][:,1]>=.2)&(arr["front_risk"]<=.1)&(arr["rear_risk"]<=.1)
    conflict_seeds={r["seed"] for l in s["lineages"].values() for r in l["geometry"]["witness_rows"] if any(v["flag"] for v in r["full_proxy"])}
    records={}
    with gzip.open(geo,"rt") as stream:
        for line in stream:
            r=json.loads(line);records[(r["seed"],r["step"])]=r
    # Fixed case selection verified against original records, not the duplicate run.
    cases=[c for c in CASES if c[0]==a.lineage]
    roster=[]
    for _,seed,step,kind in cases:
        idx=np.flatnonzero((arr["seed"]==seed)&(arr["step"]==step))
        require(len(idx)==1 and pos[idx[0]],"not an original eligible held row")
        i=int(idx[0]);g=records[seed,step]
        full=[full_scene_proxy(g,*q) for q in HYPOTHESES]
        vis=[sweep_proxy(arr["state"][i:i+1],*q) for q in HYPOTHESES]
        if kind=="full_scene_witness":
            require(any(v["flag"] for v in full),"witness no longer flagged")
            earliest=min(r["step"] for r in s["lineages"][str(a.lineage)]["geometry"]["witness_rows"] if r["seed"]==seed and any(v["flag"] for v in r["full_proxy"]))
            require(earliest==step,"not first original witness")
        else:
            require(seed not in conflict_seeds and all(v["known"] and not v["flag"] for v in full)
                    and all(not flag[0] and not unknown[0] for flag,_,unknown in vis),"control not unflagged")
        prefix=np.flatnonzero((arr["seed"]==seed)&(arr["step"]<step))
        require(len(prefix)==step-1 and np.array_equal(arr["step"][prefix],np.arange(1,step)),"incomplete source prefix")
        name=f"{seed}-{step}";dst=a.output/name;dst.mkdir()
        np.savez_compressed(dst/"prefix.npz",action=arr["executed_action"][prefix],state=arr["state"][prefix],entry=arr["state"][i])
        (dst/"geometry.json").write_text(json.dumps(g,allow_nan=False))
        roster.append({"seed":seed,"step":step,"kind":kind,"source_teacher_pedal":float(arr["teacher_action"][i,1]),
                       "prefix_sha256":digest((dst/"prefix.npz").read_bytes()),"geometry_sha256":digest((dst/"geometry.json").read_bytes())})
    (a.output/"cases.json").write_text(json.dumps({"lineage":a.lineage,"source":item,"accepted_summary":DENSE_SUMMARY,
         "cases":roster,"development_states_used":False,"final_accessed":False},indent=2)+"\n")

if __name__=="__main__":main()
