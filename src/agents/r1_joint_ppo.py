"""Joint PPO update: same R1-06 objective, joint likelihood and additive KL."""
import numpy as np
import torch
from torch import nn
from src.navigation.r1_residual_ppo import SIGMA
from src.agents.r1_constrained_ppo import episode_advantage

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
            anchor_kl=(dist.mean.square().sum(dim=-1)/(2*SIGMA**2)).mean()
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
