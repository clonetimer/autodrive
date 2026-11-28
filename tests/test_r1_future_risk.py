import numpy as np
import torch
import pytest
from src.agents.r1_future_risk_fit import targets,average_precision,forecast_metrics
from src.navigation.r1_future_risk import FutureRiskConfig,FutureRiskAdapter,save_future,load_future,LABELS
from src.navigation.gated_longitudinal_adapter import GatedLongitudinalConfig,GatedLongitudinalTemporalAdapter


def dataset():
    s=np.zeros((30,27),np.float32)
    s[11,20:27]=[.1,.1,0,0,0,1,1]
    c=np.zeros(30,bool);c[14]=True
    return dict(state=s,seed=np.repeat([50000,50001],15),step=np.tile(np.arange(15),2),
        collision=c,out_of_road=np.zeros(30,bool))


def test_future_label_boundaries_and_censoring():
    a=dataset();y,m=targets(a)
    assert y.shape==m.shape==(30,6)
    assert y[4,0]==0 and y[5,0]==1
    assert y[0,3]==1 and m[0,3]
    assert y[15:,0].sum()==0
    assert m[15,0] and not m[21,0] and not m[15,3]
    assert y[0,2]==0 and y[1,2]==1
    assert not m[14,2] and not y[14,2]
    # A currently visible neighbor is not itself a future proximity label.
    assert y[11,2]==0 and not m[11,2]
    a["step"][16]=0
    with pytest.raises(ValueError,match="episode steps"):targets(a)


def test_metrics_have_tie_safe_baseline_and_no_fake_ap():
    assert average_precision(np.array([1,0,0,1]),np.array([.5,.5,.5,.5]))==.5
    assert average_precision(np.zeros(3),np.zeros(3)) is None
    y=np.zeros((2,6),np.float32);p=np.full_like(y,.25);mask=np.ones_like(y,dtype=bool)
    mask[:,0]=False
    m=forecast_metrics(y,mask,p,np.zeros(6))
    assert m[LABELS[0]]["brier"] is None and m[LABELS[1]]["brier"]==.0625


@pytest.mark.parametrize("condition",[False,True])
def test_matched_initialization_and_inference_contract(condition,tmp_path):
    torch.manual_seed(9)
    c0=GatedLongitudinalTemporalAdapter(GatedLongitudinalConfig(state_dim=27))
    torch.manual_seed(9)
    m=FutureRiskAdapter(FutureRiskConfig(state_dim=27,condition_control=condition))
    assert all(torch.equal(v,m.state_dict()[k]) for k,v in c0.state_dict().items())
    x=torch.zeros(2,6,27);x[...,26]=1
    a=torch.tensor([[.12,.2],[-.2,.4]])
    o,l=m.predict_with_risk(x,a)
    assert torch.equal(o[0],a) and l.shape==(2,6) and torch.isfinite(l).all()
    loss=l.square().mean()
    loss.backward()
    assert m.risk_head.bias.grad.abs().sum()>0
    b=tmp_path/"base";lat=tmp_path/"lat";p=tmp_path/"forecast.pt"
    b.write_bytes(b"base");lat.write_bytes(b"lat")
    save_future(p,m,b,lat,{},{"x":np.zeros(1)})
    loaded,_=load_future(p,b,lat)
    assert loaded.config.condition_control==condition
    action,diag=loaded.adapt(x[0].numpy(),a[0].numpy())
    assert action[0]==a[0,0].item() and 0<=diag["r1_future_collision_10"]<=1
    b.write_bytes(b"wrong")
    with pytest.raises(ValueError,match="hash"):load_future(p,b,lat)


def test_optimizer_path_and_diagnostic_metrics():
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
    from src.agents.r1_future_risk_fit import fit
    a=dataset()
    a.update(lateral_action=np.zeros((30,2),np.float32),
        teacher_longitudinal=np.zeros(30,np.float32),
        counterfactual_safety_severity=np.zeros(30,np.float32),
        counterfactual_safety_intervention=np.zeros(30,bool))
    model=FutureRiskAdapter(FutureRiskConfig(state_dim=27,condition_control=True))
    before=model.risk_head.bias.detach().clone()
    report=fit(model,a,1,11)
    assert not torch.equal(before,model.risk_head.bias)
    assert report["diagnostic_holdout"]["samples"]==15
    assert report["diagnostic_holdout"]["steering_passthrough_max_abs_error"]==0
    assert set(report["diagnostic_holdout"]["forecast"])==set(LABELS)
