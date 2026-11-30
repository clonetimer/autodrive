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

def test_runtime_origin_translation_and_crossing_geometry():
    receipt=coordinate_receipt({"old_origin_in_current_coordinate":[8.,0.]})
    assert receipt["runtime_ego_initial_xy"]==[0.,0.]
    assert receipt["runtime_crossing_center_x"]==8.
    with pytest.raises(ValueError):coordinate_receipt({"old_origin_in_current_coordinate":[-8.,0.]})
    ego={"x":0.,"y":0.,"speed":0.,"yaw":0.}
    g={"ego":ego,"traffic":[{"x":8.,"y":-8.,"speed":4.,"yaw":math.pi/2}]}
    assert initial_check(g,"cross_early")["position_error_m"]==0.
    g["traffic"][0]["y"]=0.
    assert scene_receipt(g,"cross_early",20)["position_error_m"]==0.
    with pytest.raises(ValueError):scene_receipt(g,"cross_early",0)

def test_crossing_center_metric_uses_runtime_origin():
    frame={"offset":0,"clearance_m":None,"collision":False,"offroad":False,"success":False,
           "progress_m":4.,"speed":1.,"geometry":{"completion":.04,"ego":{"x":4.}}}
    assert not metrics([frame],{"completion":0.})["crossing_center_passed"]
    frame["geometry"]["ego"]["x"]=12.
    assert metrics([frame],{"completion":0.})["crossing_center_passed"]
