"""Paired real MetaDrive smoke for the isolated LC-3 pre-step worker.

Runs the same exploratory request twice from identical seed/configuration:
baseline (LC-3 disabled) and opt-in LC-3 enabled. This is an integration smoke,
not a statistical performance or safety acceptance.
"""
from __future__ import annotations
import argparse
import json
import subprocess
import sys
from pathlib import Path

from contract import custom_request, write, read, verify_custom_report, check_source, check_models, require
from scene_record import SCENE_FILE, SCENE_MARKER


def run_one(label, enabled, args, request):
    folder = args.workspace / label
    folder.mkdir(parents=True, exist_ok=True)
    write(folder / "request.json", request)
    command = [
        sys.executable, str(Path(__file__).with_name("worker.py")),
        "--kind", "custom-run",
        "--engine", str(args.engine.resolve()),
        "--models", str(args.models.resolve()),
        "--output", str(folder.resolve()),
    ]
    if enabled:
        command.extend(["--lc3-execution", "--steering-sign", "1"])
    completed = subprocess.run(command, text=True, capture_output=True)
    (folder / "worker.log").write_text(completed.stdout + "\n" + completed.stderr, encoding="utf-8")
    require(completed.returncode == 0, f"{label} worker failed; inspect {folder / 'worker.log'}")
    verify_custom_report(folder, request)
    marker = read(folder / SCENE_MARKER)
    scene = json.loads((folder / SCENE_FILE).read_text(encoding="utf-8"))
    require(marker["status"] == "complete", f"{label} scene archive incomplete")
    require(scene["lc3_execution"]["enabled"] is enabled, f"{label} LC-3 mode mismatch")
    frames = [f for e in scene["episodes"] for f in e["frames"]]
    require(bool(frames), f"{label} has no scene frames")
    for frame in frames:
        pre = frame.get("lc3_pre_step")
        require(isinstance(pre, dict) and pre["enabled"] is enabled, f"{label} missing per-frame mode provenance")
        require(pre["provenance"]["final_action"] == frame["action"], f"{label} final action provenance mismatch")
        require(pre["provenance"]["model_action"] == frame["model_action"], f"{label} model action provenance mismatch")
    applied = sum(bool(f["lc3_pre_step"]["applied_before_world_step"]) for f in frames)
    if not enabled:
        require(applied == 0, "baseline unexpectedly applied LC-3")
    return {
        "label": label,
        "lc3_enabled": enabled,
        "seed": request["profile"]["seeds"][0],
        "world_steps": len(frames),
        "applied_lc3_steps": applied,
        "lc3_states": sorted({(f.get("lane_change_lc3_candidate") or {}).get("state", "missing") for f in frames}),
        "collisions": sum(bool(f.get("collision")) for f in frames),
        "out_of_road": sum(bool(f.get("out_of_road")) for f in frames),
        "scene_sha256": marker["scene_sha256"],
        "trajectory_sha256": marker["trajectory_sha256"],
        "initial_ego": {k: frames[0]["ego"][k] for k in ("x", "y", "yaw", "speed")},
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    check_source(args.engine)
    check_models(args.models)
    request = custom_request(
        "101", "ramp_merge", traffic_density=0.08, target_speed=9.0,
        max_steps=300, seed_start=58000, episode_count=1,
    )
    baseline = run_one("lc3-disabled", False, args, request)
    enabled = run_one("lc3-enabled", True, args, request)
    for key in ("x", "y", "yaw", "speed"):
        require(abs(baseline["initial_ego"][key] - enabled["initial_ego"][key]) <= 1e-7,
                f"paired initial state mismatch: {key}")
    receipt = {
        "schema": "r1_studio_lc3_pre_step_paired_smoke_v1",
        "classification": "exploratory_integration_smoke_not_performance_acceptance",
        "source": check_source(args.engine),
        "model_hashes": check_models(args.models),
        "request": request,
        "baseline": baseline,
        "lc3_enabled": enabled,
        "same_initial_state": True,
        "interpretation": (
            "applied_lc3_steps > 0 demonstrates the opt-in candidate reached world.step; "
            "zero means the scene did not naturally produce an LC-3 active candidate and "
            "must not be described as a closed-loop maneuver pass"
        ),
        "training": False,
        "reserved_access": False,
    }
    write(args.receipt, receipt)
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    if enabled["applied_lc3_steps"] == 0:
        raise SystemExit("pre-step path stayed fail-closed: no LC-3 candidate was naturally applied")


if __name__ == "__main__":
    main()
