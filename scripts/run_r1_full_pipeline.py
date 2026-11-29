#!/usr/bin/env python3
"""Rebuild and evaluate the complete instrumented AutoDrive R1 pipeline.

PPO + capability BC + curve DAgger are loaded from one audited baseline
artifact. GPL mixed DAgger is trained on that exact base/lateral hash pair,
then evaluated raw (no RouteAssist or SafetySupervisor) on the same R1
development suite used by the archived raw-curve control.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from audit_r1_resource_ledger import build_ledger
from r1_authority_audit import sha
from run_r1_curriculum_comparison import INIT, rebuilt_preflight
import run_r1_curriculum as curriculum


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n",
                    encoding="utf-8")
    temp.replace(path)


def _paired(old: dict, new: dict) -> dict:
    old_rows = {(r["suite_stage"], int(r["seed"])): r for r in old["episodes"]}
    new_rows = {(r["suite_stage"], int(r["seed"])): r for r in new["episodes"]}
    if set(old_rows) != set(new_rows):
        raise ValueError("raw-curve and full-R1 evaluation episodes are not paired")
    rows = []
    for key in sorted(old_rows):
        a, b = old_rows[key], new_rows[key]
        old_bad = bool(a["collision"] or a["out_of_road"])
        new_bad = bool(b["collision"] or b["out_of_road"])
        rows.append({
            "suite_stage": key[0], "seed": key[1],
            "baseline_success": bool(a["success"]),
            "candidate_success": bool(b["success"]),
            "success_delta": int(bool(b["success"])) - int(bool(a["success"])),
            "baseline_catastrophic": old_bad, "candidate_catastrophic": new_bad,
            "catastrophic_delta": int(new_bad) - int(old_bad),
            "route_completion_delta": float(b["route_completion"]) - float(a["route_completion"]),
            "avg_speed_mps_delta": float(b["avg_speed_mps"]) - float(a["avg_speed_mps"]),
            "lane_abs_error_m_delta": float(b["lane_abs_error_m"]) - float(a["lane_abs_error_m"]),
        })
    return {
        "episodes": len(rows),
        "failure_to_success": sum(not r["baseline_success"] and r["candidate_success"] for r in rows),
        "success_to_failure": sum(r["baseline_success"] and not r["candidate_success"] for r in rows),
        "catastrophic_resolved": sum(r["baseline_catastrophic"] and not r["candidate_catastrophic"] for r in rows),
        "catastrophic_introduced": sum(not r["baseline_catastrophic"] and r["candidate_catastrophic"] for r in rows),
        "mean_route_completion_delta": sum(r["route_completion_delta"] for r in rows) / len(rows),
        "mean_avg_speed_mps_delta": sum(r["avg_speed_mps_delta"] for r in rows) / len(rows),
        "mean_lane_abs_error_m_delta": sum(r["lane_abs_error_m_delta"] for r in rows) / len(rows),
        "scenario_deltas": rows,
    }


def _evaluate_suite(root: Path, suite: str, base: Path, lateral: Path, longitudinal: Path,
                    base_sha: str, lateral_sha: str, longitudinal_sha: str) -> dict:
    output = root / suite
    command = [
        sys.executable, str(ROOT / "scripts" / "evaluate_learned_route_suite.py"),
        "--model", str(base), "--lateral-adapter", str(lateral),
        "--longitudinal-adapter", str(longitudinal),
        "--split", "r1_rebuild_dev", "--suite", suite, "--seeds-per-stage", "3",
        "--stage-timeout", "240", "--output", str(output),
    ]
    with (root / f"{suite}.log").open("w", encoding="utf-8") as log:
        subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=2400,
                       env={**os.environ, "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"})
    report = _read(output / "suite_report.json")
    expected = 15 if suite == "capability" else 12
    if len(report.get("episodes", [])) != expected:
        raise RuntimeError(f"{suite}: expected {expected} episodes")
    keys = {(r["suite_stage"], int(r["seed"])) for r in report["episodes"]}
    if len(keys) != expected:
        raise RuntimeError(f"{suite}: duplicate or missing episode keys")
    for stage in report["suite"]:
        stage_dir = output / stage["name"]
        request = _read(stage_dir / "stage_request.json")
        if request.get("supervised") is not False or request.get("route_assist") is not False:
            raise RuntimeError("raw R1 evaluation must disable runtime supervisor and RouteAssist")
        if request.get("model_sha256") != base_sha:
            raise RuntimeError("evaluation base checkpoint hash mismatch")
        if request.get("lateral_adapter_sha256") != lateral_sha:
            raise RuntimeError("evaluation lateral checkpoint hash mismatch")
        if request.get("longitudinal_adapter_sha256") != longitudinal_sha:
            raise RuntimeError("evaluation GPL checkpoint hash mismatch")
        complete = _read(stage_dir / "evaluation.complete.json")
        if complete.get("status") != "complete":
            raise RuntimeError(f"{suite}/{stage['name']}: evaluation incomplete")
    report["failure_trace_count"] = sum(
        len(_read(output / stage["name"] / "failure_traces.json"))
        for stage in report["suite"]
    )
    return report


def run(args: argparse.Namespace) -> dict:
    baseline = Path(args.baseline).resolve()
    root = Path(args.output).resolve()
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("choose a new empty output directory")
    root.mkdir(parents=True, exist_ok=True)

    pair = _read(baseline / "baseline_pair.json")
    lineage = int(pair["seed"])
    if lineage != args.lineage:
        raise ValueError("requested lineage does not match baseline artifact")
    training_seed = INIT[lineage]
    if args.training_seed is not None and args.training_seed != training_seed:
        raise ValueError("training seed is not the registered R1 lineage seed")

    base = baseline / "capability" / "model.pt"
    lateral = baseline / "curve" / "curve_route_adapter.pt"
    preflight = rebuilt_preflight(baseline, base, lateral)
    if preflight.get("status") != "prerequisites_present_smoke_required":
        raise RuntimeError("instrumented baseline failed R1 rebuilt preflight")
    hashes = preflight["hashes"]

    gpl_root = root / "gpl"
    curriculum_args = argparse.Namespace(
        budget=args.budget, mode=args.mode, training_seed=training_seed,
        base_model=str(base), lateral_adapter=str(lateral),
        rebuilt_baseline=str(baseline), output=str(gpl_root),
    )
    plan = curriculum.make_plan(curriculum_args)
    started = time.monotonic()
    gpl_result = curriculum.execute(curriculum_args, plan)
    training_wall_seconds = time.monotonic() - started
    if gpl_result.get("status") != "training_complete_not_evaluated" or gpl_result.get("collected_episodes") != args.budget:
        raise RuntimeError("GPL curriculum did not complete its registered episode budget")

    longitudinal = gpl_root / "iteration_2" / "adapter.pt"
    longitudinal_sha = sha(longitudinal)
    if gpl_result.get("final_artifact", {}).get("sha256") != longitudinal_sha:
        raise RuntimeError("GPL final checkpoint hash mismatch")

    # The resource auditor reads this receipt for the GPL wall-clock field.
    _write(root / "comparison.json", {
        "schema": "r1_full_pipeline_v1", "lineage": lineage, "mode": args.mode,
        "budget": args.budget, "training_seed": training_seed,
        "training_wall_seconds": training_wall_seconds,
        "validation_accessed": False, "release_accessed": False, "final_accessed": False,
    })
    ledger = build_ledger(baseline, gpl_root)
    if ledger["status"] != "complete":
        raise RuntimeError("full R1 resource ledger is incomplete: " +
                           ", ".join(ledger["missing_optimizer_counters"]))

    suites = {}
    paired = {}
    for suite in ("capability", "interaction"):
        candidate = _evaluate_suite(root, suite, base, lateral, longitudinal,
                                    hashes["base"], hashes["lateral"], longitudinal_sha)
        baseline_report = _read(baseline / f"raw_curve_{suite}" / "suite_report.json")
        suites[suite] = {
            "metrics": candidate["metrics"],
            "episodes": candidate["episodes"],
            "failure_trace_count": candidate["failure_trace_count"],
        }
        paired[suite] = _paired(baseline_report, candidate)

    report = {
        "schema": "r1_full_pipeline_v1",
        "status": "development_evaluated_not_promoted",
        "lineage": lineage, "mode": args.mode, "budget": args.budget,
        "training_seed": training_seed,
        "baseline_source_commit": pair.get("source_commit"),
        "hashes": {
            "ppo": hashes["ppo"], "base": hashes["base"],
            "lateral": hashes["lateral"], "longitudinal": longitudinal_sha,
        },
        "training_wall_seconds": training_wall_seconds,
        "training_transitions": ledger["stages"]["gpl_mixed_dagger"]["world_steps"],
        "teacher_label_steps": ledger["totals"]["teacher_label_steps"],
        "supervisor_decision_steps": ledger["totals"]["supervisor_decision_steps"],
        "total_world_steps": ledger["totals"]["world_steps"],
        "optimizer_updates": ledger["totals"]["optimizer_updates"],
        "optimizer_sample_exposures": ledger["totals"]["optimizer_sample_exposures"],
        "resource_ledger": ledger,
        "suites": suites,
        "paired_to_raw_curve": paired,
        "validation_accessed": False, "release_accessed": False, "final_accessed": False,
        "runtime_route_assist": False, "runtime_safety_supervisor": False,
        "claim_boundary": "complete R1 pipeline development evaluation; no final generalization or safety certification claim",
    }
    _write(root / "resource_ledger.json", ledger)
    _write(root / "comparison.json", report)
    print(json.dumps({
        "status": report["status"], "lineage": lineage,
        "total_world_steps": report["total_world_steps"],
        "teacher_label_steps": report["teacher_label_steps"],
        "supervisor_decision_steps": report["supervisor_decision_steps"],
        "optimizer_updates": report["optimizer_updates"],
        "capability_success": report["suites"]["capability"]["metrics"]["success"],
        "interaction_success": report["suites"]["interaction"]["metrics"]["success"],
    }, indent=2))
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--lineage", type=int, choices=sorted(INIT), required=True)
    parser.add_argument("--training-seed", type=int)
    parser.add_argument("--budget", type=int, choices=[300], default=300)
    parser.add_argument("--mode", choices=["mixed"], default="mixed")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    run(args)


if __name__ == "__main__":
    main()
