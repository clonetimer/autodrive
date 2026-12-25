"""Audit repeated R1 failure patterns across the archived mixed-60/mixed-300 cohorts.

Read-only: no simulator, training, model fitting, or validation/release access.
"""
from __future__ import annotations
import argparse, hashlib, json, math, statistics
from collections import Counter, defaultdict
from pathlib import Path

BASE_LATERAL = {
  101: ("850444afba94419a6554ec0a211318f36672f88cc5be5b523c0df8a27666128d",
        "d181eda144b0c0831b6887a5ff2f42f09b0e10bb99acc12805a99282c09b8bf0"),
  202: ("300ece1c618faf4807314969454fc729dacd2c30e150e2a4055a74a9542ef6df",
        "6d778c6414efae34fe6442a2bd351a24f7ee4e33721e0e9f994c1058741d7e2f"),
  303: ("85ea04e7d59678deec597eb7221f53063953d2acb5441b6b19971f57c1081204",
        "e026475886450b3a409646873907c6b9beff9017e50ee44e027711000baa8c35"),
}
FROZEN_300 = {
  101: "4b1db33b831b4840c9f5ce7e63adc1915da08568b12698de67112aa8e7985422",
  202: "74ebb6157f89f4467745587429e3e4d75351b158108139677274df90accf1555",
  303: "58862f526b5bf94f034abbe50bc1a383704e30bc19a379ef495fdf43ee4f7c39",
}
ARCHIVES = {
  "mixed60": {
    101: (15258635173, "553ffa000f7c2010e547aeb4698e2f5946e24a17762c05607029e752fd946260"),
    202: (15257894136, "80f99be0909d70f77b236f2f3e58f04191058e3c1329206d2113f9e84e56e6bb"),
    303: (15258304099, "a2280b7d2f95b0d2d570fa0859ce72d9da5362a9b5839b80bc19a99038229532"),
  },
  "mixed300": {
    101: (15262998896, "4ed698ccd290fcf8b767a082ad317a5a767e01d28ac4786fbc417ad6b021894b"),
    202: (15263337178, "e396b262c8a61eca68f6b01540613dfe4f9f7fe609eb8a07284b82db12ce09b6"),
    303: (15264585236, "892f830aa9fd16a265104cc7c3e3a46b12a1e92e1fdb1ce4b215127b062b927b"),
  },
}
STAGES = {
 "capability": ("curve_tracking","ramp_merge","bottleneck_yield","intersection_yield","dense_progress"),
 "interaction": ("ramp_merge_stress","bottleneck_stress","intersection_stress","dense_progress_stress"),
}
OFFSETS = {"capability":57000,"interaction":57050}

def require(ok, message):
    if not ok: raise ValueError(message)
def read(path): return json.loads(Path(path).read_text(encoding="utf-8"))
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def finite(v): return type(v) in (int,float) and math.isfinite(v)

def outcome(row):
    if row["success"]: return "success"
    if row["collision"] and row["out_of_road"]: return "collision_and_offroad"
    if row["collision"]: return "collision"
    if row["out_of_road"]: return "offroad"
    if row["truncated"]: return "timeout"
    return "noncatastrophic_failure"

def trace_summary(failure):
    trace=failure.get("trace",[])
    require(bool(trace),"empty failure tail")
    times=[x.get("time") for x in trace]
    require(all(finite(x) for x in times) and all(a<b for a,b in zip(times,times[1:])),
            "invalid/nonmonotone trace times")
    def vals(key):
        return [x[key] for x in trace if finite(x.get(key))]
    def mean(key):
        x=vals(key); return statistics.fmean(x) if x else None
    last=trace[-1]
    base=vals("learned_adapter_base_longitudinal")
    applied=vals("learned_adapter_applied_longitudinal")
    delta=[a-b for a,b in zip(applied,base)]
    return {
      "tail_samples":len(trace),"tail_start_s":times[0],"tail_end_s":times[-1],
      "navigation_commands":sorted({x.get("navigation_command") for x in trace if x.get("navigation_command")}),
      "lane_offset_min":min(vals("lane_offset")) if vals("lane_offset") else None,
      "lane_offset_max":max(vals("lane_offset")) if vals("lane_offset") else None,
      "speed_min":min(vals("speed")) if vals("speed") else None,
      "speed_max":max(vals("speed")) if vals("speed") else None,
      "mean_signed_lateral_raw_correction":mean("learned_adapter_raw_correction"),
      "mean_lateral_blend":mean("learned_adapter_blend"),
      "last_base_steering":last.get("learned_adapter_base_steering"),
      "last_applied_steering":last.get("learned_adapter_applied_steering"),
      "last_signed_lateral_correction":last.get("learned_adapter_raw_correction"),
      "mean_longitudinal_gate":mean("learned_adapter_gate_probability"),
      "mean_abs_longitudinal_correction":mean("learned_adapter_longitudinal_correction"),
      "mean_signed_longitudinal_applied_minus_base":statistics.fmean(delta) if delta else None,
      "last_lane_offset":last.get("lane_offset"),"last_speed":last.get("speed"),
      "last_out_of_road":last.get("out_of_road"),"last_collision":last.get("collision"),
    }

def audit_arm(archive_root,lineage,budget):
    exp=Path(archive_root)/str(lineage)/"experiments"/("r1_compare" if budget==60 else "r1_scale")
    c=read(exp/"comparison.json")
    require(c["status"]=="development_evaluated_not_promoted" and c["lineage"]==lineage
            and c["mode"]=="mixed" and c["budget"]==budget
            and c["validation_accessed"] is False and c["release_accessed"] is False,
            "wrong or contaminated curriculum arm")
    base,lateral=BASE_LATERAL[lineage]
    require(c["hashes"]["base"]==base and c["hashes"]["lateral"]==lateral,
            "base/lateral checkpoint identity mismatch")
    long_hash=c["longitudinal_sha256"] if budget==60 else c["adapter_sha256"]
    require(isinstance(long_hash,str) and len(long_hash)==64,"missing longitudinal adapter hash")
    if budget==300:
        require(long_hash==FROZEN_300[lineage],"mixed300 is not the frozen R1 candidate")
    all_rows=[]; traces=[]
    for suite,stages in STAGES.items():
        root=exp/suite
        report=read(root/"suite_report.json")
        require([x["name"] for x in report["suite"]]==list(stages),"suite stage roster mismatch")
        rows={(x["suite_stage"],x["seed"]):x for x in report["episodes"]}
        expected_keys=set()
        for i,stage in enumerate(stages):
            seeds=list(range(OFFSETS[suite]+3*i,OFFSETS[suite]+3*i+3))
            spec=report["suite"][i]
            require(spec["seeds"]==seeds,"unexpected development seed roster")
            expected_keys.update((stage,s) for s in seeds)
            d=root/stage
            req=read(d/"stage_request.json")
            require(req["spec"]==spec and req["model_sha256"]==base
                    and req["lateral_adapter_sha256"]==lateral
                    and req["longitudinal_adapter_sha256"]==long_hash
                    and req["route_assist"] is False and req["supervised"] is False
                    and req["steering_adapter_sha256"] is None,
                    "stage request/checkpoint identity mismatch")
            ev=read(d/"evaluation.json");done=read(d/"evaluation.complete.json")
            cfg=ev["env_config"]
            require(ev["backend"]=="metadrive" and ev["observation"]=="state"
                    and ev["seeds"]==seeds and done["status"]=="complete"
                    and done["episodes"]==3 and done["world_steps"]==ev["world_steps"]
                    and cfg["state_schema_version"]==4 and cfg["neighbors"]==6
                    and cfg["metadrive_map"]==spec["metadrive_map"]
                    and cfg["metadrive_traffic_density"]==spec["traffic_density"]
                    and cfg["target_speed"]==spec["target_speed"] and cfg["max_steps"]==spec["max_steps"]
                    and cfg["safety_supervisor"] is False and cfg["route_assist"] is False
                    and cfg["dataset"] is None,"not a raw registered MetaDrive evaluation")
            stage_rows=ev["episodes"]
            require(len(stage_rows)==3 and {x["seed"] for x in stage_rows}==set(seeds)
                    and sum(x["steps"] for x in stage_rows)==ev["world_steps"],"episode roster/steps mismatch")
            failures=read(d/"failure_traces.json")
            fail_keys={(x["seed"],x["agent"]) for x in stage_rows if not x["success"]}
            trace_keys={(x["seed"],x["agent"]) for x in failures}
            require(len(trace_keys)==len(failures) and trace_keys==fail_keys,"failure-tail roster mismatch")
            for f in failures:
                require(f["backend"]=="metadrive","failure trace backend mismatch")
                traces.append(dict(lineage=lineage,budget=budget,suite=suite,stage=stage,seed=f["seed"],
                                   outcome=outcome(next(x for x in stage_rows if x["seed"]==f["seed"])),
                                   summary=trace_summary(f)))
            for row in stage_rows:
                key=(stage,row["seed"])
                require(key in rows and rows[key]["success"]==row["success"]
                        and rows[key]["collision"]==row["collision"]
                        and rows[key]["out_of_road"]==row["out_of_road"]
                        and rows[key]["truncated"]==row["truncated"],"suite/stage outcome mismatch")
                all_rows.append(dict(lineage=lineage,budget=budget,suite=suite,stage=stage,**row,
                                     outcome=outcome(row)))
        require(set(rows)==expected_keys and len(rows)==len(expected_keys),"missing/duplicate suite episode")
        for metric,key in (("success_rate","success"),("collision_rate","collision"),
                           ("out_of_road_rate","out_of_road"),("timeout_rate","truncated")):
            value=sum(bool(x[key]) for x in report["episodes"])/len(report["episodes"])
            require(abs(report["metrics"][metric]-value)<1e-8,"suite aggregate disagrees with episodes")
    require(len(all_rows)==27,"each lineage must contain 27 registered development episodes")
    return all_rows,traces

def summarize_rows(rows):
    n=len(rows)
    return {"episodes":n,"success":sum(x["success"] for x in rows),
            "collision":sum(x["collision"] for x in rows),
            "offroad":sum(x["out_of_road"] for x in rows),
            "timeout":sum(x["truncated"] for x in rows),
            "catastrophic":sum(x["collision"] or x["out_of_road"] for x in rows),
            "success_rate":sum(x["success"] for x in rows)/n}

def build(scale60,scale300):
    by_budget={60:{},300:{}}; traces=[]
    for budget,root in ((60,scale60),(300,scale300)):
        for lineage in (101,202,303):
            rows,tail=audit_arm(root,lineage,budget)
            by_budget[budget][lineage]={(x["suite"],x["stage"],x["seed"]):x for x in rows}
            traces.extend(tail)
    transitions=[];persistent=[];cross=defaultdict(list)
    for lineage in (101,202,303):
        old,new=by_budget[60][lineage],by_budget[300][lineage]
        require(set(old)==set(new),"60/300 episode keys are not paired")
        for key in sorted(old):
            a,b=old[key],new[key]
            if not a["success"] and not b["success"]:
                persistent.append(dict(lineage=lineage,suite=key[0],stage=key[1],seed=key[2],
                                       mixed60=outcome(a),mixed300=outcome(b)))
            if a["success"]!=b["success"] or outcome(a)!=outcome(b):
                transitions.append(dict(lineage=lineage,suite=key[0],stage=key[1],seed=key[2],
                                         mixed60=outcome(a),mixed300=outcome(b)))
            if not b["success"]:
                cross[(key[0],key[1],key[2])].append(dict(lineage=lineage,outcome=outcome(b)))
    stage_metrics={}
    for budget in (60,300):
        stage_metrics[str(budget)]={}
        for suite,stages in STAGES.items():
            stage_metrics[str(budget)][suite]={}
            for stage in stages:
                rows=[by_budget[budget][l][(suite,stage,s)] for l in (101,202,303)
                      for s in range(OFFSETS[suite]+3*stages.index(stage),
                                     OFFSETS[suite]+3*stages.index(stage)+3)]
                stage_metrics[str(budget)][suite][stage]=summarize_rows(rows)
    repeated=[dict(suite=k[0],stage=k[1],seed=k[2],failures=v)
              for k,v in cross.items() if len(v)>=2]
    focus=[x for x in traces if x["stage"]=="intersection_stress" and x["seed"] in (57057,57058)]
    return {
      "schema":"r1_scale_failure_recurrence_v1","source_run_60":46131274369,
      "source_run_300":46142768852,"lineages":[101,202,303],
      "unique_development_scenarios_per_lineage":27,"rollouts_per_budget":81,
      "stage_metrics":stage_metrics,"paired_60_to_300_transitions":transitions,
      "persistent_failures_same_lineage_and_seed":persistent,
      "same_stage_seed_failures_across_lineages_at_300":repeated,
      "failure_tail_summaries":traces,"intersection_focus":focus,
      "final_accessed":False,"validation_accessed":False,"training_performed":False,
      "claim_boundary":"Development-only recurrence evidence. Budgets 60 and 300 share base/lateral checkpoints but use different longitudinal adapters. Terminal tails do not establish causality; no model promotion."
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scale60",type=Path,required=True);p.add_argument("--scale300",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    result=build(a.scale60,a.scale300);a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({"stage_metrics":result["stage_metrics"],
      "paired_transitions":result["paired_60_to_300_transitions"],
      "persistent_failures":result["persistent_failures_same_lineage_and_seed"],
      "repeated_300_failures":result["same_stage_seed_failures_across_lineages_at_300"],
      "intersection_focus":result["intersection_focus"],"final_accessed":False},indent=2,allow_nan=False))
if __name__=="__main__": main()
