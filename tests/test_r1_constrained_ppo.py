import numpy as np
import torch
from src.navigation.r1_residual_ppo import ResidualPolicy,bounded_action
from src.agents.r1_constrained_ppo import signals,episode_advantage,dual_update,BUDGETS


def test_residual_bounds_identity_and_steering():
    anchor=torch.tensor([[.5,1.],[-.2,-1.],[.3,.9],[.4,-.9],[0.,0.]])
    policy=ResidualPolicy(27)
    d,_=policy(torch.zeros(5,27),anchor)
    assert torch.equal(bounded_action(anchor,d.mean),anchor)
    for z in (-100.,100.):
        action=bounded_action(anchor,torch.full((5,),z))
        assert torch.equal(action[:,0],anchor[:,0])
        assert (action.abs()<=1).all()
        assert (action[:,1]-anchor[:,1]).abs().max()<=.250001


def test_real_signal_channels_and_first_events():
    i=dict(collision=True,out_of_road=False,success=False,progress=.01,risk=dict(front_risk=.9,rear_risk=0.,ttc_s=1.))
    a=signals(i,False,False);b=signals(i,True,False)
    assert a[1]==1 and b[1]==0 and a[2]==0
    assert np.isclose(a[3],1/800)


def test_episode_cost_and_reward_advantage():
    x=np.array([[0,0,0,0],[1,1,0,.1]],np.float32)
    a,r=episode_advantage(x,np.zeros_like(x))
    assert np.allclose(a[-1],x[-1]) and np.allclose(a[0],[.99*.95,.95,0,.095])
    assert np.array_equal(a,r)


def test_dual_budget_direction_and_unconstrained():
    d=np.ones(3,np.float32)
    c=BUDGETS+np.array([.2,-.02,0],np.float32)
    n=dual_update(d,c,True)
    assert n[0]>d[0] and n[1]<d[1] and n[2]==d[2]
    assert np.array_equal(dual_update(d,c,False),np.zeros(3))
