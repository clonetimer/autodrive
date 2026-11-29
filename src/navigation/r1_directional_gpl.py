"""R1 v4.3 candidate: directional gate on a frozen PPO + curve stack.

The gate receives ten additional features derived exclusively from the current
62-D policy-visible state. The residual head and steering pass-through retain
the v4.2 contract. This is a candidate artifact format; v4.2 remains incumbent.
"""
from __future__ import annotations

from collections import deque
from dataclasses import asdict
import hashlib
from pathlib import Path
from typing import Any

import numpy as np
import torch
from torch import nn

from src.navigation.gated_longitudinal_adapter import (
    GatedLongitudinalConfig, GatedLongitudinalTemporalAdapter,
)
from src.navigation.learned_route_adapter import LearnedRouteAdapterAgent
from src.navigation.r1_directional_context import directional_context_features_torch
from src.utils.logger import sha256

FORMAT = "r1_directional_gpl_v43"
DIRECTIONAL_FEATURES = 10


class DirectionalGatedLongitudinalTemporalAdapter(GatedLongitudinalTemporalAdapter):
    """v4.2 residual with an explicitly direction-aware authority gate."""

    def __init__(self, config: GatedLongitudinalConfig):
        super().__init__(config)
        old_gate = self.gate_head
        self.gate_head = nn.Linear(old_gate.in_features + DIRECTIONAL_FEATURES, 1)
        nn.init.zeros_(self.gate_head.weight)
        nn.init.zeros_(self.gate_head.bias)
        self.gate_head.weight.data[:, :old_gate.in_features].copy_(old_gate.weight.data)
        self.gate_head.bias.data.copy_(old_gate.bias.data)

    def copy_from_v42(self, source: GatedLongitudinalTemporalAdapter) -> None:
        """Copy every v4.2 parameter; initialize new directional weights to zero."""
        if self.config != source.config:
            raise ValueError("v4.2/v4.3 config mismatch")
        self.scene_encoder.load_state_dict(source.scene_encoder.state_dict(), strict=True)
        self.action_encoder.load_state_dict(source.action_encoder.state_dict(), strict=True)
        self.fusion.load_state_dict(source.fusion.state_dict(), strict=True)
        self.residual_head.load_state_dict(source.residual_head.state_dict(), strict=True)
        with torch.no_grad():
            self.gate_head.weight.zero_()
            self.gate_head.weight[:, :source.gate_head.in_features].copy_(source.gate_head.weight)
            self.gate_head.bias.copy_(source.gate_head.bias)

    def forward(self, state_history: torch.Tensor, lateral_action: torch.Tensor):
        if state_history.ndim != 3 or state_history.shape[-1] != self.config.state_dim:
            raise ValueError("Directional GPL expects state_history[B,T,D]")
        if lateral_action.ndim != 2 or lateral_action.shape != (state_history.shape[0], 2):
            raise ValueError("Directional GPL expects lateral_action[B,2]")
        scene, attention = self.scene_encoder(state_history)
        action_features = self.action_encoder(lateral_action.float())
        features = self.fusion(torch.cat((scene, action_features), dim=-1))
        directional = directional_context_features_torch(state_history[:, -1, :])
        raw_delta = torch.tanh(self.residual_head(features)).squeeze(-1)
        raw_delta = raw_delta * self.config.max_longitudinal_correction
        gate_input = torch.cat((features, directional), dim=-1)
        gate_logit = self.gate_head(gate_input).squeeze(-1)
        learned_probability = torch.sigmoid(gate_logit) if self.config.learned_gate else torch.ones_like(gate_logit)
        presence = self._presence(state_history) if self.config.presence_gate else torch.ones_like(raw_delta)
        authority = learned_probability * presence
        effective_delta = raw_delta * authority
        longitudinal = (lateral_action[:, 1] + effective_delta).clamp(-1.0, 1.0)
        action = torch.stack((lateral_action[:, 0], longitudinal), dim=-1)
        return action, raw_delta, effective_delta, authority, learned_probability, gate_logit, presence, attention


def save_r1_directional_gpl(path: str | Path,
                            model: DirectionalGatedLongitudinalTemporalAdapter, *,
                            base_model: str | Path, lateral_adapter: str | Path,
                            training: dict[str, Any], dataset_sha256: str) -> dict:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "format": FORMAT,
        "config": asdict(model.config),
        "state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
        "base_model_sha256": sha256(base_model),
        "lateral_adapter_sha256": sha256(lateral_adapter),
        "training": training,
        "dataset_sha256": dataset_sha256,
    }
    torch.save(payload, path)
    return {
        "sha256": sha256(path),
        "base_model_sha256": payload["base_model_sha256"],
        "lateral_adapter_sha256": payload["lateral_adapter_sha256"],
        "dataset_sha256": dataset_sha256,
    }


def load_r1_directional_gpl(path: str | Path, *, base_model: str | Path,
                            lateral_adapter: str | Path, device: str = "cpu"):
    payload = torch.load(path, map_location=device, weights_only=False)
    if payload.get("format") != FORMAT:
        raise ValueError("Unsupported R1 directional GPL artifact")
    if payload.get("base_model_sha256") != sha256(base_model):
        raise ValueError("Directional GPL was trained for a different base PPO checkpoint")
    if payload.get("lateral_adapter_sha256") != sha256(lateral_adapter):
        raise ValueError("Directional GPL was trained for a different curve adapter")
    model = DirectionalGatedLongitudinalTemporalAdapter(
        GatedLongitudinalConfig(**payload["config"])).to(device)
    model.load_state_dict(payload["state_dict"], strict=True)
    model.eval()
    return model, payload


class R1DirectionalGPLDrivingAgent:
    """Frozen base + frozen curve adapter + candidate v4.3 GPL."""

    def __init__(self, base_model: str | Path, lateral_adapter: str | Path,
                 longitudinal_adapter: str | Path, device: str = "cpu"):
        self.lateral = LearnedRouteAdapterAgent(base_model, lateral_adapter, device=device)
        self.policy = self.lateral.policy
        self.longitudinal, self.longitudinal_payload = load_r1_directional_gpl(
            longitudinal_adapter, base_model=base_model,
            lateral_adapter=lateral_adapter, device=device)
        self.device = device
        self.base_fingerprint = self.lateral.base_fingerprint
        self.lateral_fingerprint = sha256(lateral_adapter)
        self.longitudinal_fingerprint = sha256(longitudinal_adapter)
        self.fingerprint = hashlib.sha256(
            (self.base_fingerprint + ":" + self.lateral_fingerprint + ":" +
             self.longitudinal_fingerprint).encode("ascii")).hexdigest()
        self._state_history = deque(maxlen=self.longitudinal.config.history_len)
        self.last_diagnostics: dict[str, float] = {}

    def reset(self) -> None:
        self.lateral.reset()
        self._state_history.clear()
        self.last_diagnostics = {}

    @torch.no_grad()
    def predict(self, observation, deterministic: bool = True) -> np.ndarray:
        state = np.asarray(observation, dtype=np.float32)
        base_action = self.lateral.predict(state, deterministic=deterministic)
        self._state_history.append(state.copy())
        history = np.stack(tuple(self._state_history), axis=0)
        history_frames = len(history)
        if history_frames < self.longitudinal.config.history_len:
            pad = np.repeat(history[:1], self.longitudinal.config.history_len-history_frames, axis=0)
            history = np.concatenate((pad, history), axis=0)
        hist_t = torch.as_tensor(history[None], dtype=torch.float32, device=self.device)
        action_t = torch.as_tensor(base_action[None], dtype=torch.float32, device=self.device)
        action, raw, effective, authority, probability, _, presence, attention = self.longitudinal(hist_t, action_t)
        adapted = action[0].detach().cpu().numpy().astype(np.float32, copy=True)
        if adapted[0] != np.float32(base_action[0]):
            raise RuntimeError("v4.3 GPL violated exact steering pass-through")
        directional = directional_context_features_torch(hist_t[:, -1, :])[0].detach().cpu().numpy()
        self.last_diagnostics = {
            **self.lateral.last_diagnostics,
            "learned_adapter_longitudinal_correction": abs(float(effective[0].cpu())),
            "learned_adapter_raw_longitudinal_correction": abs(float(raw[0].cpu())),
            "learned_adapter_longitudinal_authority": float(authority[0].cpu()),
            "learned_adapter_gate_probability": float(probability[0].cpu()),
            "learned_adapter_neighbor_presence": float(presence[0].cpu()),
            "learned_adapter_base_longitudinal": float(base_action[1]),
            "learned_adapter_applied_longitudinal": float(adapted[1]),
            "learned_adapter_history_frames": float(history_frames),
            "learned_adapter_visible_neighbors": float(
                np.sum(state[20:].reshape(self.longitudinal.config.neighbors, 7)[:, 6] > .5)),
            "learned_adapter_neighbor_attention_mass": float(attention[0, :-1].sum().cpu()),
            "r1_directional_front_presence": float(directional[0]),
            "r1_directional_rear_presence": float(directional[1]),
            "r1_directional_front_closing": float(directional[2]),
            "r1_directional_rear_closing": float(directional[3]),
        }
        return adapted

    def act(self, observations: dict[str, object]) -> dict[str, np.ndarray]:
        return {name: self.predict(obs) for name, obs in observations.items()}
