"""Gymnasium facade over the real project MetaDrive state-v4 interface.

Used by all SOTA-R1 continuous-control algorithms. No rule controller or
privileged teacher in the raw environment. The finite training segment is
explicitly truncated at its exact world-step budget.
"""
from __future__ import annotations
import gymnasium as gym
import numpy as np

COST_NAMES=("collision","offroad","near_conflict")


def reward_cost(info,seen_collision,seen_offroad):
    progress=float(info["progress"])
    risk=info["risk"]
    front=float(risk["front_risk"]);rear=float(risk["rear_risk"])
    ttc=risk.get("ttc_s")
    if not np.isfinite([progress,front,rear]).all() or (ttc is not None and not np.isfinite(ttc)):
        raise ValueError("nonfinite simulator signal")
    c=bool(info["collision"]);o=bool(info["out_of_road"])
    first_c=float(c and not seen_collision);first_o=float(o and not seen_offroad)
    success=bool(info["success"]) and not c and not o
    near=max(front,rear)>=.68 or (ttc is not None and ttc<=1.8)
    return float(10*progress+2*success-2*first_c-2*first_o-.002),np.array([first_c,first_o,float(near)/800],np.float64)


class SotaGymEnv(gym.Env):
    metadata={"render_modes":[]}

    def __init__(self,config,seeds,budget,backend_factory=None):
        super().__init__()
        if config.backend!="metadrive" or config.observation!="state" or config.state_schema_version!=4 or config.neighbors!=6 or config.num_agents!=1 or config.dataset or config.safety_supervisor or config.route_assist:
            raise ValueError("raw procedural MetaDrive state-v4 required")
        if not seeds or len(set(seeds))!=len(seeds) or not all(61000<=s<=63999 for s in seeds) or budget<=0:
            raise ValueError("invalid training seed pool or budget")
        if backend_factory is None:
            from src.multi_agent.marl_env import make_parallel_env
            backend_factory=make_parallel_env
        self.env=backend_factory(config)
        self.observation_space=gym.spaces.Box(-5.,5.,shape=(62,),dtype=np.float32)
        self.action_space=gym.spaces.Box(-1.,1.,shape=(2,),dtype=np.float32)
        self.seeds=tuple(seeds);self.budget=budget;self.world_steps=0;self.cursor=0
        self.episodes=[];self.done=True;self.reset_count=0

    def _state(self,obs):
        a=np.asarray(obs["agent0"],dtype=np.float32)
        if not self.observation_space.contains(a):
            raise ValueError("invalid state-v4 observation")
        return a

    def reset(self,*,seed=None,options=None):
        super().reset(seed=seed)
        if options:raise ValueError("reset options unsupported")
        if not self.done:raise RuntimeError("unfinished episode reset")
        self.current_seed=self.seeds[self.cursor%len(self.seeds)]
        self.cursor+=1;self.reset_count+=1
        obs,info=self.env.reset(seed=self.current_seed)
        if info["agent0"]["backend"]!="metadrive" or info["agent0"]["scenario_seed"]!=self.current_seed:
            raise RuntimeError("not the requested real simulator scenario")
        self.done=False;self.steps=0;self.collision=self.offroad=self.success=False
        self.cost=np.zeros(3,np.float64);self.return_sum=0.
        return self._state(obs),{"scenario_seed":self.current_seed}

    def step(self,action):
        if self.done or self.world_steps>=self.budget:
            raise RuntimeError("step after episode/segment end")
        a=np.asarray(action,np.float32)
        if not self.action_space.contains(a):
            raise ValueError("invalid action")
        obs,_,terms,truncs,infos=self.env.step({"agent0":a})
        i=infos["agent0"]
        if i["backend"]!="metadrive" or i["scenario_seed"]!=self.current_seed or i["safety_intervention"] or i["route_assist_intervention"] or not np.allclose(i["applied_action"],a,atol=1e-7,rtol=0):
            raise RuntimeError("raw action/backend identity violation")
        reward,cost=reward_cost(i,self.collision,self.offroad)
        self.cost+=cost;self.return_sum+=reward
        self.collision|=bool(i["collision"]);self.offroad|=bool(i["out_of_road"])
        terminated=bool(terms["agent0"])
        natural_truncation=bool(truncs["agent0"]) and not terminated
        self.success|=bool(i["success"]) and terminated
        self.steps+=1;self.world_steps+=1
        limit=self.world_steps==self.budget and not (terminated or natural_truncation)
        truncated=natural_truncation or limit
        self.done=terminated or truncated
        if self.done:
            self.episodes.append(dict(seed=self.current_seed,steps=self.steps,
                success=self.success and not self.collision and not self.offroad,
                collision=self.collision,out_of_road=self.offroad,truncated=truncated,
                budget_truncated=limit,route_completion=float(i["route_completion"]),
                reward=self.return_sum,costs=self.cost.tolist()))
        return self._state(obs),reward,terminated,truncated,{"scenario_seed":self.current_seed,"costs":cost.tolist(),"budget_truncated":limit}

    def close(self):
        self.env.close()
