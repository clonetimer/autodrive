"""Separate simulator child; no training or fallback."""
import argparse,os,sys,traceback
from pathlib import Path
from contract import *
from scene_record import SceneRecorder

def run(a):
    check_source(a.engine);check_models(a.models)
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
    p=argparse.ArgumentParser();p.add_argument("--kind",choices=("doctor","run"),required=True)
    for k in ("engine","models","output"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    try:run(a);sys.stdout.flush();sys.stderr.flush();os._exit(0)
    except Exception:traceback.print_exc();sys.stdout.flush();sys.stderr.flush();os._exit(2)
if __name__=="__main__":main()
