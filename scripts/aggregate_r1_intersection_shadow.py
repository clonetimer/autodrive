"""Verify and summarize intersection shadow receipts; no simulator or model loading."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from r1_intersection_shadow_analysis import STAGES,LINEAGES,compare_original,summarize,require


def read(p): return json.loads(Path(p).read_text(encoding="utf-8"))
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    results=[];steps=0;locks=set()
    for lineage in LINEAGES:
        folder=a.input/f"r1-intersection-shadow-{lineage}"
        marker_path=folder/"outputs/shadow/lineage.json"
        marker=read(marker_path)
        require(marker["lineage"]==lineage and marker["final_accessed"] is False
                and marker["teacher_shadow_only"] is True,"wrong lineage receipt")
        require([s["stage"] for s in marker["stages"]]==list(STAGES),"stage roster mismatch")
        locks.add(sha(folder/"reports/runtime/pip-freeze.txt"))
        for r in marker["stages"]:
            name=r["stage"];stage=marker_path.parent/name
            raw=read(stage/"stage.json")
            require(sha(stage/"stage.json")==r["stage_sha256"] and raw["lineage"]==lineage
                    and raw["stage"]==name and raw["teacher_shadow_only"] is True
                    and raw["teacher_actions_executed"]==0 and raw["runtime_assists"] is False
                    and all(raw[k] is False for k in ("training_performed","final_accessed","validation_accessed","release_accessed")),
                    "stage provenance mismatch")
            require([e["episode"]["seed"] for e in raw["results"]]==list(STAGES[name][1]),"episode roster mismatch")
            require(raw["world_steps"]==r["world_steps"]==sum(e["episode"]["steps"] for e in raw["results"]),
                    "world steps mismatch")
            for row in raw["results"]:
                trace=stage/row["trace"]
                require(sha(trace)==row["trace_sha256"],"full trace SHA-256 mismatch")
                frames=read(trace)["frames"]
                stat=summarize(row["episode"],frames)
                require(stat==row["teacher_disagreement"],"diagnostic summary does not match raw trace")
                results.append({"lineage":lineage,"stage":name,**row})
            steps+=r["world_steps"]
    require(len(results)==18 and len(locks)==1,"missing diagnostics or runtime lock drift")
    mismatch=[(r["lineage"],r["episode"]["seed"]) for r in results if not r["replay_equivalence"]["match"]]
    low_coverage=[(r["lineage"],r["episode"]["seed"]) for r in results if r["teacher_disagreement"]["idm_coverage"]<.95]
    out={"schema":"r1_intersection_shadow_aggregate_v1",
         "status":"diagnostic_evidence_accepted" if not mismatch and not low_coverage else "diagnostic_evidence_blocked",
         "source_eval_run":46259834794,"unique_scenarios":6,"rollouts":18,"world_steps":steps,
         "idm_queries":sum(r["teacher_disagreement"]["idm_queries"] for r in results),
         "route_teacher_queries":sum(r["teacher_disagreement"]["route_teacher_queries"] for r in results),
         "teacher_actions_executed":0,"replay_mismatches":mismatch,"low_teacher_coverage":low_coverage,
         "results":results,"training_performed":False,"final_accessed":False,
         "claim_boundary":"Teacher actions are counterfactual suggestions at the observed state, not right-of-way clearance or proof of a successful intervention. Low risk is a road-tangent diagnostic. No model promotion."}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(out,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    print(json.dumps({**{k:v for k,v in out.items() if k!="results"},
                      "episodes":[{"lineage":r["lineage"],"stage":r["stage"],
                                   "seed":r["episode"]["seed"],"success":r["episode"]["success"],
                                   "offroad":r["episode"]["out_of_road"],"timeout":r["episode"]["truncated"],
                                   "completion":r["episode"]["route_completion"],
                                   "match":r["replay_equivalence"]["match"],
                                   "disagreement":r["teacher_disagreement"]} for r in results]},indent=2))
    require(not mismatch and not low_coverage,"diagnostic attribution blocked; preserve all evidence")


if __name__=="__main__":
    main()
