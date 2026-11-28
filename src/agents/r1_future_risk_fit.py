"""Censor-aware future labels and matched control/forecast training."""
from __future__ import annotations
import numpy as np
import torch
from torch import nn
from src.navigation.r1_future_risk import HORIZONS,LABELS

AUX_WEIGHT=.25


def targets(arrays):
    """Events on transitions t..t+h-1; proximity on states t+1..t+h.

    A positive observed before the end of an episode is retained. Short
    negative windows are masked, rather than assuming unobserved futures safe.
    The proximity target is a visible-neighbor geometric proxy, not a crash.
    """
    state=np.asarray(arrays["state"])
    seed=np.asarray(arrays["seed"])
    step=np.asarray(arrays["step"])
    collision=np.asarray(arrays["collision"])
    offroad=np.asarray(arrays["out_of_road"])
    n=len(state)
    if state.ndim!=2 or state.shape[1]<27 or (state.shape[1]-20)%7 or n==0 or not np.isfinite(state).all():
        raise ValueError("invalid state")
    if any(a.shape!=(n,) for a in (seed,step,collision,offroad)) or seed.dtype.kind not in "iu" or step.dtype.kind not in "iu":
        raise ValueError("invalid episode keys")
    if not np.isin(collision,[0,1]).all() or not np.isin(offroad,[0,1]).all():
        raise ValueError("invalid event flags")
    if np.any((seed<50000)|(seed>52999)):
        raise ValueError("future labels restricted to R1 training domain")
    neighbor=state[:,20:].reshape(n,-1,7)
    near=((neighbor[:,:,6]>.5)&(np.abs(neighbor[:,:,0]*60)<=8)&(np.abs(neighbor[:,:,1]*20)<=3)).any(axis=1)
    y=np.zeros((n,len(LABELS)),np.float32)
    mask=np.zeros_like(y,dtype=bool)
    for s in np.unique(seed):
        ix=np.flatnonzero(seed==s);ix=ix[np.argsort(step[ix],kind="stable")]
        if not np.array_equal(step[ix],np.arange(len(ix))):
            raise ValueError("incomplete or duplicate episode steps")
        length=len(ix);t=np.arange(length)
        for j,h in enumerate(HORIZONS):
            for k,(flags,offset) in enumerate(((collision,0),(offroad,0),(near,1))):
                cum=np.r_[0,np.cumsum(flags[ix].astype(np.int64))]
                lo=np.minimum(t+offset,length);hi=np.minimum(t+offset+h,length)
                positive=cum[hi]-cum[lo]>0
                y[ix,3*j+k]=positive
                mask[ix,3*j+k]=positive | (t+offset+h<=length)
    return y,mask


def average_precision(y,p):
    positives=int(y.sum())
    if not positives:return None
    order=np.argsort(-p,kind="stable");y=y[order];p=p[order]
    # Aggregate equal-score ties before computing the precision-recall steps.
    ends=np.r_[np.flatnonzero(np.diff(p)!=0),len(p)-1]
    tp=np.cumsum(y)[ends];precision=tp/(ends+1)
    recall=tp/positives
    return float(np.sum(np.diff(np.r_[0.,recall])*precision))


def forecast_metrics(y,mask,p,reference):
    out={}
    for j,name in enumerate(LABELS):
        ok=mask[:,j];a=y[ok,j];q=p[ok,j]
        if not len(a):
            out[name]={"valid":0,"positives":0,"brier":None,"reference_brier":None,"average_precision":None,"prevalence":None}
            continue
        out[name]={"valid":len(a),"positives":int(a.sum()),"prevalence":float(a.mean()),
            "brier":float(np.mean((q-a)**2)),
            "reference_brier":float(np.mean((reference[j]-a)**2)),
            "average_precision":average_precision(a,q)}
    return out


def fit(model,arrays,epochs,seed):
    from train_gated_longitudinal_adapter import _split_indices,_history_tensor
    y,mask=targets(arrays)
    train,valid,hold=_split_indices(arrays["seed"])
    histories=_history_tensor(arrays["state"],arrays["seed"],arrays["step"],model.config.history_len)
    # Same minibatch ordering and original GPL imitation/gate loss as C0.
    opt=torch.optim.AdamW(model.parameters(),lr=3e-4,weight_decay=1e-4)
    rng=np.random.default_rng(seed);torch.manual_seed(seed)
    inter=arrays["counterfactual_safety_intervention"][train].astype(np.float32)
    pos=float(inter.sum())
    pw=torch.tensor(float(np.clip((len(inter)-pos)/max(pos,1),1,20)),dtype=torch.float32)
    model.train()
    for _ in range(epochs):
        perm=rng.permutation(train)
        for start in range(0,len(perm),512):
            i=perm[start:start+512]
            hist=torch.as_tensor(histories[i],dtype=torch.float32)
            lateral=torch.as_tensor(arrays["lateral_action"][i],dtype=torch.float32)
            target=torch.as_tensor(arrays["teacher_longitudinal"][i],dtype=torch.float32)
            severity=torch.as_tensor(arrays["counterfactual_safety_severity"][i],dtype=torch.float32)
            intervention=torch.as_tensor(arrays["counterfactual_safety_intervention"][i].astype(np.float32))
            (pred,raw,eff,auth,prob,gate_logit,presence,_),logits=model.predict_with_risk(hist,lateral)
            raw_long=(lateral[:,1]+raw).clamp(-1,1)
            weight=.35+4*severity.clamp(0,1)+2*intervention
            original=(weight*(raw_long-target).square()).mean()+.005*raw.square().mean()
            original+=.25*(weight*(pred[:,1]-target).square()).mean()
            original+=.25*nn.functional.binary_cross_entropy_with_logits(gate_logit,intervention,pos_weight=pw)
            yy=torch.as_tensor(y[i]);mm=torch.as_tensor(mask[i],dtype=torch.float32)
            bce=nn.functional.binary_cross_entropy_with_logits(logits,yy,reduction="none")
            # Use unweighted proper binary log loss; evaluate prevalence and AP
            # explicitly to expose rare-event/constant-prediction limitations.
            aux=(bce*mm).sum()/mm.sum().clamp_min(1)
            loss=original+AUX_WEIGHT*aux
            if not torch.isfinite(loss):
                raise FloatingPointError("nonfinite loss")
            opt.zero_grad(set_to_none=True);loss.backward()
            norm=nn.utils.clip_grad_norm_(model.parameters(),2.)
            if not torch.isfinite(norm):raise FloatingPointError("nonfinite gradient")
            opt.step()
    model.eval()
    reference=(y[train]*mask[train]).sum(0)/np.maximum(mask[train].sum(0),1)
    def evaluate(idx):
        predictions=[];errors=[];steering_error=0.
        with torch.no_grad():
            for start in range(0,len(idx),512):
                i=idx[start:start+512]
                lateral=torch.as_tensor(arrays["lateral_action"][i],dtype=torch.float32)
                out,logits=model.predict_with_risk(torch.as_tensor(histories[i],dtype=torch.float32),lateral)
                pred=out[0]
                predictions.append(logits.sigmoid().numpy())
                errors.append(pred[:,1].numpy()-arrays["teacher_longitudinal"][i])
                steering_error=max(steering_error,float((pred[:,0]-lateral[:,0]).abs().max()))
        p=np.concatenate(predictions);e=np.concatenate(errors)
        return dict(samples=len(idx),longitudinal_mse=float(np.mean(e**2)),
            steering_passthrough_max_abs_error=steering_error,
            forecast=forecast_metrics(y[idx],mask[idx],p,reference))
    return dict(train=evaluate(train),diagnostic_holdout=evaluate(valid),holdout_seeds=hold,
        reference_prevalence=reference.tolist(),aux_weight=AUX_WEIGHT)
