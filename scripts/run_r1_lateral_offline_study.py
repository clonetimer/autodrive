"""Close failed live route and run matched offline steering-head feasibility.

Only verified original teacher collections; no new simulator, no teacher call,
no reserved data, no deployment-format checkpoint. Original GPL cannot load a
modified curve hash; this is an isolated offline diagnostic.
"""
from __future__ import annotations
import argparse,copy,json
from pathlib import Path
import _bootstrap
import numpy as np
import torch
from r1_lateral_offline_contract import *
from audit_r1_progress_training_support import (archive,j,digest,audit_base,npz,BC_KEYS,CURVE_KEYS,
    BASE,SOURCE,ROOT,FROZEN_ANCHORS)
from src.agents.trainer import load_checkpoint
from src.agents.distillation import actor_actions
from src.navigation.learned_route_adapter import load_route_adapter,CurveRouteAdapter
from src.utils.logger import sha256

MANIFEST=ROOT/"docs/r1_lateral_offline_sources.json"

def read(p):return json.loads(p.read_text())
def write(p,x):p.write_text(json.dumps(x,indent=2,allow_nan=False)+"\n")

def closeout(root):
    sources=read(MANIFEST)
    require(sources["schema"]=="r1_lateral_offline_sources_v1","wrong source manifest")
    with archive(sources["live"],root) as z:live=j(z,sources["live"]["entry"])
    require(live["schema"]=="r1_live_recovery_pilot_v1" and live["totals"]["episodes"]==84
            and live["totals"]["world_steps"]==34261 and live["totals"]["complete_outcomes"]==66
            and live["fitted_lineages"]==[] and live["all_lineages_support"] is False
            and live["final_accessed"] is False and live["promoted"] is False
            and live["teacher_queries"]==0,"wrong blocked live study")
    with archive(sources["ablation"],root) as z:abl=j(z,sources["ablation"]["entry"])
    require(abl["total_episodes"]==126 and abl["final_accessed"] is False
            and abl["training_performed"] is False,"wrong consumed ablation summary")
    counts={k:{m:v["scale_dev"]["_total"][m] for m in ("episodes","success","collision","offroad","timeout")}
            for k,v in abl["aggregate"].items()}
    require([counts[k]["success"] for k in ("base_only","base_curve","r1_full")]==[2,17,31]
            and [counts[k]["offroad"] for k in ("base_only","base_curve","r1_full")]==[21,7,3],"ablation count drift")
    with archive(sources["continuation"],root) as z:cont=j(z,sources["continuation"]["entry"])
    require(cont["total_rollouts_including_archives"]==405 and cont["promoted"] is False and cont["final_accessed"] is False,
            "wrong matched continuation source")
    gpl={k:{m:v["interaction"][m] for m in ("episodes","successes","collisions","offroad","catastrophic","timeouts")}
         for k,v in cont["summaries"].items()}
    return {"source":sources,"live_totals":live["totals"],"live_by_assignment":live["by_assignment"],
            "live_support":{k:v["support"] for k,v in live["lineages"].items()},
            "scale_ablation":counts,"p3_matched_gpl":gpl,
            "decision":"Close low-speed restart teacher, replay and live option route; retain original R1 v4.2. Separate lateral teacher-support hypothesis only.",
            "no_repeated_simulation":True,"no_promotion":True}

@torch.no_grad()
def predict_base(model,state):
    return np.concatenate([actor_actions(model,torch.as_tensor(state[i:i+512],dtype=torch.float32)).cpu().numpy()
                          for i in range(0,len(state),512)]).astype(np.float32)

@torch.no_grad()
def predict_curve(model,state,action):
    return np.concatenate([model(torch.as_tensor(state[i:i+512]),torch.as_tensor(action[i:i+512]))[0].cpu().numpy()
                          for i in range(0,len(state),512)]).astype(np.float32)

def fit_head(original,state,action,frozen,target,train,seed):
    m=copy.deepcopy(original);m.eval()
    for name,p in m.named_parameters():p.requires_grad_(name.startswith("correction_head."))
    params=[p for p in m.parameters() if p.requires_grad]
    require(len(params)==2,"unexpected correction-head parameters")
    opt=torch.optim.AdamW(params,lr=LR,weight_decay=1e-4)
    rng=np.random.default_rng(seed);updates=exposures=0
    order_hash=__import__("hashlib").sha256()
    for _ in range(EPOCHS):
        order=rng.permutation(train);order_hash.update(order.astype("<i8").tobytes())
        for i in range(0,len(order),BATCH):
            idx=order[i:i+BATCH]
            pred,_=m(torch.as_tensor(state[idx]),torch.as_tensor(action[idx]))
            loss=(pred-torch.as_tensor(target[idx])).square().mean()+ANCHOR_COEF*(pred-torch.as_tensor(frozen[idx])).square().mean()
            require(torch.isfinite(loss).item(),"nonfinite loss")
            opt.zero_grad(set_to_none=True);loss.backward();torch.nn.utils.clip_grad_norm_(params,2.);opt.step()
            updates+=1;exposures+=len(idx)
    changed={}
    for k,v in m.state_dict().items():
        if not k.startswith("correction_head."):
            require(torch.equal(v,original.state_dict()[k]),"frozen encoder/fusion changed")
        else:changed[k]=float((v-original.state_dict()[k]).abs().sum())
    return m,{"updates":updates,"sample_exposures":exposures,"shuffle_sha256":order_hash.hexdigest(),
              "head_parameter_delta_l1":changed,"trainable_parameters":sum(p.numel() for p in params)}

def main():
    p=argparse.ArgumentParser();p.add_argument("--archives",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    a.archives.mkdir(parents=True,exist_ok=True);require(not a.output.exists() or not any(a.output.iterdir()),"choose empty output")
    a.output.mkdir(parents=True,exist_ok=True)
    torch.set_num_threads(1);torch.manual_seed(20261130)
    closure=closeout(a.archives);write(a.output/"route_closeout.json",closure)
    sources=read(SOURCE);results={}
    for item in sources["lineages"]:
        l=item["lineage"];work=a.output/str(l);work.mkdir()
        with archive(item["base"],a.archives) as z:
            receipt=audit_base(z,l)
            bc,bhash=npz(z,BASE+"capability/capability_dataset.npz",BC_KEYS)
            curve,chash=npz(z,BASE+"curve/dataset.npz",CURVE_KEYS)
            for name,entry in (("base.pt",BASE+"capability/model.pt"),("curve.pt",BASE+"curve/curve_route_adapter.pt")):
                (work/name).write_bytes(z.read(entry))
        require((sha256(work/"base.pt"),sha256(work/"curve.pt"))==FROZEN_ANCHORS[l][:2],"wrong frozen model")
        model,cfg,_=load_checkpoint(work/"base.pt")
        original,payload=load_route_adapter(work/"curve.pt",base_model=work/"base.pt")
        require(isinstance(original,CurveRouteAdapter) and cfg.env.state_schema_version==4
                and cfg.env.observation=="state" and cfg.env.neighbors==6,"unexpected frozen schema")
        for p0 in model.parameters():p0.requires_grad_(False)
        for p0 in original.parameters():p0.requires_grad_(False)
        bc_action=predict_base(model,bc["state"])
        check=predict_base(model,curve["state"])
        drift=float(np.max(abs(check-curve["base_action"])))
        require(drift<=2e-5,"archived curve base actions do not match exact checkpoint")
        state=np.concatenate([bc["state"],curve["state"]]).astype(np.float32)
        action=np.concatenate([bc_action,curve["base_action"]]).astype(np.float32)
        target=np.concatenate([bc["target_action"][:,0],curve["teacher_steering"]]).astype(np.float32)
        seeds=np.concatenate([bc["seed"],curve["seed"]])
        group=np.concatenate([np.where(bc["stage"]=="intersection_yield","bc_intersection_idm","bc_other_idm"),
                             np.full(len(curve["state"]),"curve_route_teacher")])
        train,hold=split(seeds);inter=group=="bc_intersection_idm"
        strong=inter&(abs(target)>STRONG_TURN)
        support={str(s):int((strong&(seeds==s)).sum()) for s in INTERSECTION_SEEDS}
        require(sum(support.values())==403 and min(support.values())>=20,"original intersection steering support mismatch")
        frozen=predict_curve(original,state,action)
        before=metrics(frozen,target,seeds,group,hold)
        base_metrics=metrics(action[:,0],target,seeds,group,hold)
        reach=projected(target,action[:,0],original.config.max_correction)
        reachable=float(np.mean(abs(reach[strong]-target[strong])<=1e-6))
        arms={}
        for arm in ARMS:
            y=construct_targets(target,action[:,0],frozen,group,original.config.max_correction,arm)
            m,resources=fit_head(original,state,action,frozen,y,train,20261130+l)
            pred=predict_curve(m,state,action)
            require(np.max(abs(pred-action[:,0]))<=original.config.max_correction+1e-6,"correction bound violated")
            path=work/f"{arm}.diagnostic.pt"
            # Deliberately NOT a curve_route_adapter_v2 checkpoint.
            torch.save({"format":"r1_offline_head_only_not_deployable","lineage":l,"arm":arm,
                        "original_r1_hashes":list(FROZEN_ANCHORS[l]),
                        "head":{k:v.detach().cpu() for k,v in m.state_dict().items() if k.startswith("correction_head.")},
                        "new_gpl_binding_required":True,"offline_only":True},path)
            arms[arm]={"resources":resources,"train_metrics":metrics(pred,target,seeds,group,train),
                       "internal_check_metrics":metrics(pred,target,seeds,group,hold),
                       "diagnostic_head_sha256":sha256(path),"objective_target_sha256":digest(y[train].tobytes())}
        c,t=(arms[k]["resources"] for k in ARMS)
        require(all(c[k]==t[k] for k in ("updates","sample_exposures","shuffle_sha256","trainable_parameters"))
                and c["sample_exposures"]==EPOCHS*len(train),"unmatched optimizer budget")
        gate=offline_gate(before,arms[ARMS[0]]["internal_check_metrics"],arms[ARMS[1]]["internal_check_metrics"])
        require((sha256(work/"base.pt"),sha256(work/"curve.pt"))==FROZEN_ANCHORS[l][:2],"original weight bytes changed")
        # Do not publish source model copies or misleading deployable artifacts.
        (work/"base.pt").unlink();(work/"curve.pt").unlink()
        result={"lineage":l,"original_r1_hashes":list(FROZEN_ANCHORS[l]),"original_bc_npz_sha256":bhash,
                "original_curve_npz_sha256":chash,"bc_state_sha256":receipt["bc_state_sha256"],
                "bc_label_sha256":receipt["bc_label_sha256"],"original_bc_teacher":"full_action_IDM",
                "original_curve_teacher":"fixed_RouteAssist_applied_steering","original_curve_fingerprint":receipt["curve"]["dataset_fingerprint"],
                "intersection_samples":int(inter.sum()),"strong_turn_samples_by_seed":support,
                "strong_turn_reachable_target_fraction":reachable,"archived_base_action_max_delta":drift,
                "fit_rows":len(train),"internal_check_rows":len(hold),"internal_check_seed_ids":list(CHECK_SEEDS),
                "frozen_base_metrics":base_metrics,"frozen_curve_metrics":before,"arms":arms,"offline_gate":gate,
                "new_environment_steps":0,"new_teacher_queries":0,"gpl_rebound":False,"deployment_eligible":False}
        write(work/"result.json",result);results[str(l)]=result
    require(len(results)==3,"missing lineage")
    summary={"schema":"r1_intersection_steering_head_offline_v1","route_closeout":closure,
             "settings":{"epochs":EPOCHS,"batch":BATCH,"lr":LR,"anchor_coef":ANCHOR_COEF,
                         "strong_turn_threshold":STRONG_TURN,"minimum_relative_gain":MIN_REL_GAIN,
                         "max_other_mae_regression":MAX_OTHER_MAE_REGRESSION},
             "lineages":results,"all_lineages_offline_gate":all(v["offline_gate"]["exploratory_offline_gate"] for v in results.values()),
             "new_environment_steps":0,"new_teacher_queries":0,"new_simulator_runs":0,
             "development_rows_used_for_fitting":False,"validation_accessed":False,"release_accessed":False,"final_accessed":False,
             "candidate_rollouts_performed":False,"gpl_rebound":False,"deployment_eligible":False,"promoted":False,
             "claim_boundary":"Original training-only steering targets from two different teacher mechanisms. BC internal-check scenes were seen by original base, and curve holdout is historical training diagnostic; no independent generalization or real driving improvement. New head artifacts deliberately incompatible with deployment; any later candidate requires explicit GPL retraining/rebinding and new protocol."}
    write(a.output/"summary.json",summary)
    print(json.dumps({"all_lineages_offline_gate":summary["all_lineages_offline_gate"],
                      "lineages":{k:{"base":v["frozen_base_metrics"],"frozen":v["frozen_curve_metrics"],
                        "control":v["arms"][ARMS[0]]["internal_check_metrics"],
                        "treatment":v["arms"][ARMS[1]]["internal_check_metrics"],
                        "resources":v["arms"][ARMS[1]]["resources"],"reach":v["strong_turn_reachable_target_fraction"],
                        "gate":v["offline_gate"]} for k,v in results.items()},
                      "new_environment_steps":0,"promoted":False},indent=2))
if __name__=="__main__":main()
