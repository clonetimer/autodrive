import numpy as np
import torch
import pytest
from src.navigation.r1_residual_ppo import ResidualPolicy
from src.navigation.r1_joint_residual import JointResidualPolicy,bounded_joint_action,sample_matched,save_joint,load_joint
from src.agents.r1_joint_ppo import update


def test_joint_identity_caps_and_matched_initialization():
    torch.manual_seed(7);l=ResidualPolicy(27)
    torch.manual_seed(7);j=JointResidualPolicy(27)
    assert all(torch.equal(v,j.state_dict()[k]) for k,v in l.state_dict().items())
    x=torch.zeros(5,27)
    a=torch.tensor([[1.,-1.],[-1.,1.],[.98,.9],[-.98,-.9],[0.,0.]])
    old,_=l(x,a);new,_=j(x,a)
    assert torch.equal(new.mean[:,1],old.mean)
    assert torch.equal(bounded_joint_action(a,new.mean),a)
    for z in [-100.,100.]:
        u=bounded_joint_action(a,torch.full_like(a,z))
        assert (u.abs()<=1).all()
        assert (u[:,0]-a[:,0]).abs().max()<=.040001
        assert (u[:,1]-a[:,1]).abs().max()<=.250001
    torch.manual_seed(900);expected=old.sample()
    torch.manual_seed(900);z=sample_matched(new,torch.Generator().manual_seed(901))
    assert torch.equal(z[:,1],expected)
    assert new.log_prob(z).shape==(5,)


def test_joint_update_changes_both_heads():
    torch.manual_seed(18)
    m=JointResidualPolicy(27)
    x=torch.randn(64,27);a=torch.zeros(64,2)
    with torch.no_grad():
        d,v=m(x,a);z=d.sample();lp=d.log_prob(z)
    signals=np.zeros((64,4),np.float32)
    signals[:,0]=(z[:,0]+z[:,1]).numpy()
    ep=dict(state=x.numpy(),anchor=a.numpy(),latent=z.numpy(),log_prob=lp.numpy(),value=v.numpy(),signals=signals)
    before={k:v.clone() for k,v in m.state_dict().items()}
    report=update(m,torch.optim.Adam(m.parameters(),lr=1e-4),[ep],np.zeros(3,np.float32),123)
    assert report["updates"]>0
    assert any(not torch.equal(before[k],v) for k,v in m.state_dict().items() if k.startswith("actor."))
    assert any(not torch.equal(before[k],v) for k,v in m.state_dict().items() if k.startswith("steering_actor."))


def test_joint_checkpoint_bound_to_anchor(tmp_path):
    paths=[tmp_path/x for x in ("base","lateral","c0")]
    for p in paths:p.write_bytes(p.name.encode())
    m=JointResidualPolicy(27)
    p=tmp_path/"joint.pt"
    save_joint(p,m,*paths,{})
    loaded,_=load_joint(p,*paths)
    assert all(torch.equal(v,loaded.state_dict()[k]) for k,v in m.state_dict().items())
    paths[-1].write_bytes(b"wrong")
    with pytest.raises(ValueError,match="hash"):
        load_joint(p,*paths)
