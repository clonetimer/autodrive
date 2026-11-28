"""Full-action imitation student. Teacher and rule logic are absent at inference."""
from __future__ import annotations
import numpy as np
import torch
from torch import nn

FORMAT="sota_r1_full_action_imitation_v1"


class ImitationActor(nn.Module):
    def __init__(self):
        super().__init__()
        self.net=nn.Sequential(nn.Linear(62,128),nn.ReLU(),nn.Linear(128,128),nn.ReLU(),nn.Linear(128,2))

    def forward(self,state):
        if state.ndim!=2 or state.shape[1]!=62:
            raise ValueError("state-v4 [N,62] required")
        return self.net(state.float()).tanh()

    @torch.no_grad()
    def predict(self,state,deterministic=True):
        x=np.asarray(state,np.float32)
        if x.shape!=(62,) or not np.isfinite(x).all():
            raise ValueError("invalid state-v4 observation")
        u=self(torch.as_tensor(x[None]))[0].numpy()
        if u.shape!=(2,) or not np.isfinite(u).all():
            raise ValueError("invalid learned action")
        return u.astype(np.float32)


def fit_actor(model,state,target,indices,seed,epochs=40):
    state=np.asarray(state,np.float32);target=np.asarray(target,np.float32)
    indices=np.asarray(indices,np.int64)
    if state.ndim!=2 or state.shape[1]!=62 or target.shape!=(len(state),2) or not len(indices):
        raise ValueError("invalid full-action dataset")
    if not np.isfinite(state).all() or not np.isfinite(target).all() or (np.abs(target)>1.000001).any():
        raise ValueError("nonfinite or unbounded dataset")
    rng=np.random.default_rng(seed)
    before={k:v.detach().clone() for k,v in model.state_dict().items()}
    opt=torch.optim.AdamW(model.parameters(),lr=3e-4,weight_decay=1e-4)
    def metrics(idx):
        if not len(idx):return None
        model.eval()
        squares=np.zeros(2,np.float64);absolute=np.zeros(2,np.float64)
        with torch.no_grad():
            for start in range(0,len(idx),512):
                i=idx[start:start+512]
                diff=model(torch.as_tensor(state[i])).numpy()-target[i]
                squares+=(diff.astype(np.float64)**2).sum(0)
                absolute+=np.abs(diff.astype(np.float64)).sum(0)
        return dict(samples=len(idx),mse=float(squares.sum()/(2*len(idx))),
            steering_mae=float(absolute[0]/len(idx)),longitudinal_mae=float(absolute[1]/len(idx)))
    initial=metrics(indices);updates=0
    model.train()
    for _ in range(epochs):
        order=rng.permutation(indices)
        for start in range(0,len(order),512):
            i=order[start:start+512]
            loss=(model(torch.as_tensor(state[i]))-torch.as_tensor(target[i])).square().mean()
            if not torch.isfinite(loss):raise FloatingPointError("nonfinite imitation loss")
            opt.zero_grad(set_to_none=True);loss.backward()
            norm=nn.utils.clip_grad_norm_(model.parameters(),2.)
            if not torch.isfinite(norm):raise FloatingPointError("nonfinite imitation gradient")
            opt.step();updates+=1
    final=metrics(indices)
    change=sum(float((v-before[k]).abs().sum()) for k,v in model.state_dict().items())
    if change<=0 or updates<=0:raise RuntimeError("student did not update")
    return dict(initial=initial,final=final,updates=updates,actor_change_l1=change,epochs=epochs),metrics


def save_actor(path,model,lineage,method,round_index,teacher_hashes,data_digest):
    torch.save(dict(format=FORMAT,lineage=lineage,method=method,round=round_index,
        teacher_hashes=list(teacher_hashes),data_sha256=data_digest,
        state_dict={k:v.detach().cpu() for k,v in model.state_dict().items()}),path)


def load_actor(path,lineage,method,teacher_hashes,expected_round=None):
    p=torch.load(path,map_location="cpu",weights_only=True)
    if p.get("format")!=FORMAT or p.get("lineage")!=lineage or p.get("method")!=method or p.get("teacher_hashes")!=list(teacher_hashes):
        raise ValueError("student identity mismatch")
    if expected_round is not None and p.get("round")!=expected_round:
        raise ValueError("student round mismatch")
    m=ImitationActor();m.load_state_dict(p["state_dict"],strict=True);m.eval()
    return m,p
