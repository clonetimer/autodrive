import sys
from pathlib import Path
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import run_r1_visual_transfer as m


def test_fixed_collection_and_diagnostic_seed_split():
    specs=[m.collection_spec(j) for j in range(10)]
    seeds=[s for p in specs for s in p["seeds"]]
    assert len(set(seeds))==20 and all(60000<=s<=60099 for s in seeds)
    assert len([s for s in seeds if s%10==0])==10
    assert len([s for s in seeds if s%10==1])==10


def test_motion_ablation_does_not_mutate_raster():
    obs={"bev":np.full((5,48,48),255,np.uint8),"motion":np.ones(20,np.float32)}
    a=m.visual_observation(obs,"motion")
    b=m.visual_observation(obs,"bev")
    assert not a["bev"].any() and b["bev"].all()
    assert np.array_equal(a["motion"],b["motion"]) and obs["bev"].all()
    with pytest.raises(ValueError):m.visual_observation({"state":np.ones(62)},"bev")


def test_actual_data_contract():
    d={"bev":np.zeros((4,5,48,48),np.uint8),"motion":np.zeros((4,20),np.float32),
       "target":np.zeros((4,2),np.float32),"seed":np.array([60000,60000,60001,60001]),
       "step":np.array([0,1,0,1])}
    d["bev"][:,4,20,20]=255
    m.validate_data(d,m.collection_spec(0))
    d["step"][-1]=0
    with pytest.raises(ValueError,match="duplicate"):m.validate_data(d,m.collection_spec(0))
