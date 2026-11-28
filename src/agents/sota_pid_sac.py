"""Multi-constraint SAC with PID-Lagrangian and integral-only controls.

The PID update follows the public OmniSafe PIDLagrangian equations. This
module extends scalar PID-SAC to three separately budgeted cost channels.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Any
import numpy as np
import torch as th
from torch import nn
import torch.nn.functional as F
from stable_baselines3 import SAC
from stable_baselines3.common.buffers import ReplayBuffer
from stable_baselines3.common.utils import polyak_update


@dataclass
class CostReplaySamples:
    observations: th.Tensor
    actions: th.Tensor
    next_observations: th.Tensor
    dones: th.Tensor
    rewards: th.Tensor
    costs: th.Tensor
    takeovers: th.Tensor
    proposal_actions: th.Tensor


class CostReplayBuffer(ReplayBuffer):
    """SB3 replay buffer extended with per-transition cost vectors."""
    def __init__(self,*args,cost_dim:int=3,**kwargs):
        super().__init__(*args,**kwargs)
        if self.optimize_memory_usage:
            raise ValueError("cost replay requires explicit next-observation storage")
        self.cost_dim=cost_dim
        self.costs=np.zeros((self.buffer_size,self.n_envs,cost_dim),dtype=np.float32)
        self.takeovers=np.zeros((self.buffer_size,self.n_envs,1),dtype=np.float32)
        self.proposal_actions=np.zeros((self.buffer_size,self.n_envs,self.action_dim),dtype=np.float32)

    def add(self,obs,next_obs,action,reward,done,infos):
        if any("costs" not in i for i in infos):
            raise ValueError("missing per-transition costs")
        costs=np.asarray([i["costs"] for i in infos],dtype=np.float32)
        if costs.shape!=(self.n_envs,self.cost_dim) or not np.isfinite(costs).all() or (costs<0).any():
            raise ValueError("each real transition must include a finite nonnegative cost vector")
        raw=np.asarray(action,dtype=np.float32).reshape((self.n_envs,self.action_dim))
        proposals=np.asarray([i.get("proposal_action",raw[k]) for k,i in enumerate(infos)],dtype=np.float32)
        executed=np.asarray([i.get("executed_action",raw[k]) for k,i in enumerate(infos)],dtype=np.float32)
        takeover=np.asarray([i.get("takeover",False) for i in infos],dtype=np.float32).reshape(self.n_envs,1)
        if proposals.shape!=raw.shape or executed.shape!=raw.shape or not np.isfinite(proposals).all() or not np.isfinite(executed).all() or not np.isin(takeover,[0.,1.]).all():
            raise ValueError("invalid proposal/executed action or takeover flag")
        self.costs[self.pos]=costs
        self.takeovers[self.pos]=takeover
        self.proposal_actions[self.pos]=proposals
        super().add(obs,next_obs,executed,reward,done,infos)

    def _get_samples(self,batch_inds,env=None):
        env_indices=np.random.randint(0,high=self.n_envs,size=(len(batch_inds),))
        next_obs=self._normalize_obs(self.next_observations[batch_inds,env_indices,:],env)
        data=(
            self._normalize_obs(self.observations[batch_inds,env_indices,:],env),
            self.actions[batch_inds,env_indices,:],
            next_obs,
            (self.dones[batch_inds,env_indices]*(1-self.timeouts[batch_inds,env_indices])).reshape(-1,1),
            self._normalize_reward(self.rewards[batch_inds,env_indices].reshape(-1,1),env),
            self.costs[batch_inds,env_indices,:],
            self.takeovers[batch_inds,env_indices,:],
            self.proposal_actions[batch_inds,env_indices,:],
        )
        tensors=[self.to_torch(x) for x in data]
        return CostReplaySamples(*tensors)


class TwinCostCritic(nn.Module):
    """Two independent vector-valued cost critics; output shape [batch,3]."""
    def __init__(self,obs_dim:int,action_dim:int,cost_dim:int=3,hidden=(128,128)):
        super().__init__()
        def network():
            layers=[];n=obs_dim+action_dim
            for h in hidden:
                layers.extend((nn.Linear(n,h),nn.ReLU()));n=h
            layers.append(nn.Linear(n,cost_dim))
            return nn.Sequential(*layers)
        self.q1=network();self.q2=network()

    def forward(self,obs,action):
        x=th.cat((obs.float(),action.float()),dim=-1)
        return self.q1(x),self.q2(x)


class CostAwareSAC(SAC):
    """SB3 SAC with three cost critics and an externally updated multiplier."""
    cost_dim=3

    def _setup_model(self):
        super()._setup_model()
        obs_dim=int(np.prod(self.observation_space.shape))
        act_dim=int(np.prod(self.action_space.shape))
        self.cost_critic=TwinCostCritic(obs_dim,act_dim,self.cost_dim).to(self.device)
        self.cost_critic_target=TwinCostCritic(obs_dim,act_dim,self.cost_dim).to(self.device)
        self.cost_critic_target.load_state_dict(self.cost_critic.state_dict())
        self.cost_critic_optimizer=th.optim.Adam(self.cost_critic.parameters(),lr=self.lr_schedule(1))
        self.cost_multipliers=th.zeros(self.cost_dim,dtype=th.float32,device=self.device)
        self.conservative_alpha=0.0
        self.conservative_updates=0
        self.conservative_samples=0

    def _excluded_save_params(self):
        return super()._excluded_save_params()+["cost_critic","cost_critic_target"]

    def _get_torch_save_params(self):
        state_dicts,variables=super()._get_torch_save_params()
        state_dicts.extend(["cost_critic","cost_critic_target","cost_critic_optimizer"])
        variables.append("cost_multipliers")
        return state_dicts,variables

    def set_conservative_alpha(self,value):
        value=float(value)
        if not np.isfinite(value) or value<0:
            raise ValueError("conservative alpha must be finite and nonnegative")
        self.conservative_alpha=value

    def set_cost_multipliers(self,values):
        x=np.asarray(values,dtype=np.float32)
        if x.shape!=(self.cost_dim,) or not np.isfinite(x).all() or (x<0).any():
            raise ValueError("three finite nonnegative Lagrange multipliers required")
        self.cost_multipliers=th.as_tensor(x,dtype=th.float32,device=self.device)

    def train(self,gradient_steps:int,batch_size:int=64):
        self.policy.set_training_mode(True)
        optimizers=[self.actor.optimizer,self.critic.optimizer,self.cost_critic_optimizer]
        if self.ent_coef_optimizer is not None:
            optimizers.append(self.ent_coef_optimizer)
        self._update_learning_rate(optimizers)
        actor_losses=[];reward_losses=[];cost_losses=[];ent_losses=[];ent_values=[]
        for step in range(gradient_steps):
            data=self.replay_buffer.sample(batch_size,env=self._vec_normalize_env)
            if not hasattr(data,"costs") or data.costs.shape!=(batch_size,self.cost_dim):
                raise RuntimeError("cost replay samples missing or malformed")
            if self.use_sde:self.actor.reset_noise()
            actions_pi,log_prob=self.actor.action_log_prob(data.observations)
            log_prob=log_prob.reshape(-1,1)
            if self.ent_coef_optimizer is not None and self.log_ent_coef is not None:
                ent_coef=th.exp(self.log_ent_coef.detach())
                ent_loss=-(self.log_ent_coef*(log_prob+self.target_entropy).detach()).mean()
                self.ent_coef_optimizer.zero_grad();ent_loss.backward();self.ent_coef_optimizer.step()
                ent_losses.append(float(ent_loss.detach()))
            else:
                ent_coef=self.ent_coef_tensor
            ent_values.append(float(ent_coef.detach()))
            with th.no_grad():
                next_actions,next_log_prob=self.actor.action_log_prob(data.next_observations)
                next_r=th.cat(self.critic_target(data.next_observations,next_actions),dim=1).min(dim=1,keepdim=True).values
                target_r=data.rewards+(1-data.dones)*self.gamma*(next_r-ent_coef*next_log_prob.reshape(-1,1))
                next_c1,next_c2=self.cost_critic_target(data.next_observations,next_actions)
                next_c=th.maximum(next_c1,next_c2)
                target_c=data.costs+(1-data.dones)*self.gamma*next_c
            current_r=self.critic(data.observations,data.actions)
            reward_loss=.5*sum(F.mse_loss(q,target_r) for q in current_r)
            if self.conservative_alpha>0:
                newbie_r=self.critic(data.observations,data.proposal_actions)
                takeover=data.takeovers.reshape(-1,1)
                if bool(takeover.any()):
                    conservative=sum((takeover*(q_exec-q_new)).mean() for q_exec,q_new in zip(current_r,newbie_r))
                    reward_loss=reward_loss-self.conservative_alpha*conservative
                    self.conservative_updates+=1
                    self.conservative_samples+=int(takeover.sum().item())
            self.critic.optimizer.zero_grad();reward_loss.backward();self.critic.optimizer.step()
            current_c1,current_c2=self.cost_critic(data.observations,data.actions)
            cost_loss=.5*(F.mse_loss(current_c1,target_c)+F.mse_loss(current_c2,target_c))
            self.cost_critic_optimizer.zero_grad();cost_loss.backward();self.cost_critic_optimizer.step()
            q_r=th.cat(self.critic(data.observations,actions_pi),dim=1).min(dim=1,keepdim=True).values
            q_c1,q_c2=self.cost_critic(data.observations,actions_pi)
            q_c=th.maximum(q_c1,q_c2)
            penalty=(q_c*self.cost_multipliers.detach().reshape(1,-1)).sum(dim=1,keepdim=True)
            actor_loss=(ent_coef*log_prob-q_r+penalty).mean()/(1+self.cost_multipliers.sum().detach())
            self.actor.optimizer.zero_grad();actor_loss.backward();self.actor.optimizer.step()
            if step%self.target_update_interval==0:
                polyak_update(self.critic.parameters(),self.critic_target.parameters(),self.tau)
                polyak_update(self.cost_critic.parameters(),self.cost_critic_target.parameters(),self.tau)
                polyak_update(self.batch_norm_stats,self.batch_norm_stats_target,1.)
            actor_losses.append(float(actor_loss.detach()))
            reward_losses.append(float(reward_loss.detach()))
            cost_losses.append(float(cost_loss.detach()))
        self._n_updates+=gradient_steps
        self.logger.record("train/n_updates",self._n_updates,exclude="tensorboard")
        self.logger.record("train/actor_loss",float(np.mean(actor_losses)))
        self.logger.record("train/critic_loss",float(np.mean(reward_losses)))
        self.logger.record("train/cost_critic_loss",float(np.mean(cost_losses)))
        self.logger.record("train/cost_lambda_collision",float(self.cost_multipliers[0]))
        self.logger.record("train/cost_lambda_offroad",float(self.cost_multipliers[1]))
        self.logger.record("train/cost_lambda_near",float(self.cost_multipliers[2]))
        self.logger.record("train/ent_coef",float(np.mean(ent_values)))
        if ent_losses:self.logger.record("train/ent_coef_loss",float(np.mean(ent_losses)))


class IntegralLagrange:
    def __init__(self,limits,lr=.035,maximum=100.):
        self.limits=np.asarray(limits,np.float64);self.lr=float(lr);self.maximum=float(maximum)
        self.multipliers=np.zeros_like(self.limits)
    def update(self,cost):
        c=np.asarray(cost,np.float64)
        if c.shape!=self.limits.shape or not np.isfinite(c).all() or (c<0).any():
            raise ValueError("invalid episode cost")
        error=c-self.limits
        self.multipliers=np.clip(self.multipliers+self.lr*error,0,self.maximum)
        return dict(error=error.tolist(),integral=self.multipliers.tolist(),
                    derivative=np.zeros_like(error).tolist(),multipliers=self.multipliers.tolist())


class PIDLagrange:
    """OmniSafe-style smoothed PID multiplier, independently per cost channel."""
    def __init__(self,limits,kp=.1,ki=.01,kd=.01,delay=15,alpha_p=.95,alpha_d=.9,maximum=100.):
        from collections import deque
        self.limits=np.asarray(limits,np.float64);n=len(self.limits)
        self.kp=float(kp);self.ki=float(ki);self.kd=float(kd);self.alpha_p=float(alpha_p);self.alpha_d=float(alpha_d)
        if delay<1 or not 0<=alpha_p<1 or not 0<=alpha_d<1 or min(kp,ki,kd)<0:
            raise ValueError("invalid PID gains or filter")
        self.maximum=float(maximum);self.integral=np.zeros(n);self.delta_p=np.zeros(n);self.cost_d=np.zeros(n)
        self.history=deque([np.zeros(n)],maxlen=int(delay));self.multipliers=np.zeros(n)
    def update(self,cost):
        c=np.asarray(cost,np.float64)
        if c.shape!=self.limits.shape or not np.isfinite(c).all() or (c<0).any():
            raise ValueError("invalid episode cost")
        delta=c-self.limits
        self.integral=np.maximum(0,self.integral+self.ki*delta)
        self.delta_p=self.alpha_p*self.delta_p+(1-self.alpha_p)*delta
        self.cost_d=self.alpha_d*self.cost_d+(1-self.alpha_d)*c
        derivative=np.maximum(0,self.cost_d-self.history[0])
        self.multipliers=np.clip(np.maximum(0,self.kp*self.delta_p+self.integral+self.kd*derivative),0,self.maximum)
        self.history.append(self.cost_d.copy())
        return dict(error=delta.tolist(),proportional=self.delta_p.tolist(),integral=self.integral.tolist(),
                    derivative=derivative.tolist(),multipliers=self.multipliers.tolist())


class EGPOCostReplayBuffer(CostReplayBuffer):
    """EGPO replay: three driving costs plus takeover-start cost."""
    def __init__(self, *args, cost_dim: int = 4, **kwargs):
        super().__init__(*args, cost_dim=cost_dim, **kwargs)


class EGPOCostAwareSAC(CostAwareSAC):
    """Four-cost SAC-PID backbone for the EGPO-style adaptation."""
    cost_dim = 4
