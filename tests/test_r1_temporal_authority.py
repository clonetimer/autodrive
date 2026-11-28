"""Architecture-only checks; actual driving is evaluated separately."""
import torch
import pytest
from src.navigation.r1_temporal_authority import (
    R1AuthorityConfig,R1TemporalAuthorityAdapter,save_r1_adapter,load_r1_adapter)


def model(t=False,e=False):
    torch.manual_seed(41)
    return R1TemporalAuthorityAdapter(R1AuthorityConfig(state_dim=34,temporal_neighbors=t,separate_empty_gate=e))


def states():
    x=torch.zeros(2,6,34)
    x[...,2]=1.
    x[...,12:20:2]=torch.tensor([.1,.2,.4,.7])
    return x


@pytest.mark.parametrize("t,e",[(False,False),(True,False),(False,True),(True,True)])
def test_identity_and_finite(t,e):
    m=model(t,e)
    x=states();a=torch.tensor([[.123,-.4],[-.25,.9]])
    out=m(x,a)
    assert torch.equal(out[0],a)
    assert all(torch.isfinite(z).all() for z in out)


def test_empty_gate_allows_needed_correction():
    x=states();a=torch.zeros(2,2)
    h=model();e=model(e=True)
    with torch.no_grad():
        for m in (h,e):
            m.residual_head.bias.fill_(.5)
        e.empty_gate_head.bias.fill_(4.)
        assert torch.equal(h(x,a)[0],a)
        z=e(x,a)
        assert (z[0][:,1]>.1).all()
        assert torch.equal(z[0][:,0],a[:,0])
        assert (z[6]==0).all()


def test_past_neighbor_history_and_slot_permutation():
    h=model();t=model(t=True)
    x=states();y=x.clone()
    y[:,:-1,20:27]=torch.tensor([.2,.3,-.1,.05,0,1,1])
    z=y.clone()
    z[:,:,20:27]=y[:,:,27:34];z[:,:,27:34]=y[:,:,20:27]
    with torch.no_grad():
        assert torch.equal(h.scene_encoder(x)[0],h.scene_encoder(y)[0])
        assert not torch.allclose(t.scene_encoder(x)[0],t.scene_encoder(y)[0])
        assert torch.allclose(t.scene_encoder(y)[0],t.scene_encoder(z)[0],atol=1e-6,rtol=1e-5)


def test_distinct_format_and_hash_bound(tmp_path):
    import numpy as np
    b=tmp_path/"base";l=tmp_path/"lateral";p=tmp_path/"r1.pt"
    b.write_bytes(b"base");l.write_bytes(b"lateral")
    m=model(True,True)
    save_r1_adapter(p,m,b,l,{},{"test":np.zeros(2)})
    loaded,_=load_r1_adapter(p,b,l)
    assert loaded.config.temporal_neighbors and loaded.config.separate_empty_gate
    a=torch.zeros(2,2);x=states()
    with torch.no_grad():
        assert torch.equal(m(x,a)[0],loaded(x,a)[0])
    b.write_bytes(b"changed")
    with pytest.raises(ValueError,match="hash"):
        load_r1_adapter(p,b,l)
