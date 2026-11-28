"""R1-07A: bounded learned joint residual on frozen C0; simulation only."""
from __future__ import annotations
import copy
import hashlib
from pathlib import Path
import numpy as np
import torch
from torch.distributions import Independent, Normal
from src.navigation.r1_residual_ppo import ResidualPolicy, SIGMA, MAX_DELTA
from src.navigation.r1_temporal_authority import R1TemporalDrivingAgent
from src.utils.logger import sha256

FORMAT="r1_joint_residual_ppo_v1"
STEER_CAP=.04


def bounded_joint_action(anchor,latent):
    if anchor.ndim!=2 or anchor.shape[1]!=2 or latent.shape!=anchor.shape:
        raise ValueError("expected anchor and joint latent [B,2]")
    caps=anchor.new_tensor([STEER_CAP,MAX_DELTA])
    z=latent.tanh()
    up=torch.minimum((1-anchor).clamp_min(0),caps)
    down=torch.minimum((1+anchor).clamp_min(0),caps)
    return (anchor+z*torch.where(z>=0,up,down)).clamp(-1,1)


class JointResidualPolicy(ResidualPolicy):
    def __init__(self,state_dim):
        # Identical longitudinal actor and critic initialization to R1-06 L.
        super().__init__(state_dim)
        self.steering_actor=copy.deepcopy(self.actor)

    def forward(self,state,anchor):
        longitudinal,values=super().forward(state,anchor)
        steering=2*self.steering_actor(torch.cat((state.float(),anchor.float()),dim=1)).squeeze(1).tanh()
        means=torch.stack((steering,longitudinal.mean),dim=1)
        return Independent(Normal(means,torch.full_like(means,SIGMA)),1),values


def sample_matched(distribution,steering_rng):
    # Keep the longitudinal RNG stream separate from steering exploration.
    mean=distribution.base_dist.loc
    std=distribution.base_dist.scale
    longitudinal=Normal(mean[:,1],std[:,1]).sample()
    steering=torch.normal(mean[:,0],std[:,0],generator=steering_rng)
    return torch.stack((steering,longitudinal),dim=1)


def save_joint(path,model,base,lateral,c0,training):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    payload=dict(format=FORMAT,state_dim=model.state_dim,steering_cap=STEER_CAP,longitudinal_cap=MAX_DELTA,
        state_dict={k:v.detach().cpu() for k,v in model.state_dict().items()},
        base_sha256=sha256(base),lateral_sha256=sha256(lateral),anchor_sha256=sha256(c0),training=training)
    torch.save(payload,path)
    return {k:payload[k] for k in ("base_sha256","lateral_sha256","anchor_sha256")}|{"sha256":sha256(path)}


def load_joint(path,base,lateral,c0):
    p=torch.load(path,map_location="cpu",weights_only=True)
    if (p.get("format")!=FORMAT or p.get("steering_cap")!=STEER_CAP or p.get("longitudinal_cap")!=MAX_DELTA
        or any(p.get(k)!=sha256(v) for k,v in
            (("base_sha256",base),("lateral_sha256",lateral),("anchor_sha256",c0)))):
        raise ValueError("joint residual or frozen anchor hash/cap mismatch")
    m=JointResidualPolicy(p["state_dim"])
    m.load_state_dict(p["state_dict"],strict=True)
    m.eval()
    return m,p


class JointDrivingAgent:
    def __init__(self,base,lateral,c0,residual):
        self.anchor=R1TemporalDrivingAgent(base,lateral,c0)
        self.residual,_=load_joint(residual,base,lateral,c0)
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
        u=bounded_joint_action(at,z)[0].numpy().astype(np.float32)
        delta=u-a
        if not np.isfinite(u).all() or abs(delta[0])>STEER_CAP+1e-6 or abs(delta[1])>MAX_DELTA+1e-6:
            raise RuntimeError("invalid joint residual action")
        self.last_diagnostics={**self.anchor.last_diagnostics,
            "r1_joint_steering_correction":float(delta[0]),
            "r1_joint_longitudinal_correction":float(delta[1]),
            "r1_joint_anchor_steering":float(a[0]),
            "r1_joint_anchor_longitudinal":float(a[1])}
        return u
