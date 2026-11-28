"""EGPO-style expert takeover adapter for current MetaDrive state-v4.

The original EGPO 0.2.3 Gaussian expert is not used. A frozen R1 C0 teacher
plus the training-only SafetySupervisor supplies risk-triggered interventions.
"""
from __future__ import annotations
import numpy as np
from src.agents.sota_env import SotaGymEnv
R1TemporalDrivingAgent = None
SafetySupervisor = None


class EGPOExpertEnv(SotaGymEnv):
    def __init__(self,config,seeds,budget,base,lateral,c0,backend_factory=None):
        super().__init__(config,seeds,budget,backend_factory=backend_factory)
        teacher_cls=R1TemporalDrivingAgent
        supervisor_cls=SafetySupervisor
        if teacher_cls is None:
            from src.navigation.r1_temporal_authority import R1TemporalDrivingAgent as teacher_cls
        if supervisor_cls is None:
            from src.safety.supervisor import SafetySupervisor as supervisor_cls
        self.teacher=teacher_cls(base,lateral,c0)
        self.supervisor=supervisor_cls(ttc_threshold_s=1.8,risk_threshold=.68)
        self.current_state=None
        self.teacher_calls=0
        self.total_takeovers=0
        self.episode_takeovers=0

    def reset(self,*,seed=None,options=None):
        obs,info=super().reset(seed=seed,options=options)
        self.teacher.reset();self.supervisor.reset()
        self.current_state=obs.copy()
        self.episode_takeovers=0
        return obs,info

    def step(self,action):
        proposal=np.asarray(action,np.float32)
        if self.current_state is None or proposal.shape!=(2,) or not np.isfinite(proposal).all():
            raise ValueError("invalid EGPO proposal or missing state")
        expert=np.asarray(self.teacher.predict(self.current_state,deterministic=True),np.float32)
        snapshot=self.env._last_snapshots["agent0"]
        decision=self.supervisor.decide(expert,snapshot)
        takeover=bool(decision.intervened)
        executed=np.asarray(decision.applied if takeover else proposal,np.float32)
        obs,reward,terminated,truncated,info=super().step(executed)
        self.teacher_calls+=1
        if takeover:
            self.total_takeovers+=1
            self.episode_takeovers+=1
        info.update(dict(takeover=takeover,proposal_action=proposal.tolist(),
            executed_action=executed.tolist(),expert_action=decision.applied.tolist(),
            takeover_cost=float(takeover),takeover_reason=decision.reason))
        self.current_state=obs.copy()
        if terminated or truncated:
            episode=self.episodes[-1]
            episode["takeover_count"]=self.episode_takeovers
            episode["takeover_rate"]=self.episode_takeovers/max(1,episode["steps"])
            episode["takeover_cost"]=float(self.episode_takeovers)
        return obs,reward,terminated,truncated,info
