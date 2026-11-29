import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from audit_r1_progress_training_support import coverage,coverage_masks,validate_episode_rows

def arrays():
    s=np.zeros((12,62),np.float32);s[:,9]=.5
    return s,np.full(12,55000),np.arange(1,13)

def test_wait_requires_ten_prior_contiguous_samples():
    s,se,st=arrays()
    assert coverage_masks(s,se,st)[2].tolist()==[False]*10+[True]*2
    s[5,0]=1/30
    assert not coverage_masks(s,se,st)[2].any()

def test_no_cross_episode_or_missing_step_wait():
    s,se,st=arrays();se[6:]=55001;st[6:]=np.arange(1,7)
    assert not coverage_masks(s,se,st)[2].any()
    st[-1]+=1
    with pytest.raises(ValueError): validate_episode_rows(se,st,[55000,55001],20)

def test_positive_target_distinct_from_recovery():
    s,se,st=arrays();base=np.ones(12);base[10]=-.2
    r=coverage(s,se,st,base,np.ones(12)*.5,np.zeros(12))
    assert r["post_wait_samples"]==2 and r["post_wait_positive_target"]==2
    assert r["post_wait_nonpositive_base"]==r["post_wait_nonpositive_to_positive_target"]==1
    s[:,9]=.01
    assert coverage(s,se,st,base,np.ones(12))["post_wait_samples"]==0

def test_initial_startup_is_not_recovery():
    s,se,st=arrays();s[2:,0]=1/30
    r=coverage(s,se,st,np.zeros(12),np.ones(12))
    assert r["low_speed_samples"]==r["low_speed_initial_two_steps"]==2
    assert r["post_wait_samples"]==0


def test_gpl_zero_based_steps_normalized_to_bc_convention():
    s,se,st=arrays()
    zero=st-1
    validate_episode_rows(se,zero,[55000],20,start_step=0)
    with pytest.raises(ValueError):
        validate_episode_rows(se,zero,[55000],20)
    assert coverage_masks(s,se,zero+1)[2].tolist()==[False]*10+[True]*2
