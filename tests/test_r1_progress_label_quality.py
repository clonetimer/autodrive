import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from audit_r1_progress_label_quality import sweep_proxy


def state():
    s=np.zeros((1,62),np.float32)
    s[:,2]=1;s[:,9]=.5;s[:,12:20:2]=[.1,.2,.4,.7]
    return s


def neighbor(s,dx,dy,vx,vy,sin_heading=0):
    s[:,20:27]=[dx/60,dy/20,vx/30,vy/30,sin_heading,(1-sin_heading**2)**.5,1]


def test_stationary_obstruction_flag_and_missing_mask():
    s=state();neighbor(s,8,0,0,0)
    hit,cross,unknown=sweep_proxy(s,1,3)
    assert hit[0] and not cross[0] and not unknown[0]
    s[:,26]=0
    assert not sweep_proxy(s,1,3)[0][0]


def test_transverse_motion_flag():
    s=state();neighbor(s,4,-9,0,3,1)
    hit,cross,unknown=sweep_proxy(s,1,3)
    assert hit[0] and cross[0] and not unknown[0]


def test_degenerate_or_exhausted_preview_is_unknown():
    s=state();s[:,12:20]=0
    hit,cross,unknown=sweep_proxy(s,1,3)
    assert unknown[0] and not hit[0]
    s=state()
    assert sweep_proxy(s,10,4)[2][0]


def test_relative_velocity_transformed_to_current_ego_frame():
    s=state();s[:,0]=.1;neighbor(s,20,0,-3,0)
    assert sweep_proxy(s,1,4)[0][0]
    assert not sweep_proxy(s,0,2)[0][0]
