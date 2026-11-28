"""R1 temporal traffic-context and separate empty-neighbor authority ablation.

No privileged state or rule controller is available at inference. The temporal
pool is permutation invariant within each frame; it is not an identity tracker.
Historical v4.2 checkpoints and modules retain their original format.
"""
from __future__ import annotations
from collections import deque
from dataclasses import asdict, dataclass
import hashlib
from pathlib import Path

import torch
from torch import nn

from src.perception.scene_encoder import SceneEncoder, route_geometry_sequence
from src.navigation.gated_longitudinal_adapter import (
    GatedLongitudinalConfig, GatedLongitudinalTemporalAdapter,
    GatedFactorizedDrivingAgent, _dataset_fingerprint)
from src.navigation.learned_route_adapter import LearnedRouteAdapterAgent
from src.utils.logger import sha256

FORMAT = "r1_temporal_authority_v1"


@dataclass(frozen=True)
class R1AuthorityConfig(GatedLongitudinalConfig):
    temporal_neighbors: bool = False
    separate_empty_gate: bool = False

    def __post_init__(self):
        super().__post_init__()
        if not (self.use_neighbors and self.presence_gate and self.learned_gate):
            raise ValueError("R1 ablation fixes original GPL configuration")


class TemporalNeighborSceneEncoder(SceneEncoder):
    """Apply masked set attention independently to every observed frame.

    GRU operates on frame-level summaries, not fixed neighbor slots, because
    distance-sorted slots can exchange identities between frames.
    """
    def __init__(self, config):
        super().__init__(config)
        d = config.token_dim
        self.neighbor_gru = nn.GRU(d, d, batch_first=True)

    def forward(self, state_history):
        self._validate(state_history)
        history = state_history.float()
        b,t,_ = history.shape
        d = self.config.token_dim
        ego_frames = self.ego_encoder(history[..., :12])
        route = torch.cat((history[...,12:20],route_geometry_sequence(history)),dim=-1)
        _, route_hidden = self.route_gru(self.route_frame_encoder(route))
        neighbors = history[...,20:].reshape(b*t,self.config.neighbors,7)
        visible = neighbors[...,6] > .5
        tokens = self.neighbor_encoder(neighbors)
        keys = torch.cat((tokens,self.null_neighbor.expand(b*t,-1,-1)),dim=1)
        padding = torch.cat((~visible,torch.zeros(b*t,1,dtype=torch.bool,device=history.device)),dim=1)
        pooled,attention = self.neighbor_attention(
            ego_frames.reshape(b*t,1,d),keys,keys,key_padding_mask=padding,
            need_weights=True,average_attn_weights=True)
        _, hidden = self.neighbor_gru(pooled.reshape(b,t,d))
        features = torch.cat((ego_frames[:,-1],route_hidden[-1],hidden[-1]),dim=-1)
        return features,attention.reshape(b,t,self.config.neighbors+1)[:,-1]


class R1TemporalAuthorityAdapter(GatedLongitudinalTemporalAdapter):
    def __init__(self, config: R1AuthorityConfig):
        # The original initialization is identical in all arms. Reuse original
        # shared encoder weights even when adding the temporal GRU.
        super().__init__(config)
        if config.temporal_neighbors:
            old=self.scene_encoder
            new=TemporalNeighborSceneEncoder(old.config)
            missing,unexpected=new.load_state_dict(old.state_dict(),strict=False)
            if unexpected or any(not k.startswith("neighbor_gru.") for k in missing):
                raise RuntimeError("shared encoder initialization mismatch")
            self.scene_encoder=new
        if config.separate_empty_gate:
            self.empty_gate_head=nn.Linear(config.hidden_size//2,1)
            self.empty_gate_head.load_state_dict(self.gate_head.state_dict())

    def forward(self,state_history,lateral_action):
        if not self.config.separate_empty_gate:
            return super().forward(state_history,lateral_action)
        if state_history.ndim!=3 or state_history.shape[-1]!=self.config.state_dim:
            raise ValueError("expected history[B,T,D]")
        if lateral_action.shape!=(state_history.shape[0],2):
            raise ValueError("expected action[B,2]")
        scene,attention=self.scene_encoder(state_history)
        features=self.fusion(torch.cat((scene,self.action_encoder(lateral_action.float())),dim=-1))
        delta=torch.tanh(self.residual_head(features)).squeeze(-1)*self.config.max_longitudinal_correction
        present=self._presence(state_history)
        traffic_logit=self.gate_head(features).squeeze(-1)
        empty_logit=self.empty_gate_head(features).squeeze(-1)
        # Both gates receive the same intervention BCE target, on disjoint
        # observations. Empty scenes are no longer structurally forced to zero.
        logit=torch.where(present>.5,traffic_logit,empty_logit)
        authority=torch.sigmoid(logit)
        effective=delta*authority
        action=torch.stack((lateral_action[:,0],(lateral_action[:,1]+effective).clamp(-1,1)),dim=-1)
        return action,delta,effective,authority,authority,logit,present,attention


def save_r1_adapter(path,model,base_model,lateral_adapter,training,dataset):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    payload={"format":FORMAT,"config":asdict(model.config),
        "state_dict":{k:v.detach().cpu() for k,v in model.state_dict().items()},
        "base_model_sha256":sha256(base_model),"lateral_adapter_sha256":sha256(lateral_adapter),
        "training":training,"dataset_sha256":_dataset_fingerprint(dataset)}
    torch.save(payload,path)
    return {"path":str(path),"sha256":sha256(path),"base_model_sha256":payload["base_model_sha256"],
            "lateral_adapter_sha256":payload["lateral_adapter_sha256"],"dataset_sha256":payload["dataset_sha256"]}


def load_r1_adapter(path,base_model,lateral_adapter,device="cpu"):
    p=torch.load(path,map_location=device,weights_only=True)
    if p.get("format")!=FORMAT or p.get("base_model_sha256")!=sha256(base_model) or p.get("lateral_adapter_sha256")!=sha256(lateral_adapter):
        raise ValueError("R1 adapter format or frozen baseline hash mismatch")
    m=R1TemporalAuthorityAdapter(R1AuthorityConfig(**p["config"])).to(device)
    m.load_state_dict(p["state_dict"],strict=True)
    m.eval()
    return m,p


class R1TemporalDrivingAgent(GatedFactorizedDrivingAgent):
    """Reuse proven reset/predict contracts with a distinct R1 artifact loader."""
    def __init__(self,base,lateral,longitudinal,device="cpu"):
        self.lateral=LearnedRouteAdapterAgent(base,lateral,device=device)
        self.policy=self.lateral.policy
        self.longitudinal,self.longitudinal_payload=load_r1_adapter(longitudinal,base,lateral,device)
        self.device=device
        self.base_fingerprint=self.lateral.base_fingerprint
        self.lateral_fingerprint=sha256(lateral)
        self.longitudinal_fingerprint=sha256(longitudinal)
        self.fingerprint=hashlib.sha256((self.base_fingerprint+":"+self.lateral_fingerprint+":"+self.longitudinal_fingerprint).encode("ascii")).hexdigest()
        self._state_history=deque(maxlen=self.longitudinal.config.history_len)
        self.last_diagnostics={}
