import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from r1_lateral_offline_contract import *
import pytest

def test_fixed_disjoint_seed_groups():
    s=np.array(BC_SEEDS+CURVE_SEEDS)
    fit,check=split(s)
    assert set(s[check])==set(CHECK_SEEDS)
    assert not set(s[fit])&set(s[check])
    assert set(s[check])&set(INTERSECTION_SEEDS)=={55020,55023}
    with pytest.raises(ValueError):split(s[:-1])

def test_matched_objective_only_changes_intersection_teacher_target():
    raw=np.array([.8,-.8,.7]);base=np.zeros(3);frozen=np.array([.1,.1,.1],np.float32)
    g=np.array(["curve_route_teacher","bc_intersection_idm","bc_other_idm"])
    a=construct_targets(raw,base,frozen,g,.18,ARMS[0])
    b=construct_targets(raw,base,frozen,g,.18,ARMS[1])
    assert np.array_equal(a[[0,2]],b[[0,2]])
    assert b[1]==np.float32(-.18) and a[1]==frozen[1]
    assert b[2]==frozen[2]

def fake(m,curve=.1,other=.1):
    return {"intersection_strong":{"mae":m},
            "intersection_strong_by_seed":{"55020":{"mae":m},"55023":{"mae":m}},
            "curve_teacher":{"mae":curve},"other_bc_teacher":{"mae":other}}

def test_gate_requires_incremental_and_preservation_gain():
    assert offline_gate(fake(.2),fake(.19),fake(.17))["exploratory_offline_gate"]
    assert not offline_gate(fake(.2),fake(.16),fake(.17))["exploratory_offline_gate"]
    assert not offline_gate(fake(.2),fake(.19),fake(.17,curve=.11))["exploratory_offline_gate"]
