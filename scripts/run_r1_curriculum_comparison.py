"""R1-03 development comparison on all three audited rebuilt lineages."""
from __future__ import annotations
import argparse
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from r1_authority_audit import sha
import run_r1_curriculum as curriculum
from summarize_r1_rebuild import audit_run, read_suite, score, STAGES, OFFSETS, check
from run_r1_rebuild import read, write

ROOT=Path(__file__).resolve().parents[1]
# Pinned to audited, independently trained artifacts in run 46129461060.
PAIRS={
    101:("850444afba94419a6554ec0a211318f36672f88cc5be5b523c0df8a27666128d",
         "d181eda144b0c0831b6887a5ff2f42f09b0e10bb99acc12805a99282c09b8bf0"),
    202:("300ece1c618faf4807314969454fc729dacd2c30e150e2a4055a74a9542ef6df",
         "6d778c6414efae34fe6442a2bd351a24f7ee4e33721e0e9f994c1058741d7e2f"),
    303:("85ea04e7d59678deec597eb7221f53063953d2acb5441b6b19971f57c1081204",
         "e026475886450b3a409646873907c6b9beff9017e50ee44e027711000baa8c35"),
}

# Instrumented baseline rebuild from run 46238700012. Keep PAIRS above
# unchanged because the historical 60-episode scale controls are pinned to it.
REBUILT_PAIRS={
    101:("3cf2a004eb8295e63bb70e456d3449df604ac165624b42e1955889a72226dc2a",
         "a8d6f7b0d116aeeb3442de44fd061b92b88aa45efcaa50c78b4db109cc70ef21"),
    202:("de6d35c8cbb4384dd53eb211fa24b6ebefb686c71aac1f4492fdfe15e6caf3b1",
         "54c0e9db359eb06c64dfcd6ff8ca7cc384af4ae858ef40a2cdb568c6295d3635"),
    303:("60e5eb07ac72b40cbc7b968b7d31d73a1079fd10cc54c9e147677c915f9bf9d9",
         "d09d6ce860089e761481b0894b98473525e63f8da44e3e01d794b9ebefd23732"),
}


def approved_rebuilt_pair(seed, base_sha, lateral_sha):
    return (base_sha, lateral_sha) in {
        PAIRS.get(seed), REBUILT_PAIRS.get(seed)
    }
MODES=("standard","mixed","adaptive")
BUDGET=60
INIT={101:16400,202:17400,303:18400}


def verify_pair(baseline, base, lateral):
    audited=audit_run(baseline)
    seed=audited["seed"]
    check(audited["mode"]=="research" and seed in PAIRS,"research lineage required")
    check(approved_rebuilt_pair(seed, audited["hashes"]["base"], audited["hashes"]["lateral"]),
          "not an approved rebuilt pair")
    check((sha(base),sha(lateral))==PAIRS[seed],"model path hash mismatch")
    return audited


def rebuilt_preflight(baseline,base,lateral):
    audited=verify_pair(baseline,base,lateral)
    try:
        version=importlib.metadata.version("metadrive-simulator")
    except importlib.metadata.PackageNotFoundError:
        version=None
    return {"status":"prerequisites_present_smoke_required" if version=="0.4.3" else "blocked",
            "lineage":audited["seed"],"mode":"rebuilt_development","hashes":audited["hashes"],
            "metadrive_version":version,"real_simulator_steps":0}


def training_diagnostics(root,result):
    import numpy as np
    output=[]
    seen=set()
    for rd in result["rounds"]:
        for record in rd["collection"]:
            spec=record["spec"]
            key=tuple(spec["seeds"])
            # Find the original worker by its recorded SHA, not a filename guess.
            directory=root/f'iteration_{rd["iteration"]}'
            matches=[p for p in directory.glob("*.npz") if sha(p)==record["data_sha256"]]
            check(len(matches)==1,"missing/ambiguous training transitions")
            with np.load(matches[0],allow_pickle=False) as data:
                s=data["state"]; seed=data["seed"]
                check(set(seed.tolist())==set(key) and not seen.intersection(key),"training seed reuse/mismatch")
                seen.update(key)
                visible=(s[:,20:].reshape(len(s),-1,7)[:,:,6]>.5).any(axis=1)
                base=data["lateral_action"][:,1]
                requested=data["teacher_longitudinal"]-base
                effective=data["learner_action"][:,1]-base
                check(np.isfinite(requested).all() and np.isfinite(effective).all(),"nonfinite actions")
                # Descriptive teacher disagreement, not physical collision causality.
                need=np.abs(requested)>1e-6
                brake=requested < -1e-6
                output.append({"iteration":rd["iteration"],"profile":spec["name"],
                    "samples":len(s),"no_neighbor_samples":int((~visible).sum()),
                    "no_neighbor_teacher_correction":int((~visible & need).sum()),
                    "no_neighbor_teacher_brake":int((~visible & brake).sum()),
                    "under_braking_steps":int((brake & (effective>requested+1e-6)).sum()),
                    "hard_gate_mse_floor":float(np.square(requested[~visible]).sum()/len(s))})
    check(len(seen)==BUDGET,"training episode count mismatch")
    return output


def read_candidate(root,suite,hashes,long_hash):
    directory=root/suite
    r=read(directory/"suite_report.json")
    spec_by_stage={s["name"]:s for s in r["suite"]}
    check(len(r["suite"])==len(STAGES[suite]) and set(spec_by_stage)==set(STAGES[suite]),"unexpected stage set")
    expected=set()
    for j,name in enumerate(STAGES[suite]):
        spec=spec_by_stage[name]
        seeds=list(range(OFFSETS[suite]+3*j,OFFSETS[suite]+3*(j+1)))
        check(spec["seeds"]==seeds,"incorrect development seeds")
        expected.update((name,s) for s in seeds)
        request=read(directory/name/"stage_request.json")
        check(request["spec"]==spec and request["model_sha256"]==hashes["base"]
              and request["lateral_adapter_sha256"]==hashes["lateral"]
              and request["longitudinal_adapter_sha256"]==long_hash
              and request["steering_adapter_sha256"] is None
              and request["route_assist"] is False and request["supervised"] is False,"raw evaluation identity mismatch")
        complete=read(directory/name/"evaluation.complete.json")
        check(complete.get("status")=="complete" and complete.get("episodes")==3,"incomplete stage")
    rows={(e["suite_stage"],e["seed"]):e for e in r["episodes"]}
    check(len(r["episodes"])==len(expected) and set(rows)==expected,"missing/repeated candidate episode")
    metrics=score(list(rows.values()))
    for metric,key in (("success_rate","success"),("collision_rate","collision"),("out_of_road_rate","offroad")):
        check(abs(r["metrics"][metric]-metrics[key]/metrics["episodes"])<1e-8,"episode/metric mismatch")
    return rows,metrics


def run(baseline,root,seed,mode):
    baseline=Path(baseline).resolve()
    root=Path(root).resolve()
    check(mode in MODES and seed in PAIRS,"unknown experiment")
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("choose an empty experiment directory")
    root.mkdir(parents=True,exist_ok=True)
    base=baseline/"capability/model.pt"; lat=baseline/"curve/curve_route_adapter.pt"
    audited=verify_pair(baseline,base,lat)
    check(audited["seed"]==seed,"wrong lineage")
    report={"status":"running","schema":"r1_curriculum_rebuilt_v1","lineage":seed,
            "mode":mode,"budget":BUDGET,"initialization_seed":INIT[seed],
            "hashes":audited["hashes"],"validation_accessed":False,"release_accessed":False}
    write(root/"comparison.json",report)
    try:
        train=root/"train"
        args=SimpleNamespace(base_model=str(base),lateral_adapter=str(lat),rebuilt_baseline=str(baseline),
                            mode=mode,budget=BUDGET,training_seed=INIT[seed],output=str(train))
        result=curriculum.execute(args,curriculum.make_plan(args))
        check(result["collected_episodes"]==BUDGET,"episode budget mismatch")
        adapter=train/"iteration_2/adapter.pt"
        artifact=result["final_artifact"]
        check(artifact["sha256"]==sha(adapter) and artifact["base_model_sha256"]==sha(base)
              and artifact["lateral_adapter_sha256"]==sha(lat),"trained adapter identity mismatch")
        report["longitudinal_sha256"]=sha(adapter)
        report["training_transitions"]=result["rounds"][-1]["cumulative_transitions"]
        report["allocations"]=[r["allocation"] for r in result["rounds"]]
        report["training_diagnostics"]=training_diagnostics(train,result)
        report["suites"]={}
        write(root/"comparison.json",report)
        for suite in STAGES:
            command=[sys.executable,str(ROOT/"scripts/evaluate_learned_route_suite.py"),
                     "--model",str(base),"--lateral-adapter",str(lat),"--longitudinal-adapter",str(adapter),
                     "--split","r1_rebuild_dev","--suite",suite,"--seeds-per-stage","3",
                     "--stage-timeout","240","--output",str(root/suite)]
            with (root/f"{suite}.log").open("w",encoding="utf-8") as log:
                subprocess.run(command,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=1800)
            baseline_rows,bm=read_suite(baseline,"raw_curve",suite,3,audited["hashes"])
            candidate,cm=read_candidate(root,suite,audited["hashes"],sha(adapter))
            check(set(candidate)==set(baseline_rows),"unpaired evaluation")
            report["suites"][suite]={"baseline":bm,"candidate":cm,
                "failure_to_success":sum(not baseline_rows[k]["success"] and candidate[k]["success"] for k in candidate),
                "success_to_failure":sum(baseline_rows[k]["success"] and not candidate[k]["success"] for k in candidate)}
            write(root/"comparison.json",report)
        report["status"]="development_evaluated_not_promoted"
        write(root/"comparison.json",report)
        print(json.dumps({k:v for k,v in report.items() if k not in ("training_diagnostics","allocations")},indent=2))
    except Exception as exc:
        report.update(status="blocked_or_failed",error=str(exc))
        write(root/"comparison.json",report)
        raise


def summarize(paths):
    rows=[read(p) for p in paths]
    expected={(s,m) for s in PAIRS for m in MODES}
    check(len(rows)==len(expected) and {(r["lineage"],r["mode"]) for r in rows}==expected,
          "all nine matched arms required")
    for r in rows:
        check(r["status"]=="development_evaluated_not_promoted" and r["budget"]==BUDGET
              and r["validation_accessed"] is False and r["release_accessed"] is False,
              "incomplete or contaminated arm")
        check((r["hashes"]["base"],r["hashes"]["lateral"])==PAIRS[r["lineage"]],"wrong baseline")
    # No best-seed selection. Repeated scene IDs across source lineages.
    summary={}
    for mode in MODES:
        subset=[r for r in rows if r["mode"]==mode]
        summary[mode]={}
        for suite in STAGES:
            values=[r["suites"][suite] for r in subset]
            summary[mode][suite]={group:{k:sum(v[group][k] for v in values)
                for k in ("episodes","success","collision","offroad","catastrophic","world_steps")}
                for group in ("baseline","candidate")}
    return {"status":"development_comparison_complete","arms":rows,"aggregate":summary,
            "holdout_accessed":False,"claim_boundary":"development only; 27 unique evaluation scenario IDs shared across source lineages"}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline");p.add_argument("--output",required=True)
    p.add_argument("--seed",type=int,choices=PAIRS);p.add_argument("--mode",choices=MODES)
    p.add_argument("--summarize",nargs="+")
    a=p.parse_args()
    if a.summarize:
        result=summarize(a.summarize)
        write(a.output,result)
        print(json.dumps(result["aggregate"],indent=2))
    else:
        run(a.baseline,a.output,a.seed,a.mode)


if __name__=="__main__":
    main()
