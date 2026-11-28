"""Test the R1 allocation and real-worker command contract, not driving metrics."""
import sys
from pathlib import Path
from types import SimpleNamespace
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import run_r1_curriculum as r1


def flatten(specs):
    return [s for p in specs for s in p["seeds"]]


@pytest.mark.parametrize("budget", r1.BUDGETS)
def test_standard_budget_and_disjoint_rounds(budget):
    rounds = [r1.round_specs(budget, "standard", i) for i in range(3)]
    seeds = [s for specs in rounds for s in flatten(specs)]
    assert len(seeds) == len(set(seeds)) == budget
    assert min(seeds) >= 50000 and max(seeds) <= 52999
    assert all(len(x)==5 for x in rounds)


def test_nested_scale_samples():
    for i in range(3):
        small = set(flatten(r1.round_specs(15,"standard",i)))
        big = set(flatten(r1.round_specs(300,"standard",i)))
        assert small <= big


@pytest.mark.parametrize("budget", [60,150,300])
def test_adaptive_budget_and_failure_focus(budget):
    first = r1.round_specs(budget,"mixed",0)
    assert first == r1.round_specs(budget,"adaptive",0)
    previous = {p["name"]: (10,10 if p["name"]=="intersection_stress" else 0) for p in first}
    adaptive = r1.round_specs(budget,"adaptive",1,previous)
    uniform = r1.round_specs(budget,"mixed",1)
    assert len(flatten(adaptive)) == budget//3
    assert all(p["seeds"] for p in adaptive)
    assert len(adaptive[8]["seeds"]) >= len(uniform[8]["seeds"])
    assert adaptive == r1.round_specs(budget,"adaptive",1,previous)
    assert not set(flatten(first)) & set(flatten(adaptive))


def test_batch_and_worker_command(tmp_path):
    specs = r1.round_specs(300,"mixed",2)
    batches = list(r1.batches(specs))
    assert len(set(k for k,s in batches)) == len(batches)
    assert all(len(s["seeds"])<=3 for k,s in batches)
    assert sorted(s for _,p in batches for s in p["seeds"]) == sorted(flatten(specs))
    args = SimpleNamespace(base_model="b.pt",lateral_adapter="l.pt")
    cmd = r1.worker_command(batches[0][1],tmp_path/"x.npz",args,2,tmp_path/"adapter.pt")
    assert "--no-environment-safety" in cmd and "--adapter" in cmd
    assert "validation16" not in " ".join(cmd) and "release19" not in " ".join(cmd)
    with pytest.raises(ValueError):
        r1.worker_command({**batches[0][1],"seeds":[48000]},tmp_path/"x.npz",args,2,None)


def test_reject_invalid_budget_and_missing_feedback():
    with pytest.raises(ValueError):
        r1.round_specs(15,"adaptive",0)
    with pytest.raises(ValueError):
        r1.round_specs(60,"adaptive",1)
    with pytest.raises(ValueError):
        r1.allocate(10,[1,float("nan")])


def test_worker_metadata_rejects_mismatched_seed():
    spec = r1.round_specs(15,"standard",0)[0]
    episode = dict(seed=spec["seeds"][0],steps=5,success=False,collision=True,out_of_road=False)
    summary = dict(status="complete",stage=spec["name"],mix_beta=1.0,
                   environment_safety=True,episodes=[episode],samples=5)
    assert r1.verify_summary(summary,spec,1.0,True)==(1,1)
    episode["seed"]=48000
    with pytest.raises(ValueError):
        r1.verify_summary(summary,spec,1.0,True)
