import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from r1_controlled_crossing_contract import *
import pytest

def test_all_profiles_share_reference_and_map():
    a=fixture("clear")
    for p in PROFILES:
        b=fixture(p)
        assert np.array_equal(a["tracks"]["ego"]["state"]["position"],b["tracks"]["ego"]["state"]["position"])
        assert np.array_equal(a["map_features"]["ego_lane"]["polyline"],b["map_features"]["ego_lane"]["polyline"])
        assert len(b["tracks"])==(1 if p=="clear" else 2)
        assert np.linalg.norm(b["tracks"]["ego"]["state"]["velocity"][0])==0

def test_crossing_time_and_continuous_traffic():
    for profile,t in (("cross_early",2.),("cross_late",4.)):
        pos,vel,yaw=traffic_track(profile,np.array([0.,t,t+.1]))
        assert pos[1,1]==0 and np.linalg.norm(vel[1])==4
        assert pos[2,1]==pytest.approx(.4)
    assert traffic_track("stopped_lead",np.array([0.,3.]))[0].tolist()==[[2.,0.],[2.,0.]]

def test_wait_then_advance_and_frozen_steering():
    a=np.array([.1,-.1],np.float32)
    assert action_for(a,"wait_then_moderate",29)[1]==np.float32(-.2)
    assert action_for(a,"wait_then_moderate",30)[1]==np.float32(.25)
    assert np.array_equal(action_for(a,"wait_then_moderate",60),a)
    assert all(action_for(a,arm,0)[0]==a[0] for arm in ARMS)

def test_absent_traffic_fails_closed():
    with pytest.raises(ValueError):scene_receipt({"ego":{},"traffic":[]},"cross_early",0)
