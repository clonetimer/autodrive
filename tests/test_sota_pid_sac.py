import sys
from pathlib import Path
import numpy as np
import gymnasium as gym
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from src.agents.sota_pid_sac import CostAwareSAC,CostReplayBuffer,PIDLagrange,IntegralLagrange
from run_sota_sb3 import SEEDS,profile_plan
from run_sota_pid_sac import protocol,LIMITS


def test_pid_matches_smoothed_omnisafe_update_and_integral_control():
    p=PIDLagrange(LIMITS,kp=.1,ki=.01,kd=.01,delay=3,alpha_p=.95,alpha_d=.9)
    c=np.array([.25,.01,.2])
    result=p.update(c)
    delta=c-LIMITS
    expected_i=np.maximum(0,.01*delta)
    expected_dp=.05*delta
    expected_d=.1*c
    expected=np.maximum(0,.1*expected_dp+expected_i+.01*expected_d)
    assert np.allclose(p.integral,expected_i)
    assert np.allclose(result["proportional"],expected_dp)
    assert np.allclose(result["derivative"],expected_d)
    assert np.allclose(p.multipliers,expected)
    i=IntegralLagrange(LIMITS,lr=.035)
    i.update(c)
    assert np.allclose(i.multipliers,.035*delta.clip(min=-1e9))


def test_cost_replay_buffer_roundtrip_and_shape():
    obs=gym.spaces.Box(-5,5,(62,),dtype=np.float32)
    act=gym.spaces.Box(-1,1,(2,),dtype=np.float32)
    b=CostReplayBuffer(32,obs,act,device="cpu")
    for k in range(8):
        c=np.array([k/10,0.,k/800],np.float32)
        b.add(np.zeros((1,62),np.float32),np.ones((1,62),np.float32)*.01,
            np.zeros((1,2),np.float32),np.array([1.],np.float32),np.array([False]),
            [{"costs":c}])
    sample=b.sample(6)
    assert sample.costs.shape==(6,3) and np.isfinite(sample.costs.numpy()).all()
    with pytest.raises(ValueError,match="costs"):
        b.add(np.zeros((1,62),np.float32),np.zeros((1,62),np.float32),
            np.zeros((1,2),np.float32),np.array([0.]),np.array([False]),[{}])


class TinyCostEnv(gym.Env):
    def __init__(self):
        self.observation_space=gym.spaces.Box(-5,5,(62,),dtype=np.float32)
        self.action_space=gym.spaces.Box(-1,1,(2,),dtype=np.float32);self.t=0
    def reset(self,*,seed=None,options=None):
        super().reset(seed=seed);self.t=0
        return np.zeros(62,np.float32),{}
    def step(self,action):
        self.t+=1
        return np.full(62,self.t/100,np.float32),.01,self.t%8==0,False,{"costs":np.array([float(self.t%8==0),0.,.001],np.float32)}


def test_real_sac_pid_cost_critic_train_and_checkpoint(tmp_path):
    env=TinyCostEnv()
    m=CostAwareSAC("MlpPolicy",env,device="cpu",seed=7,learning_rate=3e-4,gamma=.99,
        policy_kwargs=dict(net_arch=[32,32]),buffer_size=128,learning_starts=4,batch_size=4,
        train_freq=(1,"step"),gradient_steps=1,tau=.01,verbose=0,replay_buffer_class=CostReplayBuffer)
    m.set_cost_multipliers([.2,.3,.4])
    actor={k:v.detach().clone() for k,v in m.actor.state_dict().items()}
    cost={k:v.detach().clone() for k,v in m.cost_critic.state_dict().items()}
    m.learn(total_timesteps=24)
    assert m.num_timesteps==24 and m._n_updates>0 and m.replay_buffer.size()==24
    assert any(not np.array_equal(v.cpu().numpy(),m.actor.state_dict()[k].cpu().numpy()) for k,v in actor.items())
    assert any(not np.array_equal(v.cpu().numpy(),m.cost_critic.state_dict()[k].cpu().numpy()) for k,v in cost.items())
    path=tmp_path/"pid_sac.zip";m.save(path)
    m.save_replay_buffer(tmp_path/"replay.pkl")
    loaded=CostAwareSAC.load(path,device="cpu");loaded.load_replay_buffer(tmp_path/"replay.pkl")
    assert isinstance(loaded.replay_buffer,CostReplayBuffer)
    assert loaded.replay_buffer.size()==24
    assert np.allclose(loaded.cost_multipliers.numpy(),[.2,.3,.4])


def test_disjoint_training_and_frozen_final_domains():
    p=protocol()
    pools=[x for s in SEEDS for j in range(10) for x in profile_plan(s,j)["seed_pool"]]
    assert sorted(pools)==list(range(61000,64000))
    assert p["cost_budgets"]==[.05,.05,.04]
    assert p["dev_domain"]==[64000,64026] and p["final_reserved"]==[65000,65314]
    assert not p["final_accessed"] and not p["r1_holdout_accessed"]
