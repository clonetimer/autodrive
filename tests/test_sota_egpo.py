import sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import gymnasium as gym
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from src.agents.sota_pid_sac import EGPOCostReplayBuffer,EGPOCostAwareSAC
from src.agents.sota_egpo_env import EGPOExpertEnv
from run_sota_egpo import protocol


def test_replay_keeps_expert_action_and_learner_proposal():
    obs=gym.spaces.Box(-5,5,(62,),dtype=np.float32)
    act=gym.spaces.Box(-1,1,(2,),dtype=np.float32)
    b=EGPOCostReplayBuffer(16,obs,act,device="cpu")
    proposal=np.array([[.7,.5]],np.float32);expert=np.array([[-.2,-.8]],np.float32)
    b.add(np.zeros((1,62),np.float32),np.ones((1,62),np.float32),proposal,
        np.array([1.]),np.array([False]),[{"costs":[0.,0.,.01,1.],"takeover":True,
        "proposal_action":proposal[0].tolist(),"executed_action":expert[0].tolist()}])
    assert np.allclose(b.actions[0,0],expert[0])
    assert np.allclose(b.proposal_actions[0,0],proposal[0])
    assert b.takeovers[0,0,0]==1
    s=b.sample(1)
    assert s.takeovers.shape==(1,1) and s.takeovers.item()==1


class FakeBackend:
    def __init__(self,cfg):self._last_snapshots={"agent0":object()};self.t=0
    def reset(self,seed):
        self.t=0
        return {"agent0":np.zeros(62,np.float32)},{"agent0":{"backend":"metadrive","scenario_seed":seed}}
    def step(self,actions):
        self.t+=1;self._last_snapshots={"agent0":object()}
        a=np.asarray(actions["agent0"],np.float32)
        info={"backend":"metadrive","scenario_seed":61000,"safety_intervention":False,
            "route_assist_intervention":False,"applied_action":a,"progress":.01,
            "collision":False,"out_of_road":False,"success":False,"route_completion":.1,
            "risk":{"front_risk":0.,"rear_risk":0.,"ttc_s":None}}
        return {"agent0":np.zeros(62,np.float32)},{"agent0":0.},{"agent0":self.t==2},{"agent0":False},{"agent0":info}
    def close(self):pass


def test_egpo_env_records_training_only_takeover(monkeypatch):
    import src.agents.sota_egpo_env as mod
    class Teacher:
        def __init__(self,*a):pass
        def reset(self):pass
        def predict(self,state,deterministic=True):return np.array([.2,.3],np.float32)
    class Supervisor:
        def __init__(self,**kw):self.calls=0
        def reset(self):self.calls=0
        def decide(self,action,snapshot):
            self.calls+=1
            applied=np.asarray(action,np.float32).copy()
            intervened=bool(applied[1]>.4)
            if intervened:applied[1]=0.0
            return SimpleNamespace(intervened=intervened,applied=applied,
                reason="student_risky" if intervened else "none")
    monkeypatch.setattr(mod,"R1TemporalDrivingAgent",Teacher)
    monkeypatch.setattr(mod,"SafetySupervisor",Supervisor)
    cfg=SimpleNamespace(backend="metadrive",observation="state",state_schema_version=4,
        neighbors=6,num_agents=1,dataset=None,safety_supervisor=False,route_assist=False)
    env=EGPOExpertEnv(cfg,[61000],4,"base","curve","c0",backend_factory=lambda c:FakeBackend(c))
    env.reset()
    _,_,terminated,truncated,first=env.step(np.array([.7,.2],np.float32))
    assert not terminated and not truncated and first["takeover"] is False
    assert env.teacher_supervisor.calls==0
    obs,reward,terminated,truncated,info=env.step(np.array([.7,.5],np.float32))
    assert terminated and not truncated and info["takeover"] is True
    assert np.allclose(info["proposal_action"],[.7,.5]) and np.allclose(info["expert_action"],[.2,.3])
    assert np.allclose(info["executed_action"],[.2,.3])
    assert info["expert_filter_intervened"] is False and info["takeover_start"] is True
    assert info["takeover_cost"]==1.0 and len(info["costs"])==4
    assert env.teacher_supervisor.calls==1
    assert env.teacher_calls==2 and env.total_takeovers==env.total_takeover_starts==1
    assert env.episodes[-1]["takeover_count"]==1 and env.episodes[-1]["takeover_rate"]==.5
    assert env.episodes[-1]["costs"][3]==1.0 and env.episodes[-1]["takeover_cost"]==1.0
    env.close()


class TinyTakeoverEnv(gym.Env):
    def __init__(self):
        self.observation_space=gym.spaces.Box(-5,5,(62,),dtype=np.float32)
        self.action_space=gym.spaces.Box(-1,1,(2,),dtype=np.float32);self.t=0
    def reset(self,*,seed=None,options=None):
        super().reset(seed=seed);self.t=0
        return np.zeros(62,np.float32),{}
    def step(self,action):
        self.t+=1
        proposal=np.asarray(action,np.float32);executed=-proposal
        return np.full(62,self.t/100,np.float32),.01,self.t%8==0,False,{
            "costs":np.array([float(self.t%8==0),0.,.001,1.],np.float32),
            "takeover":True,"proposal_action":proposal.tolist(),"executed_action":executed.tolist()}


def test_conservative_critic_path_trains_with_takeover_data():
    env=TinyTakeoverEnv()
    m=EGPOCostAwareSAC("MlpPolicy",env,device="cpu",seed=9,policy_kwargs=dict(net_arch=[32,32]),
        buffer_size=128,learning_starts=4,batch_size=4,train_freq=(1,"step"),gradient_steps=1,
        tau=.01,verbose=0,replay_buffer_class=EGPOCostReplayBuffer)
    m.set_conservative_alpha(3.0);m.set_cost_multipliers([.2,.3,.4,.5])
    m.learn(total_timesteps=24)
    assert m.conservative_alpha==3.0 and m.conservative_updates>0 and m.conservative_samples>0
    assert m.cost_dim==4 and m.replay_buffer.costs.shape[-1]==4
    assert m.replay_buffer.takeovers.sum()==24
    assert np.allclose(m.replay_buffer.actions,-m.replay_buffer.proposal_actions)


def test_protocol_labels_non_exact_adaptation_and_sealed_domains():
    p=protocol()
    assert p["adaptation"]["original_expert_gaussian_likelihood_replaced"] is True
    assert p["adaptation"]["conservative_alpha"]==3.0
    assert p["adaptation"]["takeover_cost_limit_per_episode"]==2.0
    assert p["cost_names"][-1]=="takeover_start"
    assert p["teacher_calls_per_arm"]==32000
    assert p["cost_budgets"]==[.05,.05,.04,2.0]
    assert p["dev_domain"]==[64000,64399] and p["dev_scenarios_used"]==[64000,64026]
    assert p["final_reserved"]==[65000,65599]
    assert p["final_accessed"] is False and p["r1_holdout_accessed"] is False


def test_cli_dispatches_eval_and_smoke_workers(monkeypatch):
    import run_sota_egpo as runner
    called=[]
    monkeypatch.setattr(runner,"eval_worker",lambda a:called.append("eval"))
    monkeypatch.setattr(runner,"smoke_worker",lambda a:called.append("smoke"))
    monkeypatch.setattr(sys,"argv",["run_sota_egpo.py","--eval-spec","{}","--output","unused"])
    runner.main()
    monkeypatch.setattr(sys,"argv",["run_sota_egpo.py","--smoke-run","--output","unused"])
    runner.main()
    assert called==["eval","smoke"]


def test_c0_teacher_provenance_rejects_mixed300_and_wrong_lineage(monkeypatch,tmp_path):
    import run_sota_egpo as runner
    from run_r1_frozen_validation import FROZEN
    for seed in runner.SEEDS:
        hashes=dict(zip(("base.pt","curve.pt","longitudinal.pt"),(*runner.PAIRS[seed],runner.C0_HASH[seed])))
        monkeypatch.setattr(runner,"sha",lambda p:hashes[p.name])
        assert runner.verify_c0(tmp_path,seed)==tuple(tmp_path/n for n in hashes)
        assert runner.protocol()["teacher_hashes"][str(seed)]==list(hashes.values())
        hashes["longitudinal.pt"]=FROZEN[seed]
        with pytest.raises(ValueError,match="frozen C0 teacher hash mismatch"):
            runner.verify_c0(tmp_path,seed)
        hashes["longitudinal.pt"]=runner.C0_HASH[next(s for s in runner.SEEDS if s!=seed)]
        with pytest.raises(ValueError,match="frozen C0 teacher hash mismatch"):
            runner.verify_c0(tmp_path,seed)
    workflow=(runner.ROOT/".github/workflows/sota-r1-egpo.yml").read_text(encoding="utf-8")
    assert "name: r1-frozen-46147803653-${{ matrix.seed }}-c0" in workflow
    assert "name: r1-frozen-46147803653-${{ matrix.seed }}-mixed300" not in workflow
