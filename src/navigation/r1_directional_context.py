"""Policy-visible directional context proxies for R1 GPL diagnostics.

These features distinguish approaching traffic ahead from traffic approaching
from behind. They are approximate observation-derived context, NOT the
simulator's authoritative TrafficRisk and NOT a safety controller.
"""
from __future__ import annotations

import numpy as np
import torch

VEHICLE_GAP_OFFSET_M = 4.5
LATERAL_OVERLAP_HALF_WIDTH_M = 2.1
LATERAL_HORIZON_S = 2.0
MAX_RANGE_M = 100.0
MAX_TTC_S = 10.0
MAX_CLOSING_SPEED_MPS = 30.0


def _numpy_inputs(state):
    x = np.asarray(state, dtype=np.float32)
    if x.ndim == 1:
        x = x[None, :]
    if x.ndim != 2 or x.shape[1] < 27 or (x.shape[1] - 20) % 7:
        raise ValueError("directional context expects state[B,20+7*N]")
    if not np.isfinite(x).all():
        raise ValueError("directional context state must be finite")
    return x


def directional_context_proxy_numpy(state):
    """Return a policy-visible front/rear closing proxy and 10 normalized features."""
    x = _numpy_inputs(state)
    n = (x.shape[1] - 20) // 7
    neighbours = x[:, 20:].reshape(len(x), n, 7)
    present = neighbours[..., 6] > 0.5

    # state[1:3] is sin/cos(ego_yaw - road_heading). Convert ego-frame
    # relative position/velocity into road-tangent and road-lateral axes.
    err_s, err_c = x[:, 1:2], x[:, 2:3]
    dx, dy = neighbours[..., 0] * 60.0, neighbours[..., 1] * 20.0
    dvx, dvy = neighbours[..., 2] * 30.0, neighbours[..., 3] * 30.0
    longitudinal = dx * err_c - dy * err_s
    lateral = dx * err_s + dy * err_c
    relative_longitudinal_speed = dvx * err_c - dvy * err_s
    relative_lateral_speed = dvx * err_s + dvy * err_c

    future_lateral = lateral + relative_lateral_speed * LATERAL_HORIZON_S
    overlap = (
        (np.minimum(lateral, future_lateral) <= LATERAL_OVERLAP_HALF_WIDTH_M)
        & (np.maximum(lateral, future_lateral) >= -LATERAL_OVERLAP_HALF_WIDTH_M)
    )
    front = present & (longitudinal > 0.0) & overlap
    rear = present & (longitudinal < 0.0) & overlap
    front_closing = front & (relative_longitudinal_speed < -1e-6)
    rear_closing = rear & (relative_longitudinal_speed > 1e-6)

    gap = np.maximum(np.abs(longitudinal) - VEHICLE_GAP_OFFSET_M, 0.0)
    front_speed = np.maximum(-relative_longitudinal_speed, 0.0)
    rear_speed = np.maximum(relative_longitudinal_speed, 0.0)
    front_ttc = np.where(front_closing, gap / np.maximum(front_speed, 1e-6), MAX_TTC_S)
    rear_ttc = np.where(rear_closing, gap / np.maximum(rear_speed, 1e-6), MAX_TTC_S)

    inf = np.full((len(x),), np.inf, dtype=np.float32)
    min_front_gap = np.min(np.where(front, gap, inf), axis=1)
    min_rear_gap = np.min(np.where(rear, gap, inf), axis=1)
    min_front_ttc = np.min(front_ttc, axis=1)
    min_rear_ttc = np.min(rear_ttc, axis=1)
    max_front_closing = np.max(np.where(front_closing, front_speed, 0.0), axis=1)
    max_rear_closing = np.max(np.where(rear_closing, rear_speed, 0.0), axis=1)

    min_front_gap = np.where(np.isfinite(min_front_gap), min_front_gap, MAX_RANGE_M)
    min_rear_gap = np.where(np.isfinite(min_rear_gap), min_rear_gap, MAX_RANGE_M)
    features = np.stack([
        front.any(axis=1).astype(np.float32),
        rear.any(axis=1).astype(np.float32),
        front_closing.sum(axis=1).astype(np.float32) / n,
        rear_closing.sum(axis=1).astype(np.float32) / n,
        np.clip(min_front_gap / MAX_RANGE_M, 0.0, 1.0),
        np.clip(min_rear_gap / MAX_RANGE_M, 0.0, 1.0),
        np.clip(min_front_ttc / MAX_TTC_S, 0.0, 1.0),
        np.clip(min_rear_ttc / MAX_TTC_S, 0.0, 1.0),
        np.clip(max_front_closing / MAX_CLOSING_SPEED_MPS, 0.0, 1.0),
        np.clip(max_rear_closing / MAX_CLOSING_SPEED_MPS, 0.0, 1.0),
    ], axis=1).astype(np.float32)
    return {
        "features": features,
        "front_closing": front_closing.any(axis=1),
        "rear_closing": rear_closing.any(axis=1),
        "front_presence": front.any(axis=1),
        "rear_presence": rear.any(axis=1),
    }



def directional_context_features_numpy(state):
    """Return only the normalized feature matrix from the directional proxy."""
    return directional_context_proxy_numpy(state)["features"]


def directional_context_features_torch(state):
    """Torch equivalent of directional_context_proxy_numpy for model input."""
    if state.ndim != 2 or state.shape[1] < 27 or (state.shape[1] - 20) % 7:
        raise ValueError("directional context expects state[B,20+7*N]")
    if not torch.isfinite(state).all():
        raise ValueError("directional context state must be finite")
    x = state.float()
    n = (x.shape[1] - 20) // 7
    neighbours = x[:, 20:].reshape(len(x), n, 7)
    present = neighbours[..., 6] > 0.5
    err_s, err_c = x[:, 1:2], x[:, 2:3]
    dx, dy = neighbours[..., 0] * 60.0, neighbours[..., 1] * 20.0
    dvx, dvy = neighbours[..., 2] * 30.0, neighbours[..., 3] * 30.0
    longitudinal = dx * err_c - dy * err_s
    lateral = dx * err_s + dy * err_c
    rel_long = dvx * err_c - dvy * err_s
    rel_lat = dvx * err_s + dvy * err_c
    future_lateral = lateral + rel_lat * LATERAL_HORIZON_S
    overlap = (
        (torch.minimum(lateral, future_lateral) <= LATERAL_OVERLAP_HALF_WIDTH_M)
        & (torch.maximum(lateral, future_lateral) >= -LATERAL_OVERLAP_HALF_WIDTH_M)
    )
    front = present & (longitudinal > 0.0) & overlap
    rear = present & (longitudinal < 0.0) & overlap
    front_closing = front & (rel_long < -1e-6)
    rear_closing = rear & (rel_long > 1e-6)
    gap = torch.clamp(torch.abs(longitudinal) - VEHICLE_GAP_OFFSET_M, min=0.0)
    front_speed = torch.clamp(-rel_long, min=0.0)
    rear_speed = torch.clamp(rel_long, min=0.0)
    front_ttc = torch.where(front_closing, gap / front_speed.clamp_min(1e-6), MAX_TTC_S)
    rear_ttc = torch.where(rear_closing, gap / rear_speed.clamp_min(1e-6), MAX_TTC_S)
    inf = torch.full_like(gap, float("inf"))
    min_front_gap = torch.where(front, gap, inf).amin(dim=1)
    min_rear_gap = torch.where(rear, gap, inf).amin(dim=1)
    min_front_ttc = front_ttc.amin(dim=1)
    min_rear_ttc = rear_ttc.amin(dim=1)
    max_front_closing = torch.where(front_closing, front_speed, 0.0).amax(dim=1)
    max_rear_closing = torch.where(rear_closing, rear_speed, 0.0).amax(dim=1)
    min_front_gap = torch.where(torch.isfinite(min_front_gap), min_front_gap, MAX_RANGE_M)
    min_rear_gap = torch.where(torch.isfinite(min_rear_gap), min_rear_gap, MAX_RANGE_M)
    return torch.stack([
        front.any(dim=1).float(),
        rear.any(dim=1).float(),
        front_closing.sum(dim=1).float() / n,
        rear_closing.sum(dim=1).float() / n,
        (min_front_gap / MAX_RANGE_M).clamp(0.0, 1.0),
        (min_rear_gap / MAX_RANGE_M).clamp(0.0, 1.0),
        (min_front_ttc / MAX_TTC_S).clamp(0.0, 1.0),
        (min_rear_ttc / MAX_TTC_S).clamp(0.0, 1.0),
        (max_front_closing / MAX_CLOSING_SPEED_MPS).clamp(0.0, 1.0),
        (max_rear_closing / MAX_CLOSING_SPEED_MPS).clamp(0.0, 1.0),
    ], dim=1)
