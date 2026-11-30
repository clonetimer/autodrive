import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from r1_progress_intervention_contract import *
import numpy as np

def scene():
    v=dict(x=0.,y=0.,speed=0.,yaw=0.,length=4.5,width=1.8)
    return dict(ego=v,traffic=[dict(v,x=10.)],route=[[0.,0.],[15.,0.]],road_heading=0.,lane_offset=0.,completion=.1)

def test_fixed_roster():
    assert len(CASES)==5 and len(ARMS)==4 and all(50000<=c[1]<53000 for c in CASES)

def test_strict_scene_match():
    a=scene();b=scene();b["traffic"][0]["x"]+=.06
    assert match_entry([0.],[0.] if False else a,[0.],a)["match"]
    assert not match_entry([0.],a,[0.],b)["match"]

def test_actions_keep_steering_and_revert():
    a=np.array([.1,-.3],np.float32)
    assert branch_action(a,"moderate",0)[1]==np.float32(.25)
    assert branch_action(a,"wait",29)[0]==a[0]
    assert np.array_equal(branch_action(a,"maximum",30),a)
    assert np.array_equal(branch_action(a,"frozen",0),a)

def test_metrics_use_actual_flags():
    f=dict(offset=0,clearance_m=.5,collision=True,offroad=False,success=False,completion=.11,progress_m=.2,speed=.4)
    assert branch_metrics([f],{"completion":.1})["collision"]
