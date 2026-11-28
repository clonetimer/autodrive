import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from run_sota_imitation import beta,protocol,METHODS,SEEDS,profile_plan
def test_frozen_comparison():
    p=protocol()
    assert p["budget"]==p["teacher_calls"]==32000
    assert p["state_dim"]==62 and not p["final_accessed"] and not p["runtime_assists"]
    assert all(beta("bc",j)==1 for j in range(10))
    assert beta("dagger",0)==1 and beta("dagger",9)==0
    pools=[s for seed in SEEDS for j in range(10) for s in profile_plan(seed,j)["seed_pool"]]
    assert len(pools)==len(set(pools))==3000
    assert min(pools)==61000 and max(pools)==63999
