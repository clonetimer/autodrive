"""Read-only audit of original frozen R1 training inputs, not evaluation results."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import zipfile
import numpy as np
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/"docs/r1_progress_training_support_sources.json"
BASE="experiments/r1_rebuild/"
GPL="experiments/r1_scale/train/"
LINEAGES=(101,202,303)
BC_STAGES=("curve_tracking","ramp_merge","bottleneck_yield","intersection_yield","dense_progress")
BC_KEYS=("state","target_action","proposed_action","intervened","severity","seed","step","stage")
CURVE_KEYS=("state","base_action","teacher_steering","teacher_correction","executed_steering","seed")
GPL_KEYS=("state","lateral_action","learner_action","teacher_longitudinal","teacher_longitudinal_correction",
          "executed_action","applied_action","reward","counterfactual_safety_severity","environment_safety_severity",
          "counterfactual_safety_intervention","environment_safety_intervention","collision","out_of_road","success","seed","step")


def require(ok,msg):
    if not ok: raise ValueError(msg)


def digest(raw): return sha256(raw).hexdigest()


def fingerprint(a):
    h=sha256()
    for k in sorted(a):
        v=a[k]
        h.update(k.encode("utf-8")); h.update(str(v.shape).encode("ascii"))
        h.update(str(v.dtype).encode("ascii")); h.update(v.tobytes(order="C"))
    return h.hexdigest()


def archive(item,root):
    p=root/f"{item['id']}.zip"
    if not p.is_file():
        subprocess.run(["curl","--silent","--show-error","--fail","--location","--retry","3",
                        "--header",f"Authorization: Bearer {os.environ['GH_TOKEN']}",
                        "--header","Accept: application/vnd.github+json","--output",str(p),
                        f"https://api.github.com/repos/clonetimer/autodrive/actions/artifacts/{item['id']}/zip"],check=True)
    require(digest(p.read_bytes())==item["sha256"],f"archive digest mismatch {item['id']}")
    print(f"Verified artifact {item['id']} {item['sha256']}",flush=True)
    z=zipfile.ZipFile(p)
    require(len(set(z.namelist()))==len(z.namelist()),"duplicate ZIP paths")
    return z


def j(z,path): return json.loads(z.read(path))


def npz(z,path,keys,expected=None):
    raw=z.read(path)
    if expected is not None: require(digest(raw)==expected,f"NPZ hash mismatch {path}")
    with np.load(BytesIO(raw),allow_pickle=False) as a:
        require(tuple(a.files)==keys,f"NPZ schema mismatch {path}")
        out={k:a[k].copy() for k in keys}
    n=len(out["state"])
    require(n>0 and out["state"].shape==(n,62)
            and all(len(v)==n for v in out.values())
            and all(np.isfinite(v).all() for v in out.values() if v.dtype.kind in "fiu"),
            f"invalid NPZ rows {path}")
    require(out["seed"].ndim==1 and out["seed"].dtype.kind in "iu","invalid seed array")
    if "step" in out: require(out["step"].ndim==1 and out["step"].dtype.kind in "iu","invalid steps")
    return out,digest(raw)


def concat(parts): return {k:np.concatenate([p[k] for p in parts]) for k in parts[0]}


def validate_episode_rows(seed,step,expected,max_steps,*,start_step=1):
    require(set(map(int,np.unique(seed)))==set(expected),"wrong seed roster")
    for s in expected:
        idx=np.flatnonzero(seed==s)
        require(0<len(idx)<=max_steps and np.array_equal(step[idx],np.arange(start_step,start_step+len(idx)))
                and np.all(np.diff(idx)==1),f"noncontiguous training episode {s}")


def coverage_masks(state,seed,step):
    """Pre-step current state follows at least ten consecutive slow incomplete observations."""
    slow=state[:,0]*30<.5
    incomplete=slow & (state[:,9]>.05)
    run=np.zeros(len(state),dtype=np.int32)
    for i in range(len(run)):
        if incomplete[i]:
            same=i>0 and seed[i]==seed[i-1] and step[i]==step[i-1]+1
            run[i]=1+(run[i-1] if same else 0)
    return slow,incomplete,incomplete & (step>10) & (run>=11),run


def coverage(state,seed,step,proposed,target,severity=None):
    slow,incomplete,waited,run=coverage_masks(state,seed,step)
    hold=waited & (proposed<=0)
    def n(m): return int(np.count_nonzero(m))
    return dict(samples=len(state),unique_seeds=len(np.unique(seed)),low_speed_samples=n(slow),
                low_speed_initial_two_steps=n(slow & (step<=2)),low_speed_incomplete_samples=n(incomplete),
                low_speed_positive_target=n(slow & (target>=.2)),
                post_wait_samples=n(waited),post_wait_scenario_ids=sorted(map(int,np.unique(seed[waited]))),
                post_wait_nonpositive_base=n(hold),
                post_wait_nonpositive_scenario_ids=sorted(map(int,np.unique(seed[hold]))),
                post_wait_positive_target=n(waited & (target>=.2)),
                post_wait_nonpositive_to_positive_target=n(hold & (target>=.2)),
                post_wait_nonpositive_low_safety_severity=None if severity is None else n(hold & (severity<=.1)),
                max_consecutive_low_speed_incomplete_steps=int(run.max()))


def audit_base(z,lineage):
    bsha,csha,_=FROZEN_ANCHORS[lineage]
    cfg=j(z,BASE+"ppo_config.json"); rebuild=j(z,BASE+"rebuild.json")
    require(cfg["seed"]==lineage and cfg["env"]["backend"]=="metadrive"
            and cfg["env"]["state_schema_version"]==4 and cfg["env"]["dt"]==.1
            and cfg["env"]["observation"]=="state","wrong state/timestep contract")
    require(rebuild["seed"]==lineage and rebuild["bc_split"]=="r1_rebuild_bc"
            and rebuild["curve_split"]=="r1_rebuild_curve" and rebuild["r1_validation_accessed"] is False
            and rebuild["r1_release_accessed"] is False,"wrong rebuild receipt")
    psha=digest(z.read(BASE+"ppo/model.pt"))
    require((digest(z.read(BASE+"capability/model.pt")),digest(z.read(BASE+"curve/curve_route_adapter.pt")))
            ==(bsha,csha),"wrong frozen anchors")
    require([rebuild["artifacts"][k]["sha256"] for k in ("ppo","base","lateral")]==[psha,bsha,csha],
            "rebuild receipt hashes differ")
    r=j(z,BASE+"capability/result.json")
    require(r["source_sha256"]==psha and r["model_sha256"]==bsha
            and r["method"]=="full_action_metadrive_idm_capability_dagger"
            and r["training_split"]=="r1_rebuild_bc" and r["state_schema_version"]==4
            and r["steering_blend"]==r["longitudinal_blend"]==1.0,"wrong BC receipt")
    a,ah=npz(z,BASE+"capability/capability_dataset.npz",BC_KEYS)
    require(a["target_action"].shape==a["proposed_action"].shape==(len(a["state"]),2)
            and (np.abs(a["target_action"])<=1).all() and (np.abs(a["proposed_action"])<=1).all(),
            "invalid BC actions")
    validate_episode_rows(a["seed"],a["step"],range(55000,55030),300)
    require(len(a["state"])==r["aggregate_collection"]["samples"]
            and r["aggregate_collection"]["unique_seeds"]==30 and len(r["stages"])==5,"BC collection mismatch")
    def bc_stats(a):
        return coverage(a["state"],a["seed"],a["step"],a["proposed_action"][:,1],a["target_action"][:,1])
    stages={}
    for i,name in enumerate(BC_STAGES):
        x=r["stages"][i]; seeds=list(range(55000+i*6,55006+i*6));mask=a["stage"]==name
        require(x["stage"]["name"]==name and x["seeds"]==seeds
                and set(map(int,a["seed"][mask]))==set(seeds)
                and int(mask.sum())==x["new_collection"]["samples"],"BC stage mismatch")
        stages[name]=bc_stats({k:v[mask] for k,v in a.items()})
    require(sum(v["samples"] for v in stages.values())==len(a["state"]),"unknown BC stage")
    cr=j(z,BASE+"curve/result.json")
    require(cr["artifact"]["sha256"]==csha and cr["base_model_sha256"]==bsha
            and cr["split"]=="r1_rebuild_curve" and cr["stages"]==["curve_tracking","ramp_merge"]
            and len(cr["iterations"])==3,"curve receipt mismatch")
    parts=[]
    for i,x in enumerate(cr["iterations"]):
        require(x["iteration"]==i and len(x["collection"])==2,"wrong curve iteration")
        for k,stage in enumerate(cr["stages"]):
            c=x["collection"][k];d,_=npz(z,BASE+f"curve/iteration_{i}/{stage}.npz",CURVE_KEYS)
            seeds=range(56000+i*4+k*2,56002+i*4+k*2)
            require(c["stage"]==stage and c["samples"]==len(d["state"])
                    and set(map(int,d["seed"]))==set(seeds)
                    and {e["seed"]:e["steps"] for e in c["episodes"]}==
                        {s:int((d["seed"]==s).sum()) for s in seeds},"curve chunk mismatch")
            parts.append(d)
        cum=concat(parts)
        require(len(cum["state"])==x["samples_accumulated"] and fingerprint(cum)==x["artifact"]["dataset_sha256"],
                "curve cumulative fingerprint mismatch")
    c,ch=npz(z,BASE+"curve/dataset.npz",CURVE_KEYS)
    require(fingerprint(c)==fingerprint(cum)==cr["artifact"]["dataset_sha256"]
            and len(c["state"])==cr["samples_total"],"curve final fingerprint mismatch")
    return dict(source_ppo_sha256=psha,base_sha256=bsha,curve_sha256=csha,bc_data_sha256=ah,
                bc_state_sha256=digest(a["state"].tobytes()),bc_label_sha256=digest(a["target_action"].tobytes()),
                bc_teacher_execution_blends=[r["steering_blend"],r["longitudinal_blend"]],
                bc=bc_stats(a),bc_by_stage=stages,
                curve=dict(samples=len(c["state"]),unique_seeds=len(np.unique(c["seed"])),
                           low_speed_samples=int((c["state"][:,0]*30<.5).sum()),
                           stages=cr["stages"],intersection_samples=0,longitudinal_teacher_labels=False,
                           data_sha256=ch,dataset_fingerprint=fingerprint(c)),
                ppo=dict(reported_world_steps=rebuild["settings"]["ppo_steps"],raw_transition_states_audited=False))


def audit_gpl(z,lineage):
    b,c,g=FROZEN_ANCHORS[lineage];r=j(z,GPL+"result.json")
    require(r["status"]=="training_complete_not_evaluated" and r["mode"]=="mixed" and r["budget"]==300
            and r["split"]=="r1_train" and len(r["rounds"])==3 and r["validation_accessed"] is False
            and r["release_accessed"] is False,"wrong GPL receipt")
    require(tuple(r["final_artifact"][k] for k in ("base_model_sha256","lateral_adapter_sha256","sha256"))==(b,c,g)
            and digest(z.read(GPL+"iteration_2/adapter.pt"))==g,"GPL anchor mismatch")
    parts=[];by_stage=defaultdict(list);seen=set();hashes=[]
    for i,rr in enumerate(r["rounds"]):
        require(rr["iteration"]==i and len(rr["collection"])==40,"GPL round roster mismatch")
        ix=Counter()
        for item in rr["collection"]:
            spec=item["spec"];stage=spec["name"];index=ix[stage];ix[stage]+=1
            path=GPL+f"iteration_{i}/{stage}_{index:03d}"
            d,h=npz(z,path+".npz",GPL_KEYS,item["data_sha256"])
            raw=z.read(path+".json");meta=json.loads(raw)
            require(digest(raw)==item["metadata_sha256"] and meta==item["summary"]
                    and meta["stage"]==stage and meta["samples"]==len(d["state"]),"GPL metadata mismatch")
            seeds=spec["seeds"]
            require(not seen.intersection(seeds) and all(50000<=s<=52999 for s in seeds),"nontraining/duplicate GPL seed")
            seen.update(seeds)
            validate_episode_rows(d["seed"],d["step"],seeds,spec["max_steps"],start_step=0)
            require({e["seed"]:e["steps"] for e in meta["episodes"]}==
                    {s:int((d["seed"]==s).sum()) for s in seeds},"GPL episode counts mismatch")
            require(d["lateral_action"].shape==(len(d["state"]),2)
                    and d["teacher_longitudinal"].shape==(len(d["state"]),),"GPL action shape mismatch")
            parts.append(d);by_stage[stage].append(d);hashes.append(h)
        require(len(ix)==10 and set(ix.values())=={4},"GPL stage chunk roster mismatch")
        cum=concat(parts)
        require(len(cum["state"])==rr["cumulative_transitions"] and fingerprint(cum)==rr["artifact"]["dataset_sha256"],
                "GPL cumulative fingerprint mismatch")
    require(len(seen)==300 and len(hashes)==120 and fingerprint(cum)==r["final_artifact"]["dataset_sha256"],
            "GPL final fingerprint mismatch")
    def stats(a):
        return coverage(a["state"],a["seed"],a["step"]+1,a["lateral_action"][:,1],a["teacher_longitudinal"],
                        a["counterfactual_safety_severity"])
    return dict(checkpoint_sha256=g,dataset_fingerprint=fingerprint(cum),verified_chunks=len(hashes),
                verified_chunk_sha256=hashes,all=stats(cum),by_stage={k:stats(concat(v)) for k,v in sorted(by_stage.items())},
                label_semantics="Counterfactual SafetySupervisor longitudinal target, not full-action IDM progress supervision.")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archives",required=True,type=Path);p.add_argument("--output",required=True,type=Path)
    a=p.parse_args();a.archives.mkdir(parents=True,exist_ok=True)
    src=json.loads(SOURCE.read_text())
    require(src["schema"]=="r1_progress_training_support_sources_v1"
            and (src["base_run"],src["gpl_run"])==(46129461060,46142768852)
            and [r["lineage"] for r in src["lineages"]]==list(LINEAGES),"wrong source manifest")
    reports={}
    for r in src["lineages"]:
        l=r["lineage"]
        with archive(r["base"],a.archives) as z: b=audit_base(z,l)
        with archive(r["gpl"],a.archives) as z: g=audit_gpl(z,l)
        reports[str(l)]=dict(base=b,gpl=g)
    def sum_field(kind,key):
        return sum((r["base"]["bc"] if kind=="bc" else r["gpl"]["all"])[key] for r in reports.values())
    totals={k:{f:sum_field(k,f) for f in ("samples","low_speed_samples","post_wait_samples","post_wait_nonpositive_base",
                 "post_wait_positive_target","post_wait_nonpositive_to_positive_target")} for k in ("bc","gpl")}
    totals["gpl"]["post_wait_nonpositive_low_safety_severity"]=sum_field("gpl","post_wait_nonpositive_low_safety_severity")
    totals["gpl"]["intersection_stress_post_wait_nonpositive_base"]=sum(r["gpl"]["by_stage"]["intersection_stress"]["post_wait_nonpositive_base"] for r in reports.values())
    totals["curve"]=dict(samples=sum(r["base"]["curve"]["samples"] for r in reports.values()),intersection_samples=0)
    result=dict(schema="r1_progress_training_support_audit_v1",status="complete_read_only",source=src,
                thresholds=dict(speed_mps_lt=.5,remaining_route_fraction_gt=.05,preceding_consecutive_slow_samples=10,
                                dt_s=.1,bc_source_step_origin=1,gpl_source_step_origin=0,positive_target_ge=.2,base_nonpositive_le=0.,low_safety_severity_le=.1),
                totals=totals,lineages=reports,
                claim_boundary="Training-state/label coverage only, correlated transitions; three lineages reuse scenario IDs. PPO raw states not audited. SafetySupervisor severity is not intersection right of way.",
                new_rollouts=0,new_training=False,new_teacher_queries=0,development_labels_used=False,
                validation_accessed=False,release_accessed=False,final_accessed=False,promoted=False)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"totals":totals,"lineage_counts":{l:{"bc":r["base"]["bc"],
               "gpl":{k:v for k,v in r["gpl"]["all"].items() if not k.endswith("_ids")}} for l,r in reports.items()},
               "final_accessed":False},indent=2))


if __name__=="__main__": main()
