import sys
from pathlib import Path
from types import SimpleNamespace
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_r1_rebuild as r1

@pytest.mark.parametrize("seed",r1.SEEDS)
def test_rebuild_not_old_baseline(seed,tmp_path):
    p=r1.run(SimpleNamespace(seed=seed,mode="research",output=tmp_path/"new",execute=False))
    assert p["seed"]==seed and p["settings"]["ppo_steps"]==32768
    assert p["historical_baseline_recovered"] is False
    assert not p["r1_validation_accessed"] and not p["r1_release_accessed"]
    assert not (tmp_path/"new").exists()

def test_pilot_not_research(tmp_path):
    p=r1.plan(101,"pilot",tmp_path)
    assert p["settings"]["ppo_steps"]==2048
    assert p["mode"]=="pilot"
    assert p["development_split"]=="r1_rebuild_dev"
    with pytest.raises(ValueError):
        r1.plan(12400,"pilot",tmp_path)
