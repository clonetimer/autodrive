"""Paired raw MetaDrive evaluation of frozen R1 v4.2 and v4.3 GPL arms.

P3 development cohort is fixed at seeds 66000..66026:
- capability: 66000..66014 (five registered profiles x three seeds)
- interaction: 66015..66026 (four registered profiles x three seeds)

No runtime SafetySupervisor, RouteAssist, expert controller or teacher is enabled.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import torch

try:
    import _bootstrap
except ModuleNotFoundError:
    from scripts import _bootstrap
from src.evaluation.r1_gpl_v43_cohort import (
    COHORT_ID, CAPABILITY_SEEDS, INTERACTION_SEEDS, ALL_SEEDS,
)
from src.agents.trainer import load_checkpoint
from src.evaluation.capability_suite import standard_capability_suite
from src.evaluation.interaction_suite import interaction_stress_suite
from src.evaluation.learned_adapter_evaluator import evaluate
from src.evaluation.learned_adapter_metrics import summarize
from src.evaluation.safety_suite import SafetySuiteSpec
from src.navigation.gated_longitudinal_adapter import GatedFactorizedDrivingAgent
from src.navigation.r1_directional_gpl import R1DirectionalGPLDrivingAgent
from src.utils.logger import save_json, sha256
try:
    from audit_r1_gpl_directional_calibration import MANIFEST
except ModuleNotFoundError:
    from scripts.audit_r1_gpl_directional_calibration import MANIFEST

LINEAGES = (101, 202, 303)
ARMS = ("v42", "directional_gate", "brake_tail", "combined", "continuation_control")
SUITES = ("capability", "interaction")


def make_suite_specs(suite_name: str):
    if suite_name == "capability":
        templates = standard_capability_suite("r1_rebuild_dev", 3)
        roster = CAPABILITY_SEEDS
    elif suite_name == "interaction":
        templates = interaction_stress_suite("r1_rebuild_dev", 3)
        roster = INTERACTION_SEEDS
    else:
        raise ValueError(f"Unknown P3 suite: {suite_name}")
    if len(roster) != len(templates) * 3:
        raise RuntimeError("P3 cohort allocation no longer matches registered suite templates")
    specs = tuple(
        replace(spec, seeds=tuple(roster[i*3:(i+1)*3]))
        for i, spec in enumerate(templates)
    )
    observed = tuple(seed for spec in specs for seed in spec.seeds)
    if observed != roster or len(set(observed)) != len(observed):
        raise RuntimeError("P3 cohort seed allocation is not exact and unique")
    return specs


def load_agent(lineage: int, arm: str, base: Path, curve: Path, longitudinal: Path):
    payload = torch.load(longitudinal, map_location="cpu", weights_only=False)
    expected_format = "r1_directional_gpl_v43" if arm in ("directional_gate", "combined") else "gated_longitudinal_temporal_adapter_v42"
    if payload.get("format") != expected_format:
        raise ValueError(f"{arm} expected {expected_format}, found {payload.get('format')}")
    if payload.get("base_model_sha256") != sha256(base):
        raise ValueError("PPO base checkpoint hash mismatch")
    if payload.get("lateral_adapter_sha256") != sha256(curve):
        raise ValueError("curve adapter checkpoint hash mismatch")
    if arm == "v42":
        training = payload.get("training", {})
        if sha256(longitudinal) != MANIFEST[lineage]["gpl_sha256"]:
            raise ValueError("control arm longitudinal checkpoint is not the frozen R1 v4.2 hash")
        if training.get("algorithm") != "r1_curriculum_dagger" or training.get("mode") != "mixed" or training.get("budget") != 300:
            raise ValueError("control arm is not the frozen mixed300 v4.2 GPL")
    elif payload.get("training", {}).get("variant") != arm or payload.get("training", {}).get("lineage") != lineage:
        raise ValueError("candidate artifact lineage/variant mismatch")
    if arm in ("v42", "brake_tail", "continuation_control"):
        agent = GatedFactorizedDrivingAgent(str(base), str(curve), str(longitudinal))
    else:
        agent = R1DirectionalGPLDrivingAgent(str(base), str(curve), str(longitudinal))
    return agent, payload


def _terminate(process: subprocess.Popen, grace: float = 1.0) -> str:
    if process.poll() is not None:
        return "already_exited"
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return "already_exited"
    try:
        process.wait(timeout=grace)
        return "terminated_group"
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        return "killed_group"


def _worker(args):
    payload = json.loads(args.worker_spec_json)
    payload["seeds"] = tuple(payload["seeds"])
    spec = SafetySuiteSpec(**payload)
    _, config, _ = load_checkpoint(args.base_model)
    env_config = spec.env(config.env)
    env_config.safety_supervisor = False
    env_config.route_assist = False
    if env_config.dataset is not None:
        raise ValueError("P3 evaluation must use raw procedural MetaDrive, not a dataset replay")
    agent, _ = load_agent(args.lineage, args.arm, Path(args.base_model), Path(args.curve_adapter),
                          Path(args.longitudinal_adapter))
    report = evaluate(lambda name, seed: agent, env_config, list(spec.seeds),
                      output=args.output, label=f"R1:{args.lineage}:{args.arm}:{args.suite}:{spec.name}")
    if report["seeds"] != list(spec.seeds):
        raise RuntimeError("worker evaluation seed roster mismatch")
    print(json.dumps(report["metrics"], indent=2))
    return 0


def _run_stage(args, spec: SafetySuiteSpec, stage_dir: Path, request: dict):
    stage_dir.mkdir(parents=True, exist_ok=True)
    save_json(request, stage_dir / "stage_request.json")
    command = [
        sys.executable, str(Path(__file__).resolve()),
        "--lineage", str(args.lineage), "--arm", args.arm, "--suite", args.suite,
        "--base-model", str(Path(args.base_model).resolve()),
        "--curve-adapter", str(Path(args.curve_adapter).resolve()),
        "--longitudinal-adapter", str(Path(args.longitudinal_adapter).resolve()),
        "--output", str(stage_dir.resolve()),
        "--worker-spec-json", json.dumps(spec.to_dict()),
    ]
    log_path = stage_dir / "worker.log"
    started = time.monotonic()
    with log_path.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            command, cwd=_bootstrap.ROOT, stdout=log, stderr=subprocess.STDOUT,
            env={**os.environ, "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1",
                 "OPENBLAS_NUM_THREADS": "1"}, start_new_session=True)
        deadline = started + args.stage_timeout
        termination = "not_needed"
        while time.monotonic() < deadline:
            marker = stage_dir / "evaluation.complete.json"
            report = stage_dir / "evaluation.json"
            if marker.is_file() and report.is_file():
                try:
                    committed = json.loads(marker.read_text(encoding="utf-8"))
                    saved = json.loads(report.read_text(encoding="utf-8"))
                    if committed.get("status") == "complete" and saved.get("seeds") == list(spec.seeds):
                        termination = _terminate(process, grace=.5)
                        break
                except (OSError, json.JSONDecodeError):
                    pass
            if process.poll() is not None:
                raise RuntimeError(f"MetaDrive stage worker exited before commit: {stage_dir}")
            time.sleep(.25)
        else:
            _terminate(process, grace=.5)
            raise TimeoutError(f"MetaDrive stage timed out: {stage_dir}")
    saved = json.loads((stage_dir / "evaluation.json").read_text(encoding="utf-8"))
    return {
        "stage": spec.name,
        "elapsed_seconds": time.monotonic() - started,
        "return_code": process.poll(),
        "termination": termination,
        "report_complete": True,
        "world_steps": int(saved["world_steps"]),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lineage", type=int, required=True, choices=LINEAGES)
    p.add_argument("--arm", choices=ARMS, required=True)
    p.add_argument("--suite", choices=SUITES, required=True)
    p.add_argument("--base-model", required=True)
    p.add_argument("--curve-adapter", required=True)
    p.add_argument("--longitudinal-adapter", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--stage-timeout", type=float, default=900.0)
    p.add_argument("--worker-spec-json", help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.worker_spec_json:
        code = _worker(args)
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)
    if args.stage_timeout <= 0:
        p.error("--stage-timeout must be positive")

    base, curve, longitudinal = Path(args.base_model), Path(args.curve_adapter), Path(args.longitudinal_adapter)
    agent, payload = load_agent(args.lineage, args.arm, base, curve, longitudinal)
    del agent
    _, config, _ = load_checkpoint(base)
    if config.env.backend != "metadrive" or config.env.observation != "state" or config.env.num_agents != 1:
        raise ValueError("P3 requires the frozen single-agent MetaDrive state-policy contract")
    specs = make_suite_specs(args.suite)
    expected = CAPABILITY_SEEDS if args.suite == "capability" else INTERACTION_SEEDS
    output = Path(args.output).resolve()
    if output.exists() and any(output.iterdir()):
        raise FileExistsError("Choose a fresh P3 evaluation output directory")
    output.mkdir(parents=True, exist_ok=True)
    runtime, episodes, stages = [], [], []
    total_steps, elapsed = 0, 0.0
    for spec in specs:
        request = {
            "schema": "r1_gpl_v43_dev_stage_request_v1",
            "lineage": args.lineage, "arm": args.arm, "suite": args.suite,
            "base_model_sha256": sha256(base), "curve_adapter_sha256": sha256(curve),
            "longitudinal_adapter_sha256": sha256(longitudinal),
            "runtime_safety_supervisor": False, "route_assist": False,
            "teacher_calls": 0, "spec": spec.to_dict(),
        }
        stage_dir = output / spec.name
        receipt = _run_stage(args, spec, stage_dir, request)
        runtime.append(receipt)
        report = json.loads((stage_dir / "evaluation.json").read_text(encoding="utf-8"))
        if report["seeds"] != list(spec.seeds):
            raise RuntimeError("P3 stage result seed roster mismatch")
        episodes.extend({**row, "suite_stage": spec.name,
                         "metadrive_map": spec.metadrive_map,
                         "traffic_density": spec.traffic_density} for row in report["episodes"])
        stages.append({"spec": spec.to_dict(), "metrics": report["metrics"],
                       "world_steps": report["world_steps"],
                       "elapsed_seconds": report["elapsed_seconds"]})
        total_steps += int(report["world_steps"])
        elapsed += float(report["elapsed_seconds"])
    observed = tuple(sorted(row["seed"] for row in episodes))
    if observed != tuple(sorted(expected)):
        raise RuntimeError("P3 suite did not evaluate its exact reserved seed roster")
    result = {
        "schema": "r1_gpl_v43_dev_suite_v1",
        "status": "development_evaluation_complete_not_promoted",
        "lineage": args.lineage, "arm": args.arm, "suite": args.suite,
        "cohort_id": COHORT_ID,
        "seed_roster": list(expected),
        "base_model_sha256": sha256(base),
        "curve_adapter_sha256": sha256(curve),
        "longitudinal_adapter_sha256": sha256(longitudinal),
        "longitudinal_format": payload["format"],
        "runtime_safety_supervisor": False,
        "route_assist": False,
        "teacher_calls": 0,
        "environment_interactions": total_steps,
        "metrics": summarize(episodes),
        "stages": stages,
        "episodes": episodes,
        "worker_runtime": runtime,
        "validation_accessed": False,
        "release_accessed": False,
        "final_accessed": False,
        "promoted": False,
    }
    save_json(result, output / "suite_report.json")
    save_json({
        "schema": "r1_gpl_v43_dev_manifest_v1",
        "lineage": args.lineage, "arm": args.arm, "suite": args.suite,
        "cohort_id": result["cohort_id"], "seed_roster": list(expected),
        "suite_report_sha256": sha256(output / "suite_report.json"),
        "longitudinal_adapter_sha256": sha256(longitudinal),
        "environment_interactions": total_steps,
        "runtime_safety_supervisor": False, "route_assist": False,
        "teacher_calls": 0, "final_accessed": False,
    }, output / "evaluation_manifest.json")
    print(json.dumps({"lineage": args.lineage, "arm": args.arm, "suite": args.suite,
                      "metrics": result["metrics"], "environment_interactions": total_steps}, indent=2))


if __name__ == "__main__":
    main()
