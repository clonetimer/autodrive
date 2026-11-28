"""R1-06: bounded learned longitudinal residual on a frozen C0 policy.

The Gaussian is over the latent command, not the clipped physical action.
The environment receives a deterministic bounded mapping of that command.
No simulator truth or external controller is consumed at inference.
"""
from __future__ import annotations
from pathlib import Path
import hashlib
import math
import numpy as np
import torch
from torch import nn
from torch.distributions import Normal

from src.navigation.r1_temporal_authority import R1TemporalDrivingAgent
from src.utils.logger import sha256

FORMAT="r1_residual_ppo_v1"
SIGMA=.35
MAX_DELTA=.25


def bounded_action(anchor,latent):
    """Signed slack scaling preserves steering and the normalized action bounds."""
    if anchor.ndim!=2 or anchor.shape[1]!=2 or latent.shape!=(len(anchor),):
        raise ValueError("expected anchor[B,2] and latent[B]")
    u=anchor[:,1]
    z=latent.tanh()
    up=(1-u).clamp(0,MAX_DELTA)
    down=(1+u).clamp(0,MAX_DELTA)
    delta=z*torch.where(z>=0,up,down)
    return torch.stack((anchor[:,0],(u+delta).clamp(-1,1)),dim=1)


class ResidualPolicy(nn.Module):
    def __init__(self,state_dim):
        super().__init__()
        if state_dim<27 or (state_dim-20)%7:
            raise ValueError("invalid policy-visible state dimension")
        self.state_dim=state_dim
        self.actor=nn.Sequential(nn.Linear(state_dim+2,128),nn.Tanh(),
            nn.Linear(128,64),nn.Tanh(),nn.Linear(64,1))
        # Reward critic + three cost critics. No shared critic gradients in actor.
        self.critic=nn.Sequential(nn.Linear(state_dim+2,128),nn.Tanh(),
            nn.Linear(128,64),nn.Tanh(),nn.Linear(64,4))
        nn.init.zeros_(self.actor[-1].weight)
        nn.init.zeros_(self.actor[-1].bias)

    def forward(self,state,anchor):
        if state.ndim!=2 or state.shape[1]!=self.state_dim or anchor.shape!=(len(state),2):
            raise ValueError("invalid residual policy inputs")
        x=torch.cat((state.float(),anchor.float()),dim=1)
        mean=2*self.actor(x).squeeze(1).tanh()
        return Normal(mean,torch.full_like(mean,SIGMA)),self.critic(x)


def save_residual(path,model,base,lateral,c0,training):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    payload=dict(format=FORMAT,state_dim=model.state_dim,
        state_dict={k:v.detach().cpu() for k,v in model.state_dict().items()},
        base_sha256=sha256(base),lateral_sha256=sha256(lateral),anchor_sha256=sha256(c0),
        training=training)
    torch.save(payload,path)
    return {k:payload[k] for k in ("base_sha256","lateral_sha256","anchor_sha256")}|{"sha256":sha256(path)}


def load_residual(path,base,lateral,c0):
    p=torch.load(path,map_location="cpu",weights_only=True)
    if p.get("format")!=FORMAT or any(p.get(k)!=sha256(v) for k,v in
            (("base_sha256",base),("lateral_sha256",lateral),("anchor_sha256",c0))):
        raise ValueError("residual or frozen anchor hash mismatch")
    m=ResidualPolicy(p["state_dim"])
    m.load_state_dict(p["state_dict"],strict=True)
    m.eval()
    return m,p


class ResidualDrivingAgent:
    def __init__(self,base,lateral,c0,residual):
        self.anchor=R1TemporalDrivingAgent(base,lateral,c0)
        self.residual,_=load_residual(residual,base,lateral,c0)
        self.policy=self.anchor.policy
        self.fingerprint=hashlib.sha256((self.anchor.fingerprint+":"+sha256(residual)).encode()).hexdigest()
        self.last_diagnostics={}

    def reset(self):
        self.anchor.reset()
        self.last_diagnostics={}

    @torch.no_grad()
    def predict(self,observation,deterministic=True):
        s=np.asarray(observation,np.float32)
        a=self.anchor.predict(s,deterministic=True)
        st=torch.as_tensor(s[None]);at=torch.as_tensor(a[None])
        dist,_=self.residual(st,at)
        z=dist.mean if deterministic else dist.sample()
        u=bounded_action(at,z)[0].numpy().astype(np.float32)
        if not np.isfinite(u).all() or u[0]!=a[0]:
            raise RuntimeError("invalid residual or changed steering")
        self.last_diagnostics={**self.anchor.last_diagnostics,
            "r1_residual_correction":float(u[1]-a[1]),
            "r1_residual_anchor_longitudinal":float(a[1]),
            "r1_residual_applied_longitudinal":float(u[1])}
        return u
