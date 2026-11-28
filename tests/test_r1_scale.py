"""Scale experiment contract tests; not a simulator result."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_r1_scale as m


def test_complete_ladder_reuses_existing_controls():
    assert len(set(m.NEW_ARMS))==15
    assert len(set(m.LADDER))==21
    assert sum(b for s,mode,b in m.NEW_ARMS)==2745
    assert set(m.LADDER)-set(m.NEW_ARMS)=={(s,mode,60) for s,mode in m.CONTROL60}
    assert (101,"mixed",15) not in m.NEW_ARMS


def test_common_profile_seed_prefixes_and_domains():
    for mode,budgets in (("standard",(15,60,150,300)),("mixed",(60,150,300))):
        for i in range(3):
            specs=[m.curriculum.round_specs(b,mode,i) for b in budgets]
            for small,large in zip(specs,specs[1:]):
                for s,l in zip(small,large):
                    assert s["seeds"]==l["seeds"][:len(s["seeds"])]
                    assert all(50000<=v<=52999 for v in l["seeds"])


def test_paired_failure_tradeoff_is_not_hidden():
    a={"success":True,"collision":False,"out_of_road":False}
    b={"success":False,"collision":True,"out_of_road":False}
    c={"success":False,"collision":False,"out_of_road":True}
    r=m.paired({1:a,2:b,3:b},{1:c,2:a,3:c})
    assert r==dict(failure_to_success=1,success_to_failure=1,
                   catastrophic_resolved=1,catastrophic_introduced=1)
    with pytest.raises(ValueError,match="unpaired"):
        m.paired({1:a},{2:a})


def test_incomplete_matrix_rejected():
    with pytest.raises(ValueError,match="fifteen"):
        m.summarize([])
