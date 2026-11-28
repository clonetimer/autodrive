import sys
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_sota_sb3 as m
from src.agents.sota_env import SotaGymEnv,reward_cost


def test_fixed_disjoint_protocol():
    p=m.protocol()
    pools=[x for seed in m.SEEDS for i in range(10) for x in m.profile_plan(seed,i)["seed_pool"]]
    assert sorted(pools)==list(range(61000,64000))
    assert sum(m.profile_plan(101,i)["steps"] for i in range(10))==32000
    assert p["dev_domain"]==[64000,64026] and p["final_reserved"]==[65000,65314]
    assert not p["final_accessed"] and not p["runtime_assists"]


class FakeBackend:
    def reset(self,seed):
        self.seed=seed
        return {"agent0":np.zeros(62,np.float32)},{"agent0":{"backend":"metadrive","scenario_seed":seed}}
    def step(self,actions):
        i={"backend":"metadrive","scenario_seed":self.seed,"safety_intervention":False,
            "route_assist_intervention":False,"applied_action":actions["agent0"],
            "progress":.001,"collision":False,"out_of_road":False,"success":False,
            "route_completion":.1,"risk":{"front_risk":0.,"rear_risk":0.,"ttc_s":None}}
        return {"agent0":np.zeros(62,np.float32)},{"agent0":0.},{"agent0":False},{"agent0":False},{"agent0":i}
    def close(self):pass


def test_exact_budget_and_real_seed_contract():
    cfg=SimpleNamespace(backend="metadrive",observation="state",state_schema_version=4,
        neighbors=6,num_agents=1,dataset=None,safety_supervisor=False,route_assist=False)
    env=SotaGymEnv(cfg,[61000,61001],2,lambda _:FakeBackend())
    assert env.reset()[1]["scenario_seed"]==61000
    assert env.step(np.zeros(2,np.float32))[3] is False
    o,r,t,tr,i=env.step(np.zeros(2,np.float32))
    assert tr and not t and i["budget_truncated"]
    assert env.world_steps==sum(e["steps"] for e in env.episodes)==2
    assert env.episodes[0]["budget_truncated"]
    with pytest.raises(RuntimeError):env.step(np.zeros(2,np.float32))
    with pytest.raises(ValueError):SotaGymEnv(cfg,[65000],2,lambda _:FakeBackend())


def test_reward_and_cost_first_event():
    info=dict(progress=.01,collision=True,out_of_road=False,success=False,risk=dict(front_risk=.9,rear_risk=0.,ttc_s=1.))
    r,c=reward_cost(info,False,False);r2,c2=reward_cost(info,True,False)
    assert c[0]==1 and c2[0]==0 and c[2]==1/800
    assert np.isclose(r2-r,2.)


def test_incomplete_matrix_rejected():
    with pytest.raises(ValueError,match="12"):m.summarize([])


@pytest.mark.parametrize("budget", [100000, 200000])
def test_extended_budget_contract(budget):
    original=m.protocol()
    try:
        m.configure_budget(budget)
        p=m.protocol()
        assert p["planned_budget"]==budget
        assert p["methods"]==["ppo","sac","td3"]
        assert p["final_reserved"]==[65000,65599]
        assert p["dev_scenarios_used"]==[64000,64026]
        assert all(sum(m.profile_plan(seed,i)["steps"] for i in range(10))==budget for seed in m.SEEDS)
        assert m.SEGMENT_STEPS%200==0
        with pytest.raises(ValueError,match="9"):m.summarize([])
        with pytest.raises(ValueError):m.configure_budget(100001)
    finally:
        m.configure_budget(32000)
    assert m.protocol()==original
