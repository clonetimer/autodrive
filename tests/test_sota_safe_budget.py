"""Plan-only tests; no simulator creation or sealed-domain access."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_sota_sb3 as shared
import run_sota_pid_sac as pid
import run_sota_egpo as egpo

@pytest.mark.parametrize("runner",[pid,egpo])
def test_budget_rungs_preserve_fixed_protocol(runner):
    runner.configure_budget(32000)
    original=runner.protocol()
    original_profiles={seed:[shared.profile_plan(seed,j) for j in range(10)] for seed in runner.SEEDS}
    try:
        for budget in (100000,200000):
            runner.configure_budget(budget)
            plan=runner.protocol()
            assert runner.BUDGET==budget and runner.SEGMENT_STEPS==budget//10
            assert shared.SEGMENT_STEPS==runner.SEGMENT_STEPS
            assert plan["final_reserved"]==[65000,65599]
            assert not plan["final_accessed"] and not plan["r1_holdout_accessed"]
            assert plan["initialization"]=="independent from scratch at each rung"
            for key in ("reward","cost_budgets","profile_order","train_domain"):
                assert plan[key]==original[key]
            pools=[]
            for seed in runner.SEEDS:
                profiles=plan["train_plans"][str(seed)]
                assert sum(p["steps"] for p in profiles)==budget
                for j,profile in enumerate(profiles):
                    assert {k:v for k,v in profile.items() if k!="steps"}=={k:v for k,v in original_profiles[seed][j].items() if k!="steps"}
                    pools.extend(profile["seed_pool"])
            assert sorted(pools)==list(range(61000,64000))
            if runner is egpo:
                assert plan["teacher_calls_per_arm"]==budget
                assert plan["teacher_hashes"]==original["teacher_hashes"]
                assert plan["adaptation"]==original["adaptation"]
            else:
                assert plan["teacher_calls"]==0
                assert plan["controller"]==original["controller"]
        with pytest.raises(ValueError,match="unregistered safe RL budget"):
            runner.configure_budget(99999)
    finally:
        runner.configure_budget(32000)
    assert runner.protocol()==original

@pytest.mark.parametrize("runner",[pid,egpo])
@pytest.mark.parametrize("budget",[100000,200000])
def test_cli_routes_budget_to_plan(runner,budget,monkeypatch,tmp_path):
    out=tmp_path/"plan.json"
    monkeypatch.setattr(sys,"argv",["runner","--plan-only","--budget",str(budget),"--output",str(out)])
    try:
        runner.main()
        assert runner.read(out)==runner.protocol()
        assert runner.BUDGET==budget
    finally:
        runner.configure_budget(32000)
