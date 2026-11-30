import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from r1_progress_preference_contract import *
import pytest

def result(*,cat=False,durable=True,progress=5.,complete=True,success=False):
    return dict(catastrophic=cat,durable_progress=durable,signed_progress_m=progress,
                complete_comparison_horizon=complete,success=success)

def test_fixed_roster_and_grouping():
    assert sum(map(len,CASES.values()))==18
    assert {split(s) for s in SEEDS}=={"fit","internal_check"}
    assert len({(l,s) for l in LINEAGES for s,_ in CASES[l]})==18
    assert all(11<=k<=701 for l in LINEAGES for _,k in CASES[l])

def test_actual_collision_precedes_progress():
    assert preference(result(cat=True,progress=50),result(durable=False,progress=0))==("b","observed_catastrophe_avoidance")
    assert preference(result(cat=True),result(cat=True))[0] is None
    assert preference(result(complete=False),result(cat=True))[0] is None

def test_no_preference_from_transient_displacement():
    assert preference(result(durable=False,progress=20),result(durable=False,progress=0))[0] is None
    assert preference(result(progress=6),result(progress=4))==("a","sustained_progress_advantage")
    assert preference(result(progress=5.5),result(progress=5))[0] is None

def test_history_match_and_schedules():
    x=np.zeros((HISTORY,62))
    assert history_match(x,x)["match"]
    y=x.copy();y[0,0]=.01
    assert not history_match(x,y)["match"]
    a=np.array([.2,-.1],np.float32)
    assert branch_action(a,"wait_then_moderate",0)[1]==np.float32(-.2)
    assert branch_action(a,"wait_then_moderate",30)[1]==np.float32(.25)
    assert np.array_equal(branch_action(a,"wait_then_moderate",60),a)

def test_durable_progress_recomputed_from_final_two_seconds():
    frames=[dict(offset=k,pre_state=[0.]*62,collision=False,offroad=False,success=False,
                 terminated=False,truncated=k==99,progress_m=.1,speed=1.,
                 clearance_m=None,post_geometry={"completion":k*.001}) for k in range(100)]
    assert branch_metrics(frames,{"completion":0.})["durable_progress"]
    for f in frames[-20:]:f["progress_m"]=0.;f["speed"]=0.
    assert not branch_metrics(frames,{"completion":0.})["durable_progress"]
