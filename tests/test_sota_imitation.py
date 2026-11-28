import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_sota_imitation as m


def test_equal_budget_and_disjoint_rounds():
    for seed in m.SEEDS:
        ps=[m.plan(seed,r,j) for r in range(3) for j in range(10)]
        assert sum(p["steps"] for p in ps)==32000
        pool=[s for p in ps for s in p["seed_pool"]]
        assert len(pool)==len(set(pool))==1000
    assert [m.beta_for("bc",r) for r in range(3)]==[1.,1.,1.]
    assert [m.beta_for("dagger",r) for r in range(3)]==[1.,.5,.2]
    assert sum(m.ARCHIVED_STEPS.values())==396106


def test_exact_teacher_execution_provenance():
    p={"steps":3,"seed_pool":[61000],"round":0}
    d=dict(state=np.zeros((3,62),np.float32),target=np.ones((3,2),np.float32)*.1,
        student=np.zeros((3,2),np.float32),executed=np.ones((3,2),np.float32)*.1,
        seed=np.full(3,61000),episode=np.zeros(3,np.int64),step=np.arange(3),
        used_teacher=np.ones(3,bool),intervened=np.zeros(3,bool))
    assert m.validate_data(d,p,"bc")==1
    d["executed"][1]=0
    with pytest.raises(ValueError,match="provenance"):m.validate_data(d,p,"bc")


def test_digest_depends_on_teacher_and_states():
    a={"state":np.zeros((2,62),np.float32),"target":np.zeros((2,2),np.float32)}
    h=m.dataset_digest(a)
    a["target"][1,1]=.1
    assert m.dataset_digest(a)!=h


@pytest.mark.parametrize("budget,round_steps",[(32000,(1000,1000,1200)),(100000,(3125,3125,3750)),(200000,(6250,6250,7500))])
def test_budget_ladder_preserves_pools_and_round_fractions(budget,round_steps):
    for seed in m.SEEDS:
        ps=[m.plan(seed,r,j,budget) for r in range(3) for j in range(10)]
        assert sum(p["steps"] for p in ps)==budget
        for p in ps:
            assert p["steps"]==round_steps[p["round"]]
            assert p["seed_pool"]==m.plan(seed,p["round"],p["profile"])["seed_pool"]
        pool=[s for p in ps for s in p["seed_pool"]]
        assert len(pool)==len(set(pool))==1000
        assert all(61000<=s<=63999 for s in pool)
    p=m.protocol(budget)
    assert p["budget_world_steps"]==p["teacher_calls_per_online_arm"]==budget
    assert p["round_steps"]==list(round_steps)
    assert p["dagger_beta"]==[1.,.5,.2]
    assert p["methods"]==(["bc","dagger","archive300"] if budget==32000 else ["bc","dagger"])
    if budget!=32000:
        assert p["final_reserved"]==[65000,65599]
        assert "archive300_source_run" not in p


def test_reject_unregistered_budget_and_missing_arms():
    with pytest.raises(ValueError,match="unregistered imitation budget"):
        m.protocol(64000)
    with pytest.raises(ValueError,match="all six online arms required"):
        m.summarize([],None,100000)
