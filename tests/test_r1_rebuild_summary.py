"""Contract checks; synthetic rows do not establish driving performance."""
import sys
from pathlib import Path
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import summarize_r1_rebuild as m


def row(**extra):
    return dict(success=False,collision=False,out_of_road=True,
                safety_interventions=0,route_assist_interventions=0,
                steps=20,route_completion=.25,lane_abs_error_m=.2,avg_speed_mps=4.,**extra)


def test_score_keeps_failure_and_joint_catastrophic():
    a=row()
    b=row()
    b["collision"]=True
    c=row()
    c.update(success=True,out_of_road=False)
    s=m.score([a,b,c])
    assert s["episodes"]==3 and s["success"]==1
    assert s["catastrophic"]==2 and s["collision"]==1 and s["offroad"]==2


@pytest.mark.parametrize("key,value",[("success",True),("safety_interventions",1),
    ("route_assist_interventions",None),("steps",0),("route_completion",float("nan"))])
def test_invalid_episode_is_rejected(key,value):
    a=row()
    a[key]=value
    with pytest.raises(ValueError):
        m.score([a])


def test_missing_run_cannot_be_matrix_pass(tmp_path):
    result=m.summarize([tmp_path/"missing"],True)
    assert result["status"]=="incomplete_or_failed" and result["errors"]
