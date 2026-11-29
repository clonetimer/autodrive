import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from r1_progress_conflict_label_contract import STAGES,full_scene_proxy,validate_geometry
import pytest

def car(id,x,y,yaw=0.,speed=0.):
    return dict(id=id,x=x,y=y,yaw=yaw,speed=speed,length=4.5,width=1.8,active=True)

def scene():
    return dict(seed=50807,step=11,ego=car("ego",0.,0.),traffic=[],route=[[x,0.] for x in range(-5,51)],
                completion=.4,road_heading=0.,lane_offset=0.,lane_width=3.5)

def test_all_traffic_not_only_nearest_six():
    r=scene();r["traffic"]=[car(str(i),i+25,10.) for i in range(6)]+[car("cross",4.,-9.,1.5707963267948966,3.)]
    result=full_scene_proxy(r,1.,3.)
    assert result["known"] and result["flag"] and result["nonparallel"] and "cross" in result["witness_ids"]

def test_unavailable_forward_geometry_is_unknown():
    r=scene();r["route"]=[[0.,0.],[1.,0.]]
    assert not full_scene_proxy(r,1.,3.)["known"]

def test_duplicate_vehicles_rejected():
    r=scene();r["traffic"]=[car("a",1.,2.),car("a",2.,3.)]
    with pytest.raises(ValueError):validate_geometry(r)

def test_fixed_profile_only_original_training_seed_ids():
    p=STAGES["intersection_stress_dense"]
    assert p["traffic_density"]==.22 and len(p["seeds"])==7 and all(50000<=s<53000 for s in p["seeds"])
