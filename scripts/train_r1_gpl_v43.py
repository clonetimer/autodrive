"""Train targeted v4.3 GPL variants on the frozen mixed-300 DAgger collections.

Variants: directional_gate, brake_tail, combined, continuation_control. PPO and curve checkpoints remain
frozen. This script performs no MetaDrive rollout and no new teacher query.
"""
from __future__ import annotations
import argparse
from collections import defaultdict
import json
from pathlib import Path
import time

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

try:
    import _bootstrap
except ModuleNotFoundError:
    from scripts import _bootstrap
try:
    from audit_r1_gpl_directional_calibration import (
    MANIFEST, MODEL_PATH, TRAIN_ROOT, file_sha, read_train_arrays,
        history_tensor, evaluate_holdout,
    )
except ModuleNotFoundError:
    from scripts.audit_r1_gpl_directional_calibration import (
        MANIFEST, MODEL_PATH, TRAIN_ROOT, file_sha, read_train_arrays,
        history_tensor, evaluate_holdout,
    )
from src.navigation.gated_longitudinal_adapter import (
    GatedLongitudinalConfig, GatedLongitudinalTemporalAdapter,
    save_gated_longitudinal_adapter,
)
from src.navigation.r1_directional_context import directional_context_proxy_numpy
from src.navigation.r1_directional_gpl import (
    DirectionalGatedLongitudinalTemporalAdapter, save_r1_directional_gpl,
)

VARIANTS = ("directional_gate", "brake_tail", "combined", "continuation_control")
TRAINING_SEEDS = {101: 16400, 202: 17400, 303: 18400}
EPOCHS_PER_ROUND = 40
BATCH_SIZE = 512
LEARNING_RATE = 3e-4
GATE_LOSS_WEIGHT = 0.25
BRAKE_TAIL_WEIGHT = 2.0
BRAKE_TARGET_THRESHOLD = -0.5
BRAKE_SHORTFALL_MARGIN = 0.1


def concat_parts(parts):
    keys = tuple(parts[0])
    if any(tuple(p) != keys for p in parts):
        raise ValueError("DAgger collection schema mismatch")
    return {k: np.concatenate([p[k] for p in parts]) for k in keys}


def read_cumulative_rounds(train_dir: Path):
    receipt, all_arrays, _, fingerprint = read_train_arrays(train_dir)
    cumulative = []
    cumulative_parts = []
    for iteration, round_receipt in enumerate(receipt["rounds"]):
        counters = defaultdict(int)
        for item in round_receipt["collection"]:
            stage = item["spec"]["name"]
            index = counters[stage]
            counters[stage] += 1
            path = train_dir / TRAIN_ROOT / f"iteration_{iteration}" / f"{stage}_{index:03d}.npz"
            raw = path.read_bytes()
            if file_sha(raw) != item["data_sha256"]:
                raise ValueError(f"training NPZ digest mismatch: {path}")
            with np.load(path, allow_pickle=False) as saved:
                cumulative_parts.append({k: saved[k].copy() for k in saved.files})
        cumulative.append(concat_parts(cumulative_parts))
    if len(cumulative) != 3 or len(cumulative[-1]["state"]) != len(all_arrays["state"]):
        raise ValueError("cumulative round roster does not match final training receipt")
    return receipt, cumulative, all_arrays, fingerprint


def split_indices(seeds):
    unique = np.unique(seeds)
    if len(unique) < 2:
        raise ValueError("Need at least two scenario seeds")
    hold = set(unique[2::3].tolist() or unique[-1:].tolist())
    valid = np.asarray([i for i, x in enumerate(seeds) if int(x) in hold], dtype=np.int64)
    train = np.asarray([i for i, x in enumerate(seeds) if int(x) not in hold], dtype=np.int64)
    return train, valid, sorted(hold)


def brake_tail_penalty(predicted_action, teacher_action, intervention, front_closing):
    """Asymmetric loss: penalize under-delivery of registered strong front braking."""
    strong = intervention.bool() & (teacher_action < BRAKE_TARGET_THRESHOLD) & front_closing.bool()
    shortfall = F.relu(predicted_action - teacher_action - BRAKE_SHORTFALL_MARGIN)
    loss = (shortfall.square() * strong.float()).sum() / strong.float().sum().clamp_min(1.0)
    return loss, int(strong.sum().item())


def fit_round(model, arrays, *, seed, variant):
    train_idx, valid_idx, hold = split_indices(arrays["seed"])
    histories = history_tensor(arrays["state"], arrays["seed"], arrays["step"], model.config.history_len)
    state = arrays["state"]
    lateral = arrays["lateral_action"]
    teacher = arrays["teacher_longitudinal"].astype(np.float32)
    severity = arrays["counterfactual_safety_severity"].astype(np.float32)
    intervention = arrays["counterfactual_safety_intervention"].astype(bool)
    front_closing = directional_context_proxy_numpy(state)["front_closing"]
    positives = int(intervention[train_idx].sum())
    negatives = int(len(train_idx) - positives)
    pos_weight = torch.tensor([np.clip(negatives / max(positives, 1), 1.0, 20.0)], dtype=torch.float32)

    optimizer = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE, weight_decay=1e-4)
    rng = np.random.default_rng(seed)
    torch.manual_seed(seed)
    model.train()
    losses = []
    updates = 0
    tail_samples = 0
    for _epoch in range(EPOCHS_PER_ROUND):
        order = rng.permutation(train_idx)
        for start in range(0, len(order), BATCH_SIZE):
            idx = order[start:start+BATCH_SIZE]
            history_t = torch.from_numpy(histories[idx])
            lateral_t = torch.from_numpy(lateral[idx])
            teacher_t = torch.from_numpy(teacher[idx])
            severity_t = torch.from_numpy(severity[idx])
            intervention_t = torch.from_numpy(intervention[idx].astype(np.float32))
            action, raw, effective, authority, gate_probability, gate_logit, presence, _ = model(
                history_t, lateral_t)
            raw_longitudinal = (lateral_t[:, 1] + raw).clamp(-1.0, 1.0)
            weight = 0.35 + 4.0 * severity_t + 2.0 * intervention_t
            raw_imitation = (weight * (raw_longitudinal - teacher_t).square()).mean()
            residual_regularizer = 0.005 * raw.square().mean()
            gated_imitation = (weight * (action[:, 1] - teacher_t).square()).mean()
            gate_loss = F.binary_cross_entropy_with_logits(
                gate_logit, intervention_t, pos_weight=pos_weight)
            loss = raw_imitation + residual_regularizer + gated_imitation + GATE_LOSS_WEIGHT * gate_loss
            if variant in ("brake_tail", "combined"):
                front_t = torch.from_numpy(front_closing[idx])
                tail_loss, count = brake_tail_penalty(
                    action[:, 1], teacher_t, intervention_t, front_t)
                loss = loss + BRAKE_TAIL_WEIGHT * tail_loss
                tail_samples += count
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            optimizer.step()
            losses.append(float(loss.detach()))
            updates += 1
    model.eval()
    return {
        "training_samples": int(len(train_idx)),
        "diagnostic_holdout_samples": int(len(valid_idx)),
        "diagnostic_holdout_seeds": hold,
        "optimizer_updates": updates,
        "sample_exposures": EPOCHS_PER_ROUND * int(len(train_idx)),
        "mean_training_loss": float(np.mean(losses)),
        "strong_front_brake_samples_seen": tail_samples,
        "brake_tail_weight": BRAKE_TAIL_WEIGHT if variant in ("brake_tail", "combined") else 0.0,
    }



def initialize_candidate_from_v42(config, v42_state_dict, variant, seed):
    """Load the exact frozen v4.2 weights before any v4.3 fine-tuning."""
    if variant not in VARIANTS:
        raise ValueError("unknown v4.3 variant")
    torch.manual_seed(int(seed))
    base = GatedLongitudinalTemporalAdapter(config)
    base.load_state_dict(v42_state_dict, strict=True)
    if variant in ("directional_gate", "combined"):
        candidate = DirectionalGatedLongitudinalTemporalAdapter(config)
        candidate.copy_from_v42(base)
        return candidate
    return base


def train(lineage, variant, train_dir, model_dir, output):
    if lineage not in MANIFEST or variant not in VARIANTS:
        raise ValueError("invalid lineage or variant")
    train_dir, model_dir, output = Path(train_dir), Path(model_dir), Path(output)
    receipt, round_arrays, all_arrays, dataset_hash = read_cumulative_rounds(train_dir)
    model_payload_path = model_dir / MODEL_PATH
    model_payload = torch.load(model_payload_path, map_location="cpu", weights_only=False)
    if file_sha(model_payload_path.read_bytes()) != MANIFEST[lineage]["gpl_sha256"]:
        raise ValueError("frozen v4.2 GPL checkpoint hash mismatch")
    if model_payload.get("format") != "gated_longitudinal_temporal_adapter_v42":
        raise ValueError("unexpected frozen v4.2 GPL format")
    if model_payload["dataset_sha256"] != dataset_hash:
        raise ValueError("frozen checkpoint and DAgger dataset fingerprints differ")
    if receipt["final_artifact"]["sha256"] != MANIFEST[lineage]["gpl_sha256"]:
        raise ValueError("training receipt does not identify the frozen GPL checkpoint")
    require_hashes = (file_sha((model_dir / "experiments/r1_validation/models/base.pt").read_bytes()) == MANIFEST[lineage]["base_sha256"] and
                      file_sha((model_dir / "experiments/r1_validation/models/curve.pt").read_bytes()) == MANIFEST[lineage]["lateral_sha256"])
    if not require_hashes:
        raise ValueError("frozen PPO/curve anchor hash mismatch")
    if model_payload["base_model_sha256"] != MANIFEST[lineage]["base_sha256"] or model_payload["lateral_adapter_sha256"] != MANIFEST[lineage]["lateral_sha256"]:
        raise ValueError("frozen GPL anchor provenance mismatch")
    if receipt["final_artifact"]["base_model_sha256"] != MANIFEST[lineage]["base_sha256"] or receipt["final_artifact"]["lateral_adapter_sha256"] != MANIFEST[lineage]["lateral_sha256"]:
        raise ValueError("training receipt anchor provenance mismatch")
    if int(receipt["training_seed"]) != TRAINING_SEEDS[lineage]:
        raise ValueError("original training-seed lineage mismatch")
    config = GatedLongitudinalConfig(**model_payload["config"])
    torch.set_num_threads(1)
    model = initialize_candidate_from_v42(
        config, model_payload["state_dict"], variant, int(receipt["training_seed"]))

    start = time.perf_counter()
    rounds = []
    for iteration, arrays in enumerate(round_arrays):
        rounds.append(fit_round(model, arrays, seed=int(receipt["training_seed"])+iteration, variant=variant))
    elapsed = time.perf_counter() - start
    output.mkdir(parents=True, exist_ok=True)
    training = {
        "algorithm": "r1_gpl_v43_targeted_matched_initialization",
        "variant": variant,
        "lineage": lineage,
        "source_training_seed": int(receipt["training_seed"]),
        "source_dataset_sha256": dataset_hash,
        "rounds": rounds,
        "epochs_per_round": EPOCHS_PER_ROUND,
        "batch_size": BATCH_SIZE,
        "learning_rate": LEARNING_RATE,
        "gate_loss_weight": GATE_LOSS_WEIGHT,
        "brake_tail_weight": BRAKE_TAIL_WEIGHT if variant in ("brake_tail", "combined") else 0.0,
        "brake_target_threshold": BRAKE_TARGET_THRESHOLD,
        "brake_shortfall_margin": BRAKE_SHORTFALL_MARGIN,
        "optimizer_updates": sum(r["optimizer_updates"] for r in rounds),
        "sample_exposures": sum(r["sample_exposures"] for r in rounds),
        "teacher_calls": 0,
        "new_environment_interactions": 0,
        "training_holdout_used_for_gradient": False,
        "validation_accessed": False,
        "release_accessed": False,
        "final_accessed": False,
        "elapsed_seconds": elapsed,
    }
    if variant in ("directional_gate", "combined"):
        artifact = save_r1_directional_gpl(
            output / "longitudinal_v43.pt", model,
            base_model=model_dir / "experiments/r1_validation/models/base.pt",
            lateral_adapter=model_dir / "experiments/r1_validation/models/curve.pt",
            training=training, dataset_sha256=dataset_hash)
    else:
        artifact = save_gated_longitudinal_adapter(
            output / "longitudinal_v43.pt", model,
            base_model=model_dir / "experiments/r1_validation/models/base.pt",
            lateral_adapter=model_dir / "experiments/r1_validation/models/curve.pt",
            training=training, dataset=all_arrays)
    training["artifact"] = artifact
    from audit_r1_gpl_directional_calibration import evaluate_holdout
    holdout = evaluate_holdout(model, all_arrays)
    result = {
        "schema": "r1_gpl_v43_training_result_v1",
        "status": "candidate_trained_not_promoted",
        "lineage": lineage,
        "variant": variant,
        "training": training,
        "diagnostic_holdout": holdout,
        "model_sha256": artifact["sha256"],
        "dataset_sha256": dataset_hash,
        "validation_accessed": False,
        "release_accessed": False,
        "final_accessed": False,
    }
    (output / "result.json").write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps({
        "lineage": lineage, "variant": variant, "model_sha256": artifact["sha256"],
        "optimizer_updates": training["optimizer_updates"],
        "diagnostic_holdout": holdout, "final_accessed": False,
    }, indent=2, allow_nan=False))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lineage", type=int, required=True)
    p.add_argument("--variant", choices=VARIANTS, required=True)
    p.add_argument("--train-dir", type=Path, required=True)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    train(a.lineage, a.variant, a.train_dir, a.model_dir, a.output)


if __name__ == "__main__":
    main()
