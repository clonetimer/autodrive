"""Finite-horizon, episode-level PPO/Lagrangian helpers for R1-06."""
from __future__ import annotations
import numpy as np
import torch
from torch import nn
from src.navigation.r1_residual_ppo import SIGMA

BUDGETS=np.array([.05,.05,.04],np.float32)
COST_NAMES=("collision","offroad","near_conflict")


def signals(info,seen_collision,seen_offroad):
    """Common reward and independent cost channels from real step evidence.

    Costs are first collision, first offroad, and near-conflict step/800.
    Finite-horizon per-episode expectations, not a formal safety guarantee.
    """
    collision=bool(info["collision"]);offroad=bool(info["out_of_road"])
    success=bool(info["success"]) and not collision and not offroad
    risk=info["risk"]
    ttc=risk.get("ttc_s")
    front=float(risk["front_risk"]);rear=float(risk["rear_risk"])
    progress=float(info["progress"])
    if not np.isfinite([progress,front,rear]).all() or (ttc is not None and not np.isfinite(ttc)):
        raise ValueError("nonfinite simulator signals")
    near=max(front,rear)>=.68 or (ttc is not None and ttc<=1.8)
    c=float(collision and not seen_collision);o=float(offroad and not seen_offroad)
    reward=10*progress+2*success-2*c-2*o-.002
    return np.array([reward,c,o,float(near)/800],np.float32)


def episode_advantage(signals,values):
    """Each input is exactly one completed finite-horizon episode.

    Reward gamma .99, cost gamma 1; all channels lambda .95. A time-limit
    is terminal for this explicitly finite-horizon task, no reset bootstrap.
    """
    x=np.asarray(signals,np.float32);v=np.asarray(values,np.float32)
    if x.ndim!=2 or x.shape[1]!=4 or v.shape!=x.shape or not len(x):
        raise ValueError("expected nonempty episode [T,4]")
    if not np.isfinite(x).all() or not np.isfinite(v).all():
        raise ValueError("nonfinite rollout")
    gamma=np.array([.99,1,1,1],np.float32)
    advantage=np.empty_like(x);carry=np.zeros(4,np.float32);next_v=np.zeros(4,np.float32)
    for t in range(len(x)-1,-1,-1):
        carry=x[t]+gamma*next_v-v[t]+gamma*.95*carry
        advantage[t]=carry
        next_v=v[t]
    return advantage,advantage+v


def dual_update(dual,mean_cost,constrained):
    dual=np.asarray(dual,np.float32);cost=np.asarray(mean_cost,np.float32)
    if dual.shape!=(3,) or cost.shape!=(3,) or not np.isfinite(dual).all() or not np.isfinite(cost).all():
        raise ValueError("invalid dual or costs")
    return np.clip(dual+2*(cost-BUDGETS),0,10) if constrained else np.zeros(3,np.float32)


def update(model,optimizer,episodes,dual,seed):
    if not episodes:
        raise ValueError("no completed episodes")
    adv=[];returns=[]
    for ep in episodes:
        a,r=episode_advantage(ep["signals"],ep["value"])
        adv.append(a);returns.append(r)
    data={k:torch.as_tensor(np.concatenate([e[k] for e in episodes]),dtype=torch.float32)
          for k in ("state","anchor","latent","log_prob","value")}
    advantage=torch.as_tensor(np.concatenate(adv),dtype=torch.float32)
    target=torch.as_tensor(np.concatenate(returns),dtype=torch.float32)
    # Scale jointly, not independently normalizing cost advantages and changing
    # the meaning of the multipliers. A scalar baseline does not change the objective.
    a=advantage[:,0]-advantage[:,1:]@torch.as_tensor(dual,dtype=torch.float32)
    a=(a-a.mean())/advantage[:,0].std(unbiased=False).clamp_min(.1)
    rng=np.random.default_rng(seed);metrics=[];early=False
    for epoch in range(4):
        indices=rng.permutation(len(a))
        for start in range(0,len(indices),256):
            i=indices[start:start+256]
            dist,v=model(data["state"][i],data["anchor"][i])
            log_ratio=dist.log_prob(data["latent"][i])-data["log_prob"][i]
            ratio=log_ratio.exp()
            policy=-torch.minimum(ratio*a[i],ratio.clamp(.8,1.2)*a[i]).mean()
            value=.5*(v-target[i]).square().mean()
            # Reference latent N(0,sigma) gives a soft trust penalty to the
            # frozen deterministic anchor. Both experimental arms use it.
            anchor_kl=(dist.mean.square()/(2*SIGMA**2)).mean()
            loss=policy+.5*value+.05*anchor_kl
            if not torch.isfinite(loss):
                raise FloatingPointError("nonfinite PPO loss")
            optimizer.zero_grad(set_to_none=True);loss.backward()
            norm=nn.utils.clip_grad_norm_(model.parameters(),.5)
            if not torch.isfinite(norm):
                raise FloatingPointError("nonfinite PPO gradient")
            optimizer.step()
            approx_kl=float(((ratio-1)-log_ratio).detach().mean())
            metrics.append([float(loss.detach()),float(policy.detach()),float(value.detach()),
                            float(anchor_kl.detach()),approx_kl,float(norm)])
            if approx_kl>.03:
                early=True;break
        if early:break
    return dict(zip(("loss","policy_loss","value_loss","anchor_kl","approx_kl","gradient_norm"),
                    np.mean(metrics,axis=0).tolist()))|{"updates":len(metrics),"early_stop":early}
