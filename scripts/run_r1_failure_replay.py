"""Paired, read-only R1 failure attribution replay on already-consumed development seeds.

Arms: raw PPO base; base + frozen curve adapter; full frozen R1 (base + curve + GPL).
No fitting, training, runtime RouteAssist/SafetySupervisor, or holdout access.
"""
from __future__ import annotations
import argparse, hashlib, json, math, statistics, subprocess, sys, time, os
from dataclasses import replace
from pathlib import Path
from collections import defaultdict

ARMS=("base_only","base_curve","r1_full")
LINEAGES=(101,202,303)
SCALE_SEEDS={
 "ramp_merge_stress":[57050,57051,57052],
 "bottleneck_stress":[57053,57054,57055],
 "intersection_stress":[57056,57057,57058],
 "dense_progress_stress":[57059,57060,57061],
}
SOTA_FOCUS_SEEDS={"bottleneck_stress":[64019],"intersection_stress":[64021]}
FINAL_RESERVED=range(65000,65600)

def require(ok,msg):
    if not ok: raise ValueError(msg)
def read(path): return json.loads(Path(path).read_text(encoding="utf-8"))
def write(path,obj):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_suffix(p.suffix+".tmp")
    tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    tmp.replace(p)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()
def sha_text(value): return hashlib.sha256(value.encode("utf-8")).hexdigest()
def finite(v): return type(v) in (int,float) and math.isfinite(v)

def registered_seed_manifest():
    return {"scale_dev":{k:list(v) for k,v in SCALE_SEEDS.items()},
            "sota_dev":{k:list(v) for k,v in SOTA_FOCUS_SEEDS.items()}}

def outcome(row):
    if row["success"]: return "success"
    if row["collision"] and row["out_of_road"]: return "collision_and_offroad"
    if row["collision"]: return "collision"
    if row["out_of_road"]: return "offroad"
    if row["truncated"]: return "timeout"
    return "noncatastrophic_failure"

def trace_summary(failure):
    trace=failure.get("trace",[])
    require(bool(trace),"empty failure trace")
    ts=[r.get("time") for r in trace]
    require(all(finite(t) for t in ts) and all(a<b for a,b in zip(ts,ts[1:])),
            "invalid or nonmonotone trace time")
    def values(k): return [r[k] for r in trace if finite(r.get(k))]
    def mean(k):
        v=values(k);return statistics.fmean(v) if v else None
    last=trace[-1]
    base=values("learned_adapter_base_longitudinal")
    applied=values("learned_adapter_applied_longitudinal")
    long_delta=[a-b for a,b in zip(applied,base)]
    return {
      "tail_samples":len(trace),"tail_start_s":ts[0],"tail_end_s":ts[-1],
      "navigation_commands":sorted({r.get("navigation_command") for r in trace if r.get("navigation_command")}),
      "lane_offset_min":min(values("lane_offset")) if values("lane_offset") else None,
      "lane_offset_max":max(values("lane_offset")) if values("lane_offset") else None,
      "speed_min":min(values("speed")) if values("speed") else None,
      "speed_max":max(values("speed")) if values("speed") else None,
      "mean_signed_lateral_raw_correction":mean("learned_adapter_raw_correction"),
      "mean_lateral_blend":mean("learned_adapter_blend"),
      "last_base_steering":last.get("learned_adapter_base_steering"),
      "last_applied_steering":last.get("learned_adapter_applied_steering"),
      "last_signed_lateral_correction":last.get("learned_adapter_raw_correction"),
      "mean_longitudinal_gate":mean("learned_adapter_gate_probability"),
      "mean_abs_longitudinal_correction":mean("learned_adapter_longitudinal_correction"),
      "mean_signed_longitudinal_applied_minus_base":statistics.fmean(long_delta) if long_delta else None,
      "last_lane_offset":last.get("lane_offset"),"last_speed":last.get("speed"),
      "last_out_of_road":last.get("out_of_road"),"last_collision":last.get("collision")
    }

def make_specs():
    import _bootstrap
    from src.evaluation.interaction_suite import interaction_stress_suite
    scale=interaction_stress_suite("r1_rebuild_dev",3)
    require({s.name:list(s.seeds) for s in scale}==SCALE_SEEDS,"scale seed manifest drift")
    sota=interaction_stress_suite("sota_dev",3,seed_offset=15)
    by={s.name:s for s in sota}
    require(list(by["bottleneck_stress"].seeds)==[64018,64019,64020]
            and list(by["intersection_stress"].seeds)==[64021,64022,64023],
            "SOTA development seed manifest drift")
    focus=(replace(by["bottleneck_stress"],seeds=(64019,)),
           replace(by["intersection_stress"],seeds=(64021,)))
    return [("scale_dev",s) for s in scale]+[("sota_dev",s) for s in focus]

def run(lineage,arm,models,output):
    require(lineage in LINEAGES and arm in ARMS,"invalid lineage/arm")
    import _bootstrap
    from run_r1_curriculum_comparison import PAIRS
    from run_r1_frozen_validation import FROZEN
    from src.utils.logger import sha256
    from evaluate_learned_route_suite import _stage_request,_stage_committed,_terminate
    models=Path(models).resolve()
    base=models/"base.pt";curve=models/"curve.pt";long=models/"longitudinal.pt"
    require((sha256(base),sha256(curve))==PAIRS[lineage] and sha256(long)==FROZEN[lineage],
            "SOTA archive does not contain the exact frozen R1 lineage")
    root=Path(output).resolve()
    require(not root.exists() or not any(root.iterdir()),"choose empty replay output")
    root.mkdir(parents=True,exist_ok=True)
    result=dict(schema="r1_failure_attribution_replay_v1",status="running",
        lineage=lineage,arm=arm,model_hashes={"base":sha(base),"curve":sha(curve),"longitudinal":sha(long)},
        seed_manifest=registered_seed_manifest(),training_performed=False,
        validation_accessed=False,release_accessed=False,final_accessed=False,
        runtime_assists=False,stages=[],episodes=[],failure_windows=[])
    write(root/"result.json",result)
    try:
        specs=make_specs()
        for cohort,spec in specs:
            out=root/cohort/spec.name
            out.mkdir(parents=True,exist_ok=False)
            steering=curve if arm=="base_curve" else None
            lateral=curve if arm=="r1_full" else None
            longitudinal=long if arm=="r1_full" else None
            request=_stage_request(str(base),spec,False,1.8,.68,False,
                steering_adapter=str(steering) if steering else None,
                lateral_adapter=str(lateral) if lateral else None,
                longitudinal_adapter=str(longitudinal) if longitudinal else None)
            write(out/"stage_request.json",request)
            command=[sys.executable,str(Path(__file__).resolve().parents[1]/"scripts/evaluate_learned_route_suite.py"),
                "--model",str(base),"--output",str(out),"--worker-spec-json",json.dumps(spec.to_dict()),
                "--ttc-threshold","1.8","--risk-threshold","0.68"]
            if steering: command += ["--steering-adapter",str(steering)]
            if lateral: command += ["--lateral-adapter",str(lateral),"--longitudinal-adapter",str(longitudinal)]
            start=time.monotonic()
            with (out/"worker.log").open("w",encoding="utf-8") as log:
                proc=subprocess.Popen(command,cwd=Path(__file__).resolve().parents[1],stdout=log,
                    stderr=subprocess.STDOUT,start_new_session=True,
                    env={**os.environ,"OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
                try:
                    while proc.poll() is None and time.monotonic()-start<360:
                        if _stage_committed(out,request): break
                        time.sleep(.2)
                finally:
                    if proc.poll() is None: _terminate(proc,grace=.5)
            require(_stage_committed(out,request),f"incomplete replay stage {cohort}/{spec.name}")
            ev=read(out/"evaluation.json");done=read(out/"evaluation.complete.json")
            cfg=ev["env_config"]
            require(ev["backend"]=="metadrive" and ev["observation"]=="state"
                and ev["seeds"]==list(spec.seeds) and done["status"]=="complete"
                and done["episodes"]==len(spec.seeds) and done["world_steps"]==ev["world_steps"]
                and cfg["state_schema_version"]==4 and cfg["neighbors"]==6
                and cfg["metadrive_map"]==spec.metadrive_map
                and cfg["metadrive_traffic_density"]==spec.traffic_density
                and cfg["target_speed"]==spec.target_speed and cfg["max_steps"]==spec.max_steps
                and cfg["safety_supervisor"] is False and cfg["route_assist"] is False
                and cfg["dataset"] is None,"replay did not use raw registered MetaDrive")
            episodes=ev["episodes"]
            require(len(episodes)==len(spec.seeds) and {e["seed"] for e in episodes}==set(spec.seeds),
                    "replay episode roster mismatch")
            traces=read(out/"failure_traces.json")
            fail_keys={(e["seed"],e["agent"]) for e in episodes if not e["success"]}
            trace_keys={(f["seed"],f["agent"]) for f in traces}
            require(len(trace_keys)==len(traces) and trace_keys==fail_keys,"failure trace roster mismatch")
            for row in episodes:
                result["episodes"].append(dict(**row,lineage=lineage,arm=arm,cohort=cohort,
                    suite_stage=spec.name,outcome=outcome(row)))
            for f in traces:
                row=next(e for e in episodes if e["seed"]==f["seed"] and e["agent"]==f["agent"])
                result["failure_windows"].append(dict(lineage=lineage,arm=arm,cohort=cohort,
                    suite_stage=spec.name,seed=f["seed"],outcome=outcome(row),trace=trace_summary(f)))
            result["stages"].append(dict(cohort=cohort,stage=spec.name,seeds=list(spec.seeds),
                world_steps=ev["world_steps"],elapsed_seconds=ev["elapsed_seconds"],
                evaluation_sha256=sha(out/"evaluation.json"),
                failure_trace_sha256=sha(out/"failure_traces.json"),
                completion_sha256=sha(out/"evaluation.complete.json")))
            write(root/"result.json",result)
        require(len(result["episodes"])==14,"expected 12 scale-dev + 2 SOTA-focus episodes")
        result["status"]="development_replay_complete"
        write(root/"result.json",result)
        print(json.dumps({"lineage":lineage,"arm":arm,"episodes":len(result["episodes"]),
            "success":sum(e["success"] for e in result["episodes"]),
            "failures":len(result["failure_windows"]),"final_accessed":False},indent=2))
    except Exception as exc:
        result.update(status="blocked_or_failed",error=str(exc));write(root/"result.json",result);raise

def metrics(rows):
    n=len(rows)
    return {"episodes":n,"success":sum(x["success"] for x in rows),
      "collision":sum(x["collision"] for x in rows),"offroad":sum(x["out_of_road"] for x in rows),
      "timeout":sum(x["truncated"] for x in rows),"success_rate":sum(x["success"] for x in rows)/n,
      "mean_route_completion":statistics.fmean(x["route_completion"] for x in rows),
      "mean_speed_mps":statistics.fmean(x["avg_speed_mps"] for x in rows),
      "mean_lane_abs_error_m":statistics.fmean(x["lane_abs_error_m"] for x in rows),
      "mean_stall_fraction":statistics.fmean(x["stall_time_fraction"] for x in rows),
      "mean_jerk_rms_mps3":statistics.fmean(x["jerk_rms_mps3"] for x in rows)}

def transition(a,b):
    return {"failure_to_success":sum(not x["success"] and y["success"] for x,y in zip(a,b)),
            "success_to_failure":sum(x["success"] and not y["success"] for x,y in zip(a,b)),
            "same_outcome":sum(outcome(x)==outcome(y) for x,y in zip(a,b))}

def summarize(paths,recurrence_path,output):
    rows=[read(p) for p in paths]
    require(len(rows)==9 and {(r["lineage"],r["arm"]) for r in rows}==
      {(s,a) for s in LINEAGES for a in ARMS},"all 9 lineage/arm replay results required")
    all_ep={};all_fail=[]
    for r in rows:
        require(r["status"]=="development_replay_complete" and r["training_performed"] is False
            and r["validation_accessed"] is False and r["release_accessed"] is False
            and r["final_accessed"] is False and r["runtime_assists"] is False
            and len(r["episodes"])==14,"incomplete or contaminated replay")
        keys={(e["cohort"],e["suite_stage"],e["seed"]) for e in r["episodes"]}
        expected={(c,s,seed) for c,specs in registered_seed_manifest().items()
                  for s,seeds in specs.items() for seed in seeds}
        require(keys==expected and len(keys)==14,"wrong replay seed set")
        for e in r["episodes"]:
            key=(r["lineage"],r["arm"],e["cohort"],e["suite_stage"],e["seed"])
            require(key not in all_ep,"duplicate paired episode")
            all_ep[key]=dict(e,arm=r["arm"])
        all_fail.extend(r["failure_windows"])
    recurrence=read(recurrence_path)
    require(recurrence["schema"]=="r1_scale_failure_recurrence_v1"
        and recurrence["final_accessed"] is False and recurrence["training_performed"] is False,
        "invalid recurrence input")
    aggregate={}
    for arm in ARMS:
        aggregate[arm]={}
        for cohort,stages in registered_seed_manifest().items():
            aggregate[arm][cohort]={}
            for stage in stages:
                eps=[e for (lin,a,c,s,seed),e in all_ep.items() if a==arm and c==cohort and s==stage]
                aggregate[arm][cohort][stage]=metrics(eps)
            eps=[e for (lin,a,c,s,seed),e in all_ep.items() if a==arm and c==cohort]
            aggregate[arm][cohort]["_total"]=metrics(eps)
    paired={}
    for left,right,name in (("base_only","base_curve","base_to_curve"),
                            ("base_curve","r1_full","curve_to_full_r1")):
        per={}
        for cohort,stages in registered_seed_manifest().items():
            for stage,seeds in stages.items():
                a=[];b=[]
                for lin in LINEAGES:
                    for seed in seeds:
                        a.append(all_ep[(lin,left,cohort,stage,seed)])
                        b.append(all_ep[(lin,right,cohort,stage,seed)])
                per[f"{cohort}/{stage}"]=transition(a,b)
        paired[name]=per
    focus={}
    focus_keys=[("scale_dev","intersection_stress",57057),("scale_dev","intersection_stress",57058),
                ("sota_dev","intersection_stress",64021),("scale_dev","bottleneck_stress",57055),
                ("sota_dev","bottleneck_stress",64019),("scale_dev","ramp_merge_stress",57052)]
    for cohort,stage,seed in focus_keys:
        focus[f"{cohort}/{stage}/{seed}"]={}
        for lin in LINEAGES:
            focus[f"{cohort}/{stage}/{seed}"][str(lin)]={}
            for arm in ARMS:
                e=all_ep[(lin,arm,cohort,stage,seed)]
                focus[f"{cohort}/{stage}/{seed}"][str(lin)][arm]={
                    "outcome":e["outcome"],"success":e["success"],"collision":e["collision"],
                    "out_of_road":e["out_of_road"],"truncated":e["truncated"],
                    "route_completion":e["route_completion"],"avg_speed_mps":e["avg_speed_mps"]}
    repeated=defaultdict(list)
    for (lin,arm,cohort,stage,seed),e in all_ep.items():
        if not e["success"]: repeated[(e["arm"],cohort,stage,seed)].append(lin)
    repeated=[dict(arm=k[0],cohort=k[1],stage=k[2],seed=k[3],failed_lineages=v)
              for k,v in repeated.items() if len(v)>=2]
    result={"schema":"r1_failure_attribution_replay_summary_v1","source_r1_frozen_run":46147803653,"source_sota_failure_cohort_run":46155325256,
      "recurrence_audit_run":46246188786,"lineages":list(LINEAGES),"arms":list(ARMS),
      "episodes_per_lineage_arm":14,"episodes_per_arm":42,"total_episodes":126,"aggregate":aggregate,"paired_transitions":paired,
      "focus_cases":focus,"cross_lineage_repeated_failures":repeated,
      "failure_windows":all_fail,"recurrence_reference":recurrence,
      "final_accessed":False,"validation_accessed":False,"training_performed":False,
      "claim_boundary":"Matched development-only diagnostic ablation, not a final performance claim. Differences localize where failures appear but do not alone establish causal mechanism or justify model promotion.",
      "interpretation_rule":{
        "base_only_fails":"base policy is already insufficient on that scenario",
        "base_only_succeeds_base_curve_fails":"curve adapter is implicated",
        "base_curve_succeeds_full_r1_fails":"GPL longitudinal adapter is implicated",
        "mixed_patterns":"inspect paired traces and state divergence; do not assign a single cause"}
    }
    write(output,result)
    print(json.dumps({"aggregate":aggregate,"paired_transitions":paired,
        "focus_cases":focus,"repeated_failures":repeated,"final_accessed":False},indent=2))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lineage",type=int);p.add_argument("--arm",choices=ARMS)
    p.add_argument("--models",type=Path);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--summarize",nargs="*",type=Path);p.add_argument("--recurrence",type=Path)
    a=p.parse_args()
    if a.summarize is not None:
        require(a.recurrence is not None,"--recurrence is required for summary")
        summarize(a.summarize,a.recurrence,a.output)
    else:
        require(a.lineage is not None and a.arm is not None and a.models is not None,
                "--lineage, --arm and --models are required for replay")
        run(a.lineage,a.arm,a.models,a.output)
if __name__=="__main__": main()
