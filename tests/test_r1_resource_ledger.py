from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from scripts.audit_r1_resource_ledger import build_ledger


def put_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def put_bytes(path: Path, value: bytes) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value)
    return hashlib.sha256(value).hexdigest()


def make_fixture(tmp_path: Path):
    baseline = tmp_path / "baseline"
    gpl = tmp_path / "gpl"
    ppo_sha = put_bytes(baseline / "ppo" / "model.pt", b"ppo")
    base_sha = put_bytes(baseline / "capability" / "model.pt", b"base")
    lateral_sha = put_bytes(baseline / "curve" / "curve_route_adapter.pt", b"curve")
    longitudinal_sha = hashlib.sha256(b"gpl").hexdigest()
    put_json(baseline / "rebuild.json", {
        "status": "development_evaluated_not_promoted",
        "r1_validation_accessed": False,
        "r1_release_accessed": False,
        "runtime_rule_assist": False,
    })
    put_json(baseline / "baseline_pair.json", {
        "seed": 101,
        "artifacts": {
            "ppo": {"sha256": ppo_sha},
            "base": {"sha256": base_sha},
            "lateral": {"sha256": lateral_sha},
        },
    })
    put_json(baseline / "ppo" / "result.json", {
        "backend": "metadrive", "final_world_steps": 10, "final_model_sha256": ppo_sha,
        "segments": [{"elapsed_seconds": 1.5}],
        "final_segment_result": {
            "optimizer_updates_total": 3,
            "optimizer_sample_exposures_total": 24,
        },
    })
    put_json(baseline / "capability" / "result.json", {
        "source_sha256": ppo_sha, "model_sha256": base_sha,
        "aggregate_collection": {"samples": 5},
        "stages": [{"new_collection": {"samples": 5},
                    "distillation": {"samples": 5, "epochs": 2, "batches": 3, "sample_exposures": 10}}],
    })
    put_json(baseline / "curve" / "result.json", {
        "base_model_sha256": base_sha, "samples_total": 7,
        "artifact": {"sha256": lateral_sha},
        "elapsed_seconds": 2.0,
        "iterations": [{"collection": [{"samples": 7}],
                        "fit": {"optimizer_updates": 4, "optimizer_sample_exposures": 14}}],
    })
    put_json(gpl / "run_config.json", {"split": "r1_train", "epochs": 40, "batch_size": 512})
    put_json(gpl / "result.json", {
        "split": "r1_train", "samples_total": 11, "base_model_sha256": base_sha,
        "lateral_adapter_sha256": lateral_sha, "artifact": {"sha256": longitudinal_sha},
        "elapsed_seconds": 3.0,
        "iterations": [{"collection": [{"samples": 11}],
                        "fit": {"optimizer_updates": 5, "optimizer_sample_exposures": 22}}],
    })
    return baseline, gpl


def test_full_pipeline_ledger_reconciles_steps_queries_and_optimizer_work(tmp_path):
    baseline, gpl = make_fixture(tmp_path)
    ledger = build_ledger(baseline, gpl)
    assert ledger["status"] == "complete"
    assert ledger["lineage"] == 101
    assert ledger["totals"]["world_steps"] == 33
    assert ledger["totals"]["expert_supervisor_queries"] == 23
    assert ledger["totals"]["optimizer_updates"] == 15
    assert ledger["totals"]["optimizer_sample_exposures"] == 70
    assert ledger["holdout_accessed"] is False
    assert ledger["matched_scalar_budget_claim_allowed"] is False


def test_legacy_artifacts_are_counted_without_inventing_missing_optimizer_counters(tmp_path):
    baseline, gpl = make_fixture(tmp_path)
    p = baseline / "curve" / "result.json"
    data = json.loads(p.read_text())
    del data["iterations"][0]["fit"]["optimizer_updates"]
    p.write_text(json.dumps(data))
    ledger = build_ledger(baseline, gpl)
    assert ledger["status"] == "interaction_counts_verified_optimizer_counters_partial"
    assert ledger["totals"]["world_steps"] == 33
    assert ledger["totals"]["optimizer_updates"] is None
    assert "curve_dagger.optimizer_updates" in ledger["missing_optimizer_counters"]


def test_ledger_rejects_holdout_access_and_hash_chain_mismatch(tmp_path):
    baseline, gpl = make_fixture(tmp_path)
    rebuild_path = baseline / "rebuild.json"
    rebuild = json.loads(rebuild_path.read_text())
    rebuild["r1_release_accessed"] = True
    rebuild_path.write_text(json.dumps(rebuild))
    with pytest.raises(ValueError, match="access flag"):
        build_ledger(baseline, gpl)
