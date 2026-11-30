"""Audit the randomized live trials; fit fixed offline contrast only after support gate."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
from r1_live_recovery_contract import *
from aggregate_r1_gpl_v43_dev import FROZEN_ANCHORS

def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,x):p.write_text(json.dumps(x,indent=2,allow_nan=False)+"\n")

def main():
    p=argparse.ArgumentParser();p.add_argument("--input",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True);results={};locks=set();priors=set()
    for l in LINEAGES:
        root=a.input/f"r1-live-recovery-{l}";inp=root/"inputs/input_receipt.json";i=read(inp)
        prior=root/"prior/accepted.json";pr=read(prior);priors.add(sha(prior))
        lock=sha(root/"reports/runtime/pip-freeze.txt");locks.add(lock)
        require(lock==i["runtime_lock_sha256"] and i["new_training_profiles"]["intersection_stress_dense"]["seeds"]==list(SEEDS)
                and tuple(i["model_sha256"])==FROZEN_ANCHORS[l] and pr["support_all"] is False
                and pr["prior_labels_approved"] is False and pr["final_accessed"] is False,"input or prior receipt mismatch")
        folder=root/"outputs/live";c=read(folder/"collection.json");m=read(folder/"complete.json")
        require(m["status"]=="complete" and m["sha256"]==sha(folder/"collection.json")
                and c["schema"]=="r1_live_recovery_collection_v1" and c["lineage"]==l
                and c["source_audit_sha256"]==sha(prior) and c["input_receipt_sha256"]==sha(inp)
                and tuple(c["frozen_hashes"])==FROZEN_ANCHORS[l] and c["teacher_queries"]==0
                and all(c[k] is False for k in ("archived_prefix_executed","prior_labels_used","training_performed",
                    "development_states_used","validation_accessed","release_accessed","final_accessed")),"invalid collection")
        roster=[(seed,rep) for seed in SEEDS for rep in range(REPS)]
        require(len(c["episodes"])==len(roster) and {p.name for p in folder.glob("*.json.gz")}==
                {f"{s}-{r}.json.gz" for s,r in roster},"wrong trial roster")
        rows=[]
        for rec,(seed,rep) in zip(c["episodes"],roster):
            path=folder/f"{seed}-{rep}.json.gz"
            require(path.name==rec["filename"] and sha(path)==rec["sha256"],"trace hash mismatch")
            with gzip.open(path,"rt",encoding="utf-8") as stream:r=json.load(stream)
            require(r["schema"]=="r1_live_recovery_episode_v1" and (r["lineage"],r["seed"],r["rep"])==(l,seed,rep),"trace key mismatch")
            metrics=audit_episode(r["frames"],l,seed,rep)
            require(metrics==rec["metrics"],"outcome receipt mismatch")
            rows.append(metrics)
        gate=support(rows)
        model=None;check=None
        if gate["feasibility_gate"]:
            model,check=fit_contrast(rows)
            model.update({"lineage":l,"frozen_hashes":list(FROZEN_ANCHORS[l]),"prior_labels_used":False,
                          "candidate_rollouts_performed":False,"promoted":False})
            write(a.output/f"offline_contrast_{l}.json",model)
        results[str(l)]={"rows":rows,"support":gate,"offline_fit_performed":model is not None,
                         "offline_fit_sha256":sha(a.output/f"offline_contrast_{l}.json") if model else None,
                         "internal_logged_policy_check":check}
    require(len(locks)==len(priors)==1,"runtime/prior drift")
    rows=[r for v in results.values() for r in v["rows"]]
    require(len(rows)==84,"incomplete matrix")
    totals={"episodes":len(rows),"world_steps":sum(r["world_steps"] for r in rows),
            "triggered":sum(r["trigger"] is not None for r in rows),
            "complete_outcomes":sum(r["complete_outcome"] for r in rows),
            "positive_intervention_episodes":sum(r["positive_changed_steps"]>0 for r in rows),
            "actual_changed_steps":sum(r["changed_steps"] for r in rows)}
    by_arm={str(arm):{"assigned":sum(r["assigned_arm"]==arm for r in rows),
        "triggered":sum(r["assigned_arm"]==arm and r["trigger"] is not None for r in rows),
        "complete":sum(r["assigned_arm"]==arm and r["complete_outcome"] for r in rows),
        "window_catastrophic":sum(r["assigned_arm"]==arm and r["complete_outcome"] and r["catastrophic"] for r in rows),
        "window_durable":sum(r["assigned_arm"]==arm and r["durable"] for r in rows),
        "episode_collision":sum(r["assigned_arm"]==arm and r["episode_collision"] for r in rows),
        "episode_offroad":sum(r["assigned_arm"]==arm and r["episode_offroad"] for r in rows)} for arm in (0,1)}
    report=dict(schema="r1_live_recovery_pilot_v1",status="randomized_training_only_feasibility",
                totals=totals,by_assignment=by_arm,lineages=results,
                fitted_lineages=[l for l,r in results.items() if r["offline_fit_performed"]],
                all_lineages_support=all(r["support"]["feasibility_gate"] for r in results.values()),
                teacher_queries=0,archived_prefix_executed=False,prior_labels_used=False,
                candidate_rollouts_performed=False,development_states_used=False,validation_accessed=False,
                release_accessed=False,final_accessed=False,promoted=False,
                claim_boundary="Randomized blocked assignment in seven old gradient training seeds; not matched replay, independent generalization or safety proof. Offline fit only if distinct fit seeds support both directions, plus internal coverage. No candidate closed-loop performance.")
    write(a.output/"r1_live_recovery.json",report)
    print(json.dumps({k:v for k,v in report.items() if k!="lineages"},indent=2))
    print(json.dumps({l:{k:v for k,v in r.items() if k!="rows"} for l,r in results.items()},indent=2))
if __name__=="__main__":main()
