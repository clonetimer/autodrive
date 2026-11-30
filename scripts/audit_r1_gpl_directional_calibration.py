"""Reproduce GPL direction/gain calibration diagnostics from frozen R1 artifacts.

Reads only:
- the mixed-300 training NPZ files and training receipt;
- longitudinal.pt from each frozen model artifact.

It does NOT open evaluation.json, validation reports, release reports, or final
holdout artifacts. The directional labels below are observation-derived proxies,
not the simulator's authoritative TrafficRisk.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import zipfile

try:
    import _bootstrap
except ModuleNotFoundError:
    from scripts import _bootstrap
import numpy as np
import torch

from src.navigation.gated_longitudinal_adapter import (
    GatedLongitudinalConfig, GatedLongitudinalTemporalAdapter,
    _dataset_fingerprint,
)
from src.navigation.r1_directional_context import directional_context_proxy_numpy

LINEAGES = (101, 202, 303)
MANIFEST = {
    101: {
        "train_artifact_id": 15262998896,
        "train_zip_sha256": "4ed698ccd290fcf8b767a082ad317a5a767e01d28ac4786fbc417ad6b021894b",
        "model_artifact_id": 15264543290,
        "model_zip_sha256": "fd34f4ea3ed516ed4415eaeab5d371c141e905bcf394284fc9752ab5f6cc6e1c",
        "gpl_sha256": "4b1db33b831b4840c9f5ce7e63adc1915da08568b12698de67112aa8e7985422",
        "base_sha256": "850444afba94419a6554ec0a211318f36672f88cc5be5b523c0df8a27666128d",
        "lateral_sha256": "d181eda144b0c0831b6887a5ff2f42f09b0e10bb99acc12805a99282c09b8bf0",
    },
    202: {
        "train_artifact_id": 15263337178,
        "train_zip_sha256": "e396b262c8a61eca68f6b01540613dfe4f9f7fe609eb8a07284b82db12ce09b6",
        "model_artifact_id": 15264418423,
        "model_zip_sha256": "aaf0a861763f8d69c16c7f2e04db0caadae388bfaa15a3184c62816cb7e8c41f",
        "gpl_sha256": "74ebb6157f89f4467745587429e3e4d75351b158108139677274df90accf1555",
        "base_sha256": "300ece1c618faf4807314969454fc729dacd2c30e150e2a4055a74a9542ef6df",
        "lateral_sha256": "6d778c6414efae34fe6442a2bd351a24f7ee4e33721e0e9f994c1058741d7e2f",
    },
    303: {
        "train_artifact_id": 15264585236,
        "train_zip_sha256": "892f830aa9fd16a265104cc7c3e3a46b12a1e92e1fdb1ce4b215127b062b927b",
        "model_artifact_id": 15265070587,
        "model_zip_sha256": "f8338a55a53c0dcf431c7f5eb39d540c72bd1bf78998a2f5c8293988e2dc41af",
        "gpl_sha256": "58862f526b5bf94f034abbe50bc1a383704e30bc19a379ef495fdf43ee4f7c39",
        "base_sha256": "85ea04e7d59678deec597eb7221f53063953d2acb5441b6b19971f57c1081204",
        "lateral_sha256": "e026475886450b3a409646873907c6b9beff9017e50ee44e027711000baa8c35",
    },
}
TRAIN_ROOT = "experiments/r1_scale/train"
MODEL_PATH = "experiments/r1_validation/models/longitudinal.pt"
REQUIRED_KEYS = (
    "state", "lateral_action", "learner_action", "teacher_longitudinal",
    "teacher_longitudinal_correction", "executed_action", "applied_action",
    "reward", "counterfactual_safety_severity", "environment_safety_severity",
    "counterfactual_safety_intervention", "environment_safety_intervention",
    "collision", "out_of_road", "success", "seed", "step",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def file_sha(data: bytes) -> str:
    return sha256(data).hexdigest()


def read_train_arrays(train_dir: Path):
    receipt_path = train_dir / TRAIN_ROOT / "result.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    require(receipt["status"] == "training_complete_not_evaluated", "wrong training receipt")
    require(receipt["mode"] == "mixed" and receipt["budget"] == 300, "wrong training arm")
    require(receipt["validation_accessed"] is False and receipt["release_accessed"] is False,
            "training receipt reports forbidden access")
    require(len(receipt["rounds"]) == 3, "expected three cumulative DAgger rounds")

    parts = []
    npz_hashes = []
    for iteration, round_receipt in enumerate(receipt["rounds"]):
        require(round_receipt["iteration"] == iteration, "iteration order mismatch")
        counters = defaultdict(int)
        collection = round_receipt["collection"]
        require(len(collection) == 40, "expected 10 stages x 4 seed chunks per round")
        for item in collection:
            stage = item["spec"]["name"]
            index = counters[stage]
            counters[stage] += 1
            path = f"{TRAIN_ROOT}/iteration_{iteration}/{stage}_{index:03d}.npz"
            npz_path = train_dir / TRAIN_ROOT / f"iteration_{iteration}" / f"{stage}_{index:03d}.npz"
            raw = npz_path.read_bytes()
            digest = file_sha(raw)
            require(digest == item["data_sha256"], f"NPZ digest mismatch: {path}")
            with np.load(BytesIO(raw), allow_pickle=False) as saved:
                require(tuple(saved.files) == REQUIRED_KEYS, f"NPZ schema mismatch: {path}")
                arrays = {key: saved[key].copy() for key in saved.files}
            require(set(np.unique(arrays["seed"]).tolist()) == set(item["spec"]["seeds"]),
                    f"seed roster mismatch: {path}")
            parts.append(arrays)
            npz_hashes.append(digest)
        require(set(counters) == {x["spec"]["name"] for x in collection},
                "stage chunk counter mismatch")
        require(all(value == 4 for value in counters.values()), "each stage must have four chunks")

    keys = tuple(parts[0])
    require(all(tuple(part) == keys for part in parts), "dataset schema drift")
    arrays = {key: np.concatenate([part[key] for part in parts]) for key in keys}
    require(len(np.unique(arrays["seed"])) == 300, "expected 300 unique training seeds")
    fingerprint = _dataset_fingerprint(arrays)
    final = receipt["final_artifact"]
    require(fingerprint == final["dataset_sha256"], "cumulative dataset fingerprint mismatch")
    return receipt, arrays, npz_hashes, fingerprint


def history_tensor(states, seeds, steps, history_len):
    states = np.asarray(states, dtype=np.float32)
    seeds = np.asarray(seeds)
    steps = np.asarray(steps)
    result = np.empty((len(states), history_len, states.shape[1]), dtype=np.float32)
    for seed in np.unique(seeds):
        idx = np.flatnonzero(seeds == seed)
        order = idx[np.argsort(steps[idx], kind="stable")]
        require(len(np.unique(steps[order])) == len(order), f"duplicate step for seed {seed}")
        for pos, target in enumerate(order):
            source = order[max(0, pos-history_len+1):pos+1]
            missing = history_len-len(source)
            if missing:
                source = np.concatenate((np.repeat(source[:1], missing), source))
            result[target] = states[source]
    return result


def load_model(model_dir: Path, lineage: int):
    raw = (model_dir / MODEL_PATH).read_bytes()
    require(file_sha(raw) == MANIFEST[lineage]["gpl_sha256"], "frozen GPL checkpoint hash mismatch")
    payload = torch.load(BytesIO(raw), map_location="cpu", weights_only=False)
    require(payload["format"] == "gated_longitudinal_temporal_adapter_v42", "wrong GPL format")
    require(payload["base_model_sha256"] == MANIFEST[lineage]["base_sha256"], "base anchor mismatch")
    require(payload["lateral_adapter_sha256"] == MANIFEST[lineage]["lateral_sha256"], "curve anchor mismatch")
    model = GatedLongitudinalTemporalAdapter(GatedLongitudinalConfig(**payload["config"]))
    model.load_state_dict(payload["state_dict"], strict=True)
    model.eval()
    return model, file_sha(raw)


def evaluate_holdout(model, arrays):
    seeds = np.unique(arrays["seed"])
    holdout_seeds = set(seeds[2::3].tolist() or seeds[-1:].tolist())
    holdout = np.isin(arrays["seed"], list(holdout_seeds))
    require(holdout.sum() > 0, "empty diagnostic holdout")
    histories = history_tensor(arrays["state"], arrays["seed"], arrays["step"], model.config.history_len)
    idx = np.flatnonzero(holdout)
    raw_deltas, effective_deltas, gates, predicted, attention = [], [], [], [], []
    torch.set_num_threads(1)
    with torch.no_grad():
        for start in range(0, len(idx), 2048):
            batch = idx[start:start+2048]
            history = torch.from_numpy(histories[batch])
            lateral = torch.from_numpy(arrays["lateral_action"][batch])
            action, raw, effective, authority, gate, _, _, att = model(history, lateral)
            raw_deltas.append(raw.numpy())
            effective_deltas.append(effective.numpy())
            gates.append(gate.numpy())
            predicted.append(action[:, 1].numpy())
            attention.append(att.numpy())
    raw_delta = np.concatenate(raw_deltas)
    effective_delta = np.concatenate(effective_deltas)
    gate = np.concatenate(gates)
    predicted_action = np.concatenate(predicted)
    labels = arrays["counterfactual_safety_intervention"][idx].astype(bool)
    severity = arrays["counterfactual_safety_severity"][idx]
    teacher = arrays["teacher_longitudinal"][idx]
    base_action = arrays["lateral_action"][idx, 1]
    context = directional_context_proxy_numpy(arrays["state"][idx])
    front = context["front_closing"]
    rear = context["rear_closing"]
    rear_only = rear & ~front
    front_only = front & ~rear
    rear_negative = rear_only & ~labels & (severity < 0.1)
    rear_false_positive = rear_negative & (gate > 0.5)
    front_high = front_only & labels & (severity >= 0.1)
    strong_brake = front_high & (teacher < -0.5)
    underdelivery = strong_brake & (predicted_action > teacher + 0.25)
    positive = labels
    negative = ~labels

    def rate(mask):
        return float(mask.mean()) if len(mask) else 0.0

    def mean(values, mask):
        return float(values[mask].mean()) if np.any(mask) else None

    return {
        "holdout_samples": int(len(idx)),
        "holdout_seed_count": int(len(holdout_seeds)),
        "teacher_intervention_rate": rate(labels),
        "gate_brier": float(np.mean((gate-labels.astype(np.float32))**2)),
        "gate_positive_rate_at_0_5": rate(gate > 0.5),
        "gate_false_positive_rate": rate((gate > 0.5) & negative),
        "gate_false_negative_rate": rate((gate <= 0.5) & positive),
        "teacher_positive_gate_miss_count": int(((gate <= 0.5) & positive).sum()),
        "teacher_positive_count": int(positive.sum()),
        "rear_only_low_severity_teacher_negative_count": int(rear_negative.sum()),
        "rear_only_gate_false_positive_count": int(rear_false_positive.sum()),
        "rear_only_gate_false_positive_rate": rate(gate[rear_negative] > 0.5),
        "rear_only_gate_false_positive_mean_probability": mean(gate, rear_false_positive),
        "rear_only_gate_false_positive_mean_applied_minus_base": mean(
            predicted_action-base_action, rear_false_positive),
        "front_only_high_severity_count": int(front_high.sum()),
        "front_only_high_severity_action_mae": mean(np.abs(predicted_action-teacher), front_high),
        "front_only_strong_brake_target_count": int(strong_brake.sum()),
        "front_only_strong_brake_underdelivery_count": int(underdelivery.sum()),
        "front_only_strong_brake_underdelivery_rate": rate(underdelivery[strong_brake]) if strong_brake.any() else 0.0,
        "front_only_strong_brake_target_mean": mean(teacher, strong_brake),
        "front_only_strong_brake_prediction_mean": mean(predicted_action, strong_brake),
        "mean_abs_effective_residual": float(np.mean(np.abs(effective_delta))),
        "mean_gate_probability": float(np.mean(gate)),
        "proxy_definition": "ego/road-frame neighbor position and relative velocity; 2s lateral sweep; 2.1m half-width; 4.5m combined length offset",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-root", type=Path, required=True)
    parser.add_argument("--model-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    lineages = {}
    pooled_counts = defaultdict(int)
    pooled_sums = defaultdict(float)
    for lineage in LINEAGES:
        train_dir = args.train_root / str(lineage)
        model_dir = args.model_root / str(lineage)
        # Actions download-artifact has already verified and extracted each ZIP.
        # Read only the listed training files and the one longitudinal checkpoint.
        train_path = train_dir / TRAIN_ROOT / "result.json"
        model_path = model_dir / MODEL_PATH
        require(train_path.is_file() and model_path.is_file(), f"missing lineage {lineage} inputs")
        receipt, arrays, npz_hashes, fingerprint = read_train_arrays(train_dir)
        require(receipt["final_artifact"]["base_model_sha256"] == MANIFEST[lineage]["base_sha256"], "training base anchor mismatch")
        require(receipt["final_artifact"]["lateral_adapter_sha256"] == MANIFEST[lineage]["lateral_sha256"], "training curve anchor mismatch")
        model, model_hash = load_model(model_dir, lineage)
        require(model_hash == receipt["final_artifact"]["sha256"], "training/model checkpoint mismatch")
        payload = torch.load(BytesIO(model_path.read_bytes()), map_location="cpu", weights_only=False)
        require(payload.get("dataset_sha256") == fingerprint, "checkpoint/training dataset fingerprint mismatch")
        result = evaluate_holdout(model, arrays)
        result.update({
            "lineage": lineage,
            "artifact_manifest": {key: value for key, value in MANIFEST[lineage].items() if key.endswith("_artifact_id") or key.endswith("_zip_sha256")},
            "model_sha256": model_hash,
            "dataset_sha256": fingerprint,
            "npz_count": len(npz_hashes),
            "sample_count": int(len(arrays["state"])),
            "unique_training_seeds": int(len(np.unique(arrays["seed"]))),
            "holdout_accessed": False,
            "validation_outputs_opened": False,
            "release_accessed": False,
            "final_accessed": False,
        })
        lineages[str(lineage)] = result
    output = {
        "schema": "r1_gpl_directional_calibration_audit_v1",
        "lineages": lineages,
        "claim_boundary": "Exploratory diagnostic holdout from the original training data. Directional front/rear categories are policy-visible proxies, not authoritative simulator risk labels or independent validation.",
        "final_accessed": False,
        "validation_outputs_opened": False,
        "release_accessed": False,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(json.dumps(output, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
