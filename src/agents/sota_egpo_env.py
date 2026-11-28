"""EGPO-style risk-triggered expert takeover adapter for MetaDrive state-v4.

A shadow supervisor tests the learner proposal. If it would intervene, a
frozen R1 C0 expert action (itself safety-filtered by a separate supervisor)
is executed. One takeover-start incurs one unit of EGPO cost.
"""
from __future__ import annotations
import numpy as np
from src.agents.sota_env import SotaGymEnv

R1TemporalDrivingAgent = None
SafetySupervisor = None


class EGPOExpertEnv(SotaGymEnv):
    def __init__(self, config, seeds, budget, base, lateral, c0, backend_factory=None):
        super().__init__(config, seeds, budget, backend_factory=backend_factory)
        teacher_cls = R1TemporalDrivingAgent
        supervisor_cls = SafetySupervisor
        if teacher_cls is None:
            from src.navigation.r1_temporal_authority import R1TemporalDrivingAgent as teacher_cls
        if supervisor_cls is None:
            from src.safety.supervisor import SafetySupervisor as supervisor_cls
        self.teacher = teacher_cls(base, lateral, c0)
        self.trigger_supervisor = supervisor_cls(ttc_threshold_s=1.8, risk_threshold=.68)
        self.teacher_supervisor = supervisor_cls(ttc_threshold_s=1.8, risk_threshold=.68)
        self.current_state = None
        self.teacher_calls = 0
        self.total_takeovers = 0
        self.total_takeover_starts = 0
        self.total_expert_filter_interventions = 0
        self.episode_takeovers = 0
        self.episode_takeover_starts = 0
        self.episode_expert_filter_interventions = 0
        self._was_takeover = False

    def reset(self, *, seed=None, options=None):
        obs, info = super().reset(seed=seed, options=options)
        self.teacher.reset()
        self.trigger_supervisor.reset()
        self.teacher_supervisor.reset()
        self.current_state = obs.copy()
        self.episode_takeovers = 0
        self.episode_takeover_starts = 0
        self.episode_expert_filter_interventions = 0
        self._was_takeover = False
        return obs, info

    def step(self, action):
        proposal = np.asarray(action, np.float32)
        if self.current_state is None or proposal.shape != (2,) or not np.isfinite(proposal).all():
            raise ValueError("invalid EGPO proposal or missing state")
        expert = np.asarray(self.teacher.predict(self.current_state, deterministic=True), np.float32)
        if expert.shape != (2,) or not np.isfinite(expert).all():
            raise ValueError("frozen C0 teacher returned an invalid action")
        snapshot = self.env._last_snapshots["agent0"]
        # The trigger must inspect the learner proposal, not the expert action.
        student_decision = self.trigger_supervisor.decide(proposal, snapshot)
        takeover = bool(student_decision.intervened)
        if takeover:
            # Advance the expert filter's state only while its action is
            # actually executed; do not evolve a counterfactual filter state.
            expert_decision = self.teacher_supervisor.decide(expert, snapshot)
            expert_applied = np.asarray(expert_decision.applied, np.float32)
            expert_filter_intervened = bool(expert_decision.intervened)
            expert_filter_reason = expert_decision.reason
        else:
            self.teacher_supervisor.reset()
            expert_applied = expert.copy()
            expert_filter_intervened = False
            expert_filter_reason = "not_executed"
        executed = expert_applied if takeover else proposal
        takeover_start = bool(takeover and not self._was_takeover)
        self._was_takeover = takeover

        obs, reward, terminated, truncated, info = super().step(executed)
        self.teacher_calls += 1
        if takeover:
            self.total_takeovers += 1
            self.episode_takeovers += 1
        if takeover_start:
            self.total_takeover_starts += 1
            self.episode_takeover_starts += 1
        if expert_filter_intervened:
            self.total_expert_filter_interventions += 1
            self.episode_expert_filter_interventions += 1

        takeover_cost = float(takeover_start)
        info["costs"] = np.asarray(info["costs"], np.float32).tolist() + [takeover_cost]
        info.update(dict(
            takeover=takeover,
            takeover_start=takeover_start,
            proposal_action=proposal.tolist(),
            expert_action=expert.tolist(),
            expert_executed_action=expert_applied.tolist(),
            executed_action=executed.tolist(),
            takeover_cost=takeover_cost,
            takeover_reason=student_decision.reason if takeover else "none",
            expert_filter_intervened=expert_filter_intervened,
            expert_filter_reason=expert_filter_reason,
        ))
        self.current_state = obs.copy()
        if terminated or truncated:
            episode = self.episodes[-1]
            episode["costs"] = episode["costs"] + [float(self.episode_takeover_starts)]
            episode["takeover_count"] = self.episode_takeovers
            episode["takeover_rate"] = self.episode_takeovers / max(1, episode["steps"])
            episode["takeover_starts"] = self.episode_takeover_starts
            episode["takeover_cost"] = float(self.episode_takeover_starts)
            episode["expert_filter_interventions"] = self.episode_expert_filter_interventions
        return obs, reward, terminated, truncated, info
