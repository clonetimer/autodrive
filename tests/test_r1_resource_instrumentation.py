from __future__ import annotations

from dataclasses import replace
from math import ceil
from pathlib import Path
import sys

import numpy as np
import torch

from src.agents.trainer import PPOTrainer
from src.navigation.learned_route_adapter import CurveRouteAdapter, CurveRouteAdapterConfig
from src.utils.config import load_config


def test_native_ppo_counts_optimizer_updates_and_preserves_them_on_resume(tmp_path):
    root = Path(__file__).resolve().parents[1]
    cfg = load_config(root / "configs" / "ppo_state.yaml")
    cfg = replace(cfg, total_steps=32, rollout_steps=16, epochs=2, batch_size=8,
                  hidden_size=32, checkpoint_every=16, threads=1, device="cpu")
    first_dir = tmp_path / "first"
    first = PPOTrainer(cfg, first_dir).train()
    assert first["optimizer_counter_complete"] is True
    assert first["optimizer_updates_total"] > 0
    assert first["optimizer_sample_exposures_total"] >= first["optimizer_updates_total"]

    resumed_cfg = replace(cfg, total_steps=64)
    second = PPOTrainer(resumed_cfg, tmp_path / "resumed", resume=first_dir / "model.pt").train()
    assert second["optimizer_counter_complete"] is True
    assert second["optimizer_updates_total"] > first["optimizer_updates_total"]
    assert second["optimizer_updates_this_run"] > 0
    assert second["optimizer_sample_exposures_total"] > first["optimizer_sample_exposures_total"]


def test_curve_dagger_fit_records_actual_optimizer_work():
    scripts = str(Path(__file__).resolve().parents[1] / "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    from scripts.train_curve_route_adapter import _fit

    rng = np.random.default_rng(7)
    n = 12
    arrays = {
        "state": rng.normal(0, .1, size=(n, 62)).astype(np.float32),
        "base_action": rng.uniform(-.3, .3, size=(n, 2)).astype(np.float32),
        "teacher_steering": rng.uniform(-.3, .3, size=n).astype(np.float32),
        "seed": np.repeat([101, 202, 303], 4),
    }
    model = CurveRouteAdapter(CurveRouteAdapterConfig(62, hidden_size=32))
    fit = _fit(model, arrays, epochs=2, lr=3e-4, batch_size=4, seed=7)
    train_samples = fit["train"]["samples"]
    assert fit["optimizer_updates"] == 2 * ceil(train_samples / 4)
    assert fit["optimizer_sample_exposures"] == 2 * train_samples
