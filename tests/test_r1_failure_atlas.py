from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from scripts.build_r1_failure_atlas import (
    CAPABILITY, INTERACTION, OFFSETS, build_failure_atlas,
)


def _put(z, path, value):
    z.writestr(path, json.dumps(value))


def _episode(stage, seed, success, collision=False, offroad=False):
    return {
        "suite_stage": stage, "seed": seed, "success": success,
        "collision": collision, "out_of_road": offroad,
        "route_completion": .4 if not success else .9,
        "avg_speed_mps": 4.0, "lane_abs_error_m": .2,
    }


def _trace(seed, collision=False, offroad=False):
    risk = {
        "front_risk": .99 if collision else .1,
        "rear_risk": .1, "ttc_s": .025 if collision else 1.5,
        "safe_target_mps": 0.0 if collision else 6.0,
    }
    frame = {
        "step": 120, "time": 12.0, "speed": 4.0, "route_completion": .4,
        "lane_offset": -.7 if offroad else .1,
        "collision": collision, "out_of_road": offroad,
        "navigation_command": "left",
        "learned_adapter_base_steering": .2,
        "learned_adapter_applied_steering": .02,
        "learned_adapter_raw_correction": -.18,
        "learned_adapter_steering_correction": .18,
        "learned_adapter_base_longitudinal": .22,
        "learned_adapter_applied_longitudinal": .02 if collision else .1,
        "learned_adapter_raw_longitudinal_correction": -.2 if collision else 0.0,
        "learned_adapter_longitudinal_correction": -.2 if collision else 0.0,
        "learned_adapter_longitudinal_authority": .99 if collision else .1,
        "learned_adapter_gate_probability": .99 if collision else .1,
        "learned_adapter_neighbor_presence": 1.0,
        "learned_adapter_visible_neighbors": 2,
        "learned_adapter_neighbor_attention_mass": .6,
        "risk": risk,
        "crash_vehicle": collision,
    }
    return {
        "seed": seed, "collision": collision, "out_of_road": offroad,
        "truncated": False, "model_sha256": "combined-fingerprint",
        "trace": [dict(frame, step=110, time=11.0), frame],
    }


def make_artifacts(tmp_path: Path):
    candidate_paths, baseline_paths = {}, {}
    candidate_hashes, baseline_hashes = {}, {}
    for lineage in (101, 202, 303):
        base_bytes = f"base-{lineage}".encode()
        lateral_bytes = f"lateral-{lineage}".encode()
        ppo_bytes = f"ppo-{lineage}".encode()
        adapter_bytes = f"gpl-{lineage}".encode()
        base_sha = hashlib.sha256(base_bytes).hexdigest()
        lateral_sha = hashlib.sha256(lateral_bytes).hexdigest()
        ppo_sha = hashlib.sha256(ppo_bytes).hexdigest()
        adapter_sha = hashlib.sha256(adapter_bytes).hexdigest()
        baseline_path = tmp_path / f"baseline-{lineage}.zip"
        candidate_path = tmp_path / f"candidate-{lineage}.zip"

        with zipfile.ZipFile(baseline_path, "w", zipfile.ZIP_DEFLATED) as z:
            _put(z, "experiments/r1_rebuild/rebuild.json", {
                "status": "development_evaluated_not_promoted",
                "r1_validation_accessed": False, "r1_release_accessed": False,
                "runtime_rule_assist": False,
            })
            _put(z, "experiments/r1_rebuild/baseline_pair.json", {
                "seed": lineage,
                "artifacts": {
                    "ppo": {"sha256": ppo_sha},
                    "base": {"sha256": base_sha},
                    "lateral": {"sha256": lateral_sha},
                },
            })
            z.writestr("experiments/r1_rebuild/capability/model.pt", base_bytes)
            z.writestr("experiments/r1_rebuild/curve/curve_route_adapter.pt", lateral_bytes)
            for suite, stages in (("capability", CAPABILITY), ("interaction", INTERACTION)):
                for index, stage in enumerate(stages):
                    seeds = list(range(OFFSETS[suite] + index * 3, OFFSETS[suite] + (index + 1) * 3))
                    episodes = []
                    for seed in seeds:
                        # Two curve-only failures are resolved by the full R1 candidate.
                        bad = (
                            (lineage == 101 and seed in (57000, 57051))
                            or (lineage == 303 and seed in (57050, 57052))
                            or (lineage in (101, 202) and stage == "intersection_stress" and seed == 57057)
                        )
                        episodes.append(_episode(stage, seed, not bad, collision=bad))
                    prefix = f"experiments/r1_rebuild/raw_curve_{suite}/{stage}"
                    _put(z, f"{prefix}/evaluation.json", {"episodes": episodes})
                    _put(z, f"{prefix}/failure_traces.json", [])
                    _put(z, f"{prefix}/stage_request.json", {
                        "supervised": False, "route_assist": False,
                        "longitudinal_adapter_sha256": None,
                    })

        with zipfile.ZipFile(candidate_path, "w", zipfile.ZIP_DEFLATED) as z:
            _put(z, "experiments/r1_scale/comparison.json", {
                "lineage": lineage, "mode": "mixed", "budget": 300,
                "status": "development_evaluated_not_promoted",
                "validation_accessed": False, "release_accessed": False,
                "hashes": {"ppo": ppo_sha, "base": base_sha, "lateral": lateral_sha},
                "adapter_sha256": adapter_sha,
            })
            z.writestr("experiments/r1_scale/train/iteration_2/adapter.pt", adapter_bytes)
            for suite, stages in (("capability", CAPABILITY), ("interaction", INTERACTION)):
                for index, stage in enumerate(stages):
                    seeds = list(range(OFFSETS[suite] + index * 3, OFFSETS[suite] + (index + 1) * 3))
                    episodes, traces = [], []
                    for seed in seeds:
                        is_failure = ((lineage in (101, 202) and stage == "intersection_stress" and seed == 57057)
                                      or (lineage == 303 and stage == "ramp_merge_stress" and seed == 57052))
                        collision = is_failure and lineage == 303
                        offroad = is_failure and not collision
                        episodes.append(_episode(stage, seed, not is_failure, collision, offroad))
                        if is_failure:
                            traces.append(_trace(seed, collision, offroad))
                    prefix = f"experiments/r1_scale/{suite}/{stage}"
                    _put(z, f"{prefix}/evaluation.json", {"episodes": episodes})
                    _put(z, f"{prefix}/failure_traces.json", traces)
                    _put(z, f"{prefix}/stage_request.json", {
                        "supervised": False, "route_assist": False,
                        "model_sha256": base_sha, "lateral_adapter_sha256": lateral_sha,
                        "longitudinal_adapter_sha256": adapter_sha,
                    })

        candidate_paths[lineage] = candidate_path
        baseline_paths[lineage] = baseline_path
        candidate_hashes[lineage] = hashlib.sha256(candidate_path.read_bytes()).hexdigest()
        baseline_hashes[lineage] = hashlib.sha256(baseline_path.read_bytes()).hexdigest()
    return candidate_paths, baseline_paths, candidate_hashes, baseline_hashes


def test_builds_paired_failure_atlas_and_repeated_scenario_signatures(tmp_path):
    candidates, baselines, candidate_hashes, baseline_hashes = make_artifacts(tmp_path)
    atlas = build_failure_atlas(candidates, baselines, candidate_hashes, baseline_hashes)
    assert atlas["status"] == "development_failure_atlas_complete"
    assert atlas["evaluated_episodes"] == 81
    assert atlas["candidate_failure_episodes"] == 3
    assert atlas["paired_vs_raw_curve"]["interaction"]["failure_to_success"] == 2
    assert atlas["paired_vs_raw_curve"]["interaction"]["catastrophic_resolved"] == 2
    assert atlas["paired_vs_raw_curve"]["interaction"]["catastrophic_introduced"] == 0
    repeated = atlas["repeated_failure_scenarios"]
    assert any(x["stage"] == "intersection_stress" and x["seed"] == 57057
               and x["lineages"] == [101, 202] for x in repeated)
    classes = {x["diagnostic_class"] for x in atlas["failures"]}
    assert "lateral_route_tracking_candidate" in classes
    assert "front_threat_braking_margin_candidate" in classes
    assert atlas["sota_final_accessed"] is False


def test_rejects_candidate_artifact_hash_mismatch(tmp_path):
    candidates, baselines, candidate_hashes, baseline_hashes = make_artifacts(tmp_path)
    candidate_hashes[101] = "0" * 64
    with pytest.raises(ValueError, match="candidate artifact SHA-256 mismatch"):
        build_failure_atlas(candidates, baselines, candidate_hashes, baseline_hashes)
