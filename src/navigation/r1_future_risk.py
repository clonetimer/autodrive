"""Explicit future-risk auxiliary prediction on the frozen-lateral GPL family.

No future observations, teacher or privileged geometry are passed to inference.
The control-conditioned variant uses predicted probabilities, never labels.
"""
from __future__ import annotations
from collections import deque
from dataclasses import asdict,dataclass
import hashlib
from pathlib import Path
import numpy as np
import torch
from torch import nn
from src.navigation.gated_longitudinal_adapter import (
    GatedLongitudinalConfig,GatedLongitudinalTemporalAdapter,
    GatedFactorizedDrivingAgent,_dataset_fingerprint)
from src.navigation.learned_route_adapter import LearnedRouteAdapterAgent
from src.utils.logger import sha256

FORMAT="r1_future_risk_v1"
HORIZONS=(10,20)
EVENTS=("collision","offroad","neighbor_proximity")
LABELS=tuple(f"{e}_{h}" for h in HORIZONS for e in EVENTS)


@dataclass(frozen=True)
class FutureRiskConfig(GatedLongitudinalConfig):
    condition_control: bool=False

    def __post_init__(self):
        super().__post_init__()
        if not (self.use_neighbors and self.presence_gate and self.learned_gate):
            raise ValueError("keep the original GPL gate/neighbor configuration")


class FutureRiskAdapter(GatedLongitudinalTemporalAdapter):
    def __init__(self,config):
        super().__init__(config)
        d=config.hidden_size//2
        self.risk_head=nn.Linear(d,len(LABELS))
        nn.init.zeros_(self.risk_head.weight)
        nn.init.constant_(self.risk_head.bias,-2.)
        if config.condition_control:
            self.risk_to_control=nn.Linear(len(LABELS),d,bias=False)
            nn.init.zeros_(self.risk_to_control.weight)

    def predict_with_risk(self,history,lateral):
        if history.ndim!=3 or history.shape[-1]!=self.config.state_dim or lateral.shape!=(len(history),2):
            raise ValueError("history[B,T,D], lateral[B,2] required")
        scene,attention=self.scene_encoder(history)
        feature=self.fusion(torch.cat((scene,self.action_encoder(lateral.float())),dim=-1))
        logits=self.risk_head(feature)
        if self.config.condition_control:
            # Stop control gradients at the prediction head so it is trained by
            # its own explicit forecast labels, not by disguised action targets.
            feature=feature+self.risk_to_control(logits.sigmoid().detach())
        raw=self.residual_head(feature).squeeze(-1).tanh()*self.config.max_longitudinal_correction
        logit=self.gate_head(feature).squeeze(-1)
        probability=logit.sigmoid()
        presence=self._presence(history)
        authority=presence*probability
        effective=raw*authority
        action=torch.stack((lateral[:,0],(lateral[:,1]+effective).clamp(-1,1)),dim=-1)
        return (action,raw,effective,authority,probability,logit,presence,attention),logits

    def forward(self,history,lateral):
        return self.predict_with_risk(history,lateral)[0]

    @torch.no_grad()
    def adapt(self,state_history,lateral_action,device="cpu"):
        history=np.asarray(state_history,np.float32)
        base=np.asarray(lateral_action,np.float32)
        if history.ndim==1:history=history[None]
        if history.ndim!=2 or history.shape[1]!=self.config.state_dim or not 1<=len(history)<=self.config.history_len or base.shape!=(2,):
            raise ValueError("invalid policy input")
        if not np.isfinite(history).all() or not np.isfinite(base).all():
            raise ValueError("nonfinite policy input")
        n=len(history)
        if n<self.config.history_len:
            history=np.concatenate((np.repeat(history[:1],self.config.history_len-n,axis=0),history),axis=0)
        out,logits=self.predict_with_risk(torch.as_tensor(history[None],device=device),torch.as_tensor(base[None],device=device))
        action,raw,eff,auth,prob,_,present,attention=out
        a=action[0].cpu().numpy().astype(np.float32)
        if a[0]!=base[0] or not np.isfinite(a).all():
            raise RuntimeError("invalid output or changed frozen steering")
        risks=logits[0].sigmoid().cpu().numpy()
        diag={"learned_adapter_longitudinal_correction":abs(float(eff[0])),
            "learned_adapter_raw_longitudinal_correction":abs(float(raw[0])),
            "learned_adapter_longitudinal_authority":float(auth[0]),
            "learned_adapter_gate_probability":float(prob[0]),
            "learned_adapter_neighbor_presence":float(present[0]),
            "learned_adapter_base_longitudinal":float(base[1]),
            "learned_adapter_applied_longitudinal":float(a[1]),
            "learned_adapter_history_frames":float(n),
            "learned_adapter_visible_neighbors":float((history[-1,20:].reshape(-1,7)[:,6]>.5).sum()),
            "learned_adapter_neighbor_attention_mass":float(attention[0,:-1].sum().clamp(0,1)),
            "learned_adapter_risk_probability":float(max(risks[3],risks[4]))}
        diag.update({f"r1_future_{k}":float(p) for k,p in zip(LABELS,risks)})
        return a,diag


def save_future(path,model,base,lateral,training,dataset):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    payload=dict(format=FORMAT,config=asdict(model.config),labels=list(LABELS),
        state_dict={k:v.detach().cpu() for k,v in model.state_dict().items()},
        base_model_sha256=sha256(base),lateral_adapter_sha256=sha256(lateral),
        dataset_sha256=_dataset_fingerprint(dataset),training=training)
    torch.save(payload,path)
    return {k:payload[k] for k in ("base_model_sha256","lateral_adapter_sha256","dataset_sha256")}|{"sha256":sha256(path),"path":str(path)}


def load_future(path,base,lateral,device="cpu"):
    p=torch.load(path,map_location=device,weights_only=True)
    if p.get("format")!=FORMAT or p.get("labels")!=list(LABELS) or p.get("base_model_sha256")!=sha256(base) or p.get("lateral_adapter_sha256")!=sha256(lateral):
        raise ValueError("future risk model or frozen baseline hash mismatch")
    model=FutureRiskAdapter(FutureRiskConfig(**p["config"])).to(device)
    model.load_state_dict(p["state_dict"],strict=True);model.eval()
    return model,p


class FutureRiskAgent(GatedFactorizedDrivingAgent):
    def __init__(self,base,lateral,checkpoint,device="cpu"):
        self.lateral=LearnedRouteAdapterAgent(base,lateral,device=device)
        self.policy=self.lateral.policy
        self.longitudinal,self.longitudinal_payload=load_future(checkpoint,base,lateral,device)
        self.device=device
        self.base_fingerprint=self.lateral.base_fingerprint
        self.lateral_fingerprint=sha256(lateral)
        self.longitudinal_fingerprint=sha256(checkpoint)
        self.fingerprint=hashlib.sha256((self.base_fingerprint+":"+self.lateral_fingerprint+":"+self.longitudinal_fingerprint).encode("ascii")).hexdigest()
        self._state_history=deque(maxlen=self.longitudinal.config.history_len)
        self.last_diagnostics={}
