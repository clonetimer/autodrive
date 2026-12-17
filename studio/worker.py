"""Separate simulator child; no training or fallback."""
import argparse,os,sys,traceback
from dataclasses import replace
from pathlib import Path
from contract import *
from scene_record import SceneRecorder
from lane_change_hazard_response import HazardConfig
from comparison import METHODS,identity,check_comparison_models

def run(a):
    check_source(a.engine);check_models(a.models)
    require(not a.record_reset_order or a.kind=="custom-run","reset diagnostics require exploratory custom-run")
    require(not a.canonical_reset_ties or a.record_reset_order,"paired ordering requires reset recording")
    require(not a.hazard_response or a.kind=="custom-run", "hazard response is restricted to exploratory custom-run")
    require(a.hazard_response or (a.hazard_pedal_floor==-0.1 and a.hazard_pedal_rate==0.5 and a.hazard_release_s==0.5),
            "hazard tuning requires explicit --hazard-response on exploratory custom-run")
    HazardConfig(enabled=a.hazard_response,pedal_floor=a.hazard_pedal_floor,
                 pedal_rate_per_s=a.hazard_pedal_rate,release_s=a.hazard_release_s)
    require(not a.lc3_execution or a.kind=="custom-run",
            "LC-3 pre-step execution is allowed only for explicit exploratory custom-run.")
    require(not a.lc3_execution or a.steering_sign in (-1,1),
            "LC-3 execution requires an explicitly calibrated steering sign.")
    require(not a.lc3_longitudinal_assist or (a.kind=="custom-run" and a.lc3_execution and a.hazard_response),
            "LC-3 longitudinal progress assist requires isolated custom-run, LC-3 execution and hazard-response monitoring.")
    require(not a.lc3_limit_opposition or (a.lc3_longitudinal_assist and a.steering_blend==0.55),
            "LC-3 opposition probe requires the guarded 0.55 custom-run comparison.")
    require(a.ablation is None or a.timing_probe, "ablation requires timing probe")
    require(not a.timing_probe or (a.reference_probe and not a.reentry_probe),
            "timing requires isolated reference")
    require(not a.reentry_probe or a.reference_probe,"re-entry requires reference")
    require(not (a.reference_probe and a.coast_probe),"probe modes are exclusive")
    require(not (a.reference_probe or a.coast_probe) or (a.lc3_longitudinal_assist and a.steering_blend==0.45
            and a.canonical_reset_ties and a.lc3_max_duration_s==10.0 and a.steering_sign==1),
            "directional probe requires isolated guarded primary settings")
    sys.path.insert(0,str(a.engine.resolve()))
    import numpy as np
    import torch
    from src.agents.trainer import load_checkpoint
    from src.navigation.gated_longitudinal_adapter import GatedFactorizedDrivingAgent
    from src.envs.metadrive_wrapper import prerequisite_status
    from src.evaluation.capability_suite import standard_capability_suite
    from src.evaluation.interaction_suite import interaction_stress_suite
    import src.evaluation.learned_adapter_evaluator as evaluator
    from src.multi_agent.marl_env import make_parallel_env
    from src.utils.logger import runtime_manifest
    torch.set_num_threads(1)
    status=prerequisite_status()
    require(status["ready"] and status["source_version"]==status["assets_version"]=="0.4.3","MetaDrive 0.4.3 依赖或 assets 不完整："+str(status))
    def load(l):
        f=a.models/l;agent=GatedFactorizedDrivingAgent(f/"base.pt",f/"curve.pt",f/"gpl.pt")
        _,cfg,_=load_checkpoint(f/"base.pt")
        require(cfg.env.backend=="metadrive" and cfg.env.observation=="state" and cfg.env.num_agents==1
                and cfg.env.neighbors==6 and cfg.env.state_schema_version==4,"原始模型输入合同不匹配")
        return agent,cfg.env
    specs={p.name:p for p in (*standard_capability_suite("r1_rebuild_dev",3),*interaction_stress_suite("r1_rebuild_dev",3))}
    require(set(specs)==set(PROFILES),"场景目录与冻结引擎不符。")
    for k,p in PROFILES.items():
        s=specs[k]
        require(list(s.seeds)==p["seeds"] and s.metadrive_map==p["map"] and s.traffic_density==p["density"]
                and s.target_speed==p["speed"] and s.max_steps==p["steps"],"原场景配置不匹配。")
    def env_for(cfg,scene):
        e=specs[scene].env(cfg);e.route_assist=False;e.safety_supervisor=False
        require(e.dataset is None,"不能使用保留数据集。");return e
    if a.kind=="doctor":
        for l in ANCHORS:
            agent,cfg=load(l);act=agent.predict(np.zeros(62,np.float32))
            require(act.shape==(2,) and np.isfinite(act).all(),"模型推理失败")
        agent,cfg=load("101");env=make_parallel_env(env_for(cfg,"curve_tracking"))
        try:
            obs,_=env.reset(seed=57000);agent.reset();action=agent.predict(obs["agent0"])
            _,_,_,_,info=env.step({"agent0":action})
            require(np.array_equal(info["agent0"]["applied_action"],action)
                    and not info["agent0"]["safety_intervention"] and not info["agent0"]["route_assist_intervention"],"实际动作不一致。")
            write(a.output/"doctor.json",{"status":"passed","source":check_source(a.engine),
                "model_hashes":ANCHORS,"runtime":runtime_manifest(),"real_steps":1,"seed":57000,
                "backend":"metadrive","training":False,"reserved_access":False})
        finally:env.close()
    elif a.kind=="custom-run":
        req=read(a.output/"request.json")
        require(req==custom_request(req["lineage"],req["scene"],**req["parameters"]),"探索实验请求无效。")
        agent,cfg=load(req["lineage"])
        base=specs[req["scene"]]
        custom_env=replace(base.env(cfg),metadrive_traffic_density=req["profile"]["density"],
                           target_speed=req["profile"]["speed"],max_steps=req["profile"]["steps"])
        factory=evaluator.make_parallel_env
        evaluator.make_parallel_env=lambda config:SceneRecorder(
            factory(config),a.output,req,
            lc3_execution_enabled=a.lc3_execution,
            steering_sign=a.steering_sign,
            steering_blend=a.steering_blend,
            lc3_max_duration_s=a.lc3_max_duration_s,
            lc3_longitudinal_assist=a.lc3_longitudinal_assist,
            lc3_limit_opposition=a.lc3_limit_opposition,
            record_reset_order=a.record_reset_order,
            coast_probe=a.coast_probe,reference_probe=a.reference_probe,reentry_probe=a.reentry_probe,timing_probe=a.timing_probe,ablation=a.ablation,
            canonical_reset_ties=a.canonical_reset_ties,
            hazard_response_enabled=a.hazard_response,
            hazard_pedal_floor=a.hazard_pedal_floor,
            hazard_pedal_rate_per_s=a.hazard_pedal_rate,
            hazard_release_s=a.hazard_release_s)
        try:
            evaluator.evaluate(lambda name,seed:agent,custom_env,req["profile"]["seeds"],
                     output=a.output,label="AutoDrive R1 exploratory / "+req["scene"],save_trajectories=True)
        finally:evaluator.make_parallel_env=factory
    elif a.kind=="compare-arm":
        req=read(a.output/"request.json")
        require(req==request(req["lineage"],req["scene"]) and a.method in METHODS,"比较请求无效。")
        l=req["lineage"];f=a.models/l;_,cfg,_=load_checkpoint(f/"base.pt");cfg=cfg.env
        require(cfg.backend=="metadrive" and cfg.observation=="state" and cfg.num_agents==1 and cfg.neighbors==6 and cfg.state_schema_version==4,"输入合同不匹配")
        if a.method=="r1":agent,_=load(l)
        elif a.method=="base":
            from src.end_to_end.agent import EndToEndAgent
            agent=EndToEndAgent(f/"base.pt")
        elif a.method=="curve":
            from src.navigation.learned_route_adapter import LearnedRouteAdapterAgent
            agent=LearnedRouteAdapterAgent(f/"base.pt",f/"curve.pt")
        else:
            from src.navigation.sota_imitation import load_actor
            check_comparison_models(a.models)
            agent,_=load_actor(f/"dagger.pt",int(l),"dagger",[ANCHORS[l]["base"],ANCHORS[l]["curve"]],2)
            agent.policy=agent.net;agent.fingerprint=sha(f/"dagger.pt")
        ident=identity(req,a.method)
        require(agent.fingerprint==ident["fingerprint"],"实际模型身份不一致。")
        write(a.output/"identity.json",ident)
        evaluator.evaluate(lambda name,seed:agent,env_for(cfg,req["scene"]),req["profile"]["seeds"],output=a.output,label="Studio compare / "+a.method,save_trajectories=True)
    else:
        req=read(a.output/"request.json")
        require(req==request(req["lineage"],req["scene"]),"运行请求被修改。")
        agent,cfg=load(req["lineage"])
        # Inject a read-only recording wrapper into this child process only.
        factory=evaluator.make_parallel_env
        evaluator.make_parallel_env=lambda config:SceneRecorder(factory(config),a.output,req)
        try:
            evaluator.evaluate(lambda name,seed:agent,env_for(cfg,req["scene"]),req["profile"]["seeds"],
                     output=a.output,label="AutoDrive R1 v4.2 / "+req["scene"],save_trajectories=True)
        finally:evaluator.make_parallel_env=factory
def main():
    p=argparse.ArgumentParser();p.add_argument("--kind",choices=("doctor","run","custom-run","compare-arm"),required=True)
    p.add_argument("--method",choices=tuple(METHODS))
    p.add_argument("--lc3-execution",action="store_true",help="explicitly enable isolated LC-3 pre-step steering for exploratory custom-run only")
    p.add_argument("--steering-sign",type=int,choices=(-1,1),help="measured MetaDrive steering sign; required with --lc3-execution")
    p.add_argument("--steering-blend",type=float,default=0.65,help="exploratory LC-3 steering blend in (0,1]; default preserves the existing adapter setting")
    p.add_argument("--lc3-max-duration-s",type=float,default=8.0,help="exploratory LC-3 outbound maneuver time window; does not change completion or gap thresholds")
    p.add_argument("--record-reset-order",action="store_true",help="archive initial state and neighbor ordering without changing model inputs")
    p.add_argument("--canonical-reset-ties",action="store_true",help="Stage B only: order exact reset ties by encoded features")
    from r2_ablation import MODES
    p.add_argument("--ablation",choices=MODES+("conditional","pursuit"))
    p.add_argument("--timing-probe",action="store_true")
    p.add_argument("--reentry-probe",action="store_true")
    p.add_argument("--reference-probe",action="store_true")
    p.add_argument("--coast-probe",action="store_true")
    p.add_argument("--lc3-limit-opposition",action="store_true",help="isolated 0.55 approach steering probe")
    p.add_argument("--lc3-longitudinal-assist",action="store_true",help="exploratory bounded speed support only when target-lane gap is measured acceptable and cut-in shadow is clear")
    p.add_argument("--hazard-response",action="store_true",help="explicitly enable isolated exploratory online longitudinal hazard response; custom-run only")
    p.add_argument("--hazard-pedal-floor",type=float,default=-0.1,help="exploratory normalized pedal floor; requires --hazard-response")
    p.add_argument("--hazard-pedal-rate",type=float,default=0.5,help="exploratory normalized pedal slew rate per second; requires --hazard-response")
    p.add_argument("--hazard-release-s",type=float,default=0.5,help="exploratory conflict-clear release hold in seconds; requires --hazard-response")
    for k in ("engine","models","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    try:run(a);sys.stdout.flush();sys.stderr.flush();os._exit(0)
    except Exception:traceback.print_exc();sys.stdout.flush();sys.stderr.flush();os._exit(2)
if __name__=="__main__":main()
