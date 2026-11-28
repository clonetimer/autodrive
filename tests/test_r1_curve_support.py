import sys
from pathlib import Path
import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_r1_curve_support as m


def rows():
    state=np.zeros((4,27),np.float32)
    state[:,12:20:2]=[.1,.2,.4,.7]
    state[2:,15]=.1
    base=np.zeros((4,2),np.float32)
    steer=np.array([0.,.01,.1,-.2],np.float32)
    return dict(state=state,base_action=base,teacher_steering=steer,
        teacher_correction=steer.copy(),executed_steering=steer.copy(),
        seed=np.array([58000]*4),step=np.arange(4))


def test_curve_coverage_counts():
    r=m.coverage(rows())
    assert r["high_turn_samples"]==2
    assert r["preview_bend_samples"]==2
    assert r["samples"]==4


def test_prefix_is_same_data():
    a=rows()
    assert np.array_equal(m.prefix(a,120)["state"],a["state"])
    with pytest.raises(ValueError):
        m.prefix(a,200)


@pytest.mark.parametrize("key,value",[
    ("seed",np.array([53000]*4)),
    ("step",np.array([0,1,1,3])),
    ("teacher_correction",np.ones(4)),
])
def test_bad_rows_rejected(key,value):
    a=rows()
    a[key]=value
    with pytest.raises(ValueError):
        m.coverage(a)
