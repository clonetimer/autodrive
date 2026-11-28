"""R1-03: isolated, budget-matched MetaDrive DAgger curriculum experiments."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import sys

from r1_authority_audit import preflight, sha

ROOT = Path(__file__).resolve().parents[1]
BUDGETS = (15, 60, 150, 300)
SEEDS = (16400, 17400, 18400)
BETAS = (1.0, 0.5, 0.2)
TRAIN_START, TRAIN_END = 50000, 52999
# First five are the original capability profiles. The remaining five
# use existing MetaDrive topology/density combinations, not new scenario types.
PROFILES = (
    ("curve_tracking", "SCS", .10, 10.0, 650),
    ("ramp_merge", "SrS", .08, 9.0, 750),
    ("bottleneck_yield", "SyS", .10, 9.0, 700),
    ("intersection_yield", "SXT", .04, 8.0, 700),
    ("dense_progress", "SSS", .20, 10.0, 700),
    ("curve_dense", "SCS", .30, 13.0, 340),
    ("ramp_merge_stress", "SrS", .14, 9.0, 800),
    ("bottleneck_stress", "SyS", .17, 9.0, 800),
    ("intersection_stress", "SXT", .08, 8.5, 800),
    ("dense_progress_stress", "SSS", .28, 10.0, 800),
)


def allocate(total, weights):
    """Give every active profile one sample, then largest-remainder allocation."""
    if type(total) is not int or not weights or total < len(weights):
        raise ValueError("insufficient episode budget")
    if any(not math.isfinite(w) or w <= 0 for w in weights):
        raise ValueError("weights must be finite and positive")
    quota = [(total - len(weights))*w/sum(weights) for w in weights]
    result = [1 + math.floor(q) for q in quota]
    order = sorted(range(len(weights)), key=lambda i: (-(quota[i] % 1), i))
    for i in order[:total - sum(result)]:
        result[i] += 1
    return result


def round_specs(budget, mode, iteration, previous=None):
    """Construct deterministic, non-overlapping training seeds.

    Adaptive weights only use completed preceding-round collection outcomes.
    A 50% uniform weight component prevents a single difficult profile
    from monopolizing the budget. Outcomes are not final raw-policy scores.
    """
    if budget not in BUDGETS or mode not in ("standard", "mixed", "adaptive"):
        raise ValueError("unsupported experiment")
    if iteration not in range(3) or (budget == 15 and mode != "standard"):
        raise ValueError("15-scenario arm is standard-only; use >=60 for mixed")
    profiles = PROFILES[:5] if mode == "standard" else PROFILES
    weights = [1.0] * len(profiles)
    if mode == "adaptive" and iteration:
        if set(previous or {}) != {p[0] for p in profiles}:
            raise ValueError("complete previous-round outcomes required")
        difficulties = []
        for p in profiles:
            n, failures = previous[p[0]]
            if type(n) is not int or type(failures) is not int or not 0 <= failures <= n or n <= 0:
                raise ValueError("invalid collection outcome counts")
            difficulties.append((failures + 1)/(n + 2))
        norm = sum(difficulties)
        weights = [.5/len(profiles) + .5*d/norm for d in difficulties]
    counts = allocate(budget//3, weights)
    specs = []
    for j, (p, n) in enumerate(zip(profiles, counts)):
        name, road, density, speed, max_steps = p
        if n > 100:
            raise ValueError("profile seed pool exhausted")
        start = TRAIN_START + iteration*1000 + j*100
        specs.append(dict(name=name, metadrive_map=road, traffic_density=density,
                          target_speed=speed, max_steps=max_steps,
                          seeds=list(range(start, start+n))))
    return specs


def batches(specs, batch_size=3):
    """Small independent workers reduce MetaDrive lifecycle/time-out exposure."""
    if not 1 <= batch_size <= 5:
        raise ValueError("worker batch size must be 1..5")
    for spec in specs:
        for j in range(0, len(spec["seeds"]), batch_size):
            yield f'{spec["name"]}_{j//batch_size:03d}', {
                **spec, "seeds": spec["seeds"][j:j+batch_size]}


def verify_summary(summary, spec, beta, protected):
    if (summary.get("status") != "complete" or summary.get("stage") != spec["name"]
            or summary.get("mix_beta") != beta
            or summary.get("environment_safety") is not protected):
        raise ValueError("worker metadata mismatch")
    episodes = summary["episodes"]
    if sorted(e["seed"] for e in episodes) != sorted(spec["seeds"]):
        raise ValueError("worker episode seeds mismatch")
    for e in episodes:
        if type(e.get("steps")) is not int or e["steps"] <= 0:
            raise ValueError("worker returned empty episode")
        if any(type(e.get(k)) is not bool for k in ("success", "collision", "out_of_road")):
            raise ValueError("invalid episode event flags")
        if e["success"] and (e["collision"] or e["out_of_road"]):
            raise ValueError("inconsistent success flag")
    if sum(e["steps"] for e in episodes) != summary["samples"]:
        raise ValueError("worker sample count mismatch")
    return len(episodes), sum(not e["success"] for e in episodes)


def worker_command(spec, output, args, iteration, adapter):
    if not spec["seeds"] or any(s < TRAIN_START or s > TRAIN_END for s in spec["seeds"]):
        raise ValueError("R1 train domain only")
    cmd = [sys.executable, str(ROOT/"scripts/train_gated_longitudinal_adapter.py"),
           "--base-model", str(Path(args.base_model).resolve()),
           "--lateral-adapter", str(Path(args.lateral_adapter).resolve()),
           "--output", str(output.parent), "--worker-spec-json", json.dumps(spec),
           "--worker-output", str(output), "--mix-beta", str(BETAS[iteration]),
           "--max-stage-steps", "800", "--ttc-threshold", "1.8",
           "--risk-threshold", ".68",
           "--environment-safety" if iteration == 0 else "--no-environment-safety"]
    if adapter is not None:
        cmd += ["--adapter", str(adapter)]
    return cmd


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    temp.replace(path)


def execute(args, plan):
    import _bootstrap
    import numpy as np
    import torch
    from train_gated_longitudinal_adapter import (
        _fit, _concat, load_checkpoint, GatedLongitudinalConfig,
        GatedLongitudinalTemporalAdapter, save_gated_longitudinal_adapter)

    root = Path(args.output).resolve()
    if root.exists() and any(root.iterdir()):
        raise FileExistsError("Choose a new output directory; this R1 pilot has no resume")
    root.mkdir(parents=True, exist_ok=True)
    if getattr(args, 'rebuilt_baseline', None):
        from run_r1_curriculum_comparison import rebuilt_preflight
        checks = rebuilt_preflight(args.rebuilt_baseline, args.base_model, args.lateral_adapter)
    else:
        checks = preflight(args.base_model, args.lateral_adapter)
    write_json(root/"preflight.json", checks)
    if checks["status"] == "blocked":
        raise RuntimeError("Pinned weights or MetaDrive 0.4.3 missing; see preflight.json")
    doctor = root/"metadrive_doctor.json"
    subprocess.run([sys.executable, str(ROOT/"scripts/doctor.py"), "--smoke",
                    "--output", str(doctor)], cwd=ROOT, check=True, timeout=180)
    smoke = json.loads(doctor.read_text(encoding="utf-8"))
    if smoke.get("smoke_test") != "passed" or smoke.get("real_steps_executed", 0) <= 0:
        raise RuntimeError("Actual MetaDrive smoke required")
    _, cfg, _ = load_checkpoint(args.base_model)
    if cfg.env.backend != "metadrive" or cfg.env.observation != "state" or cfg.env.num_agents != 1 or cfg.env.dataset:
        raise ValueError("R1 requires single-agent procedural MetaDrive state checkpoint")
    torch.set_num_threads(2)
    torch.manual_seed(args.training_seed)
    config = GatedLongitudinalConfig(state_dim=20+7*cfg.env.neighbors, hidden_size=128,
        history_len=6, neighbor_heads=4, use_neighbors=True, max_longitudinal_correction=1.5,
        presence_gate=True, learned_gate=True, gate_prior_probability=.05)
    model = GatedLongitudinalTemporalAdapter(config)
    write_json(root/"plan.json", {**plan, "status": "training", "preflight": checks,
                               "script_sha256": sha(__file__),
                               "worker_sha256": sha(ROOT/"scripts/train_gated_longitudinal_adapter.py")})
    parts, rounds = [], []
    previous = None
    adapter = None
    for i in range(3):
        specs = round_specs(args.budget, args.mode, i, previous)
        directory = root/f"iteration_{i}"
        directory.mkdir()
        write_json(directory/"allocation.json", {"specs": specs, "previous": previous,
                                               "mix_beta": BETAS[i], "protected": i == 0})
        outcome = {s["name"]: [0, 0] for s in specs}
        records = []
        for name, spec in batches(specs):
            path = directory/f"{name}.npz"
            with path.with_suffix(".log").open("w", encoding="utf-8") as log:
                subprocess.run(worker_command(spec, path, args, i, adapter), cwd=ROOT,
                    stdout=log, stderr=subprocess.STDOUT, check=True,
                    timeout=150*len(spec["seeds"]), env={**os.environ, "OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
            meta = path.with_suffix(".json")
            summary = json.loads(meta.read_text(encoding="utf-8"))
            n, failures = verify_summary(summary, spec, BETAS[i], i == 0)
            with np.load(path, allow_pickle=False) as data:
                seeds = data["seed"]
                if len(seeds) != summary["samples"] or set(seeds.tolist()) != set(spec["seeds"]):
                    raise ValueError("worker transition seed mismatch")
            outcome[spec["name"]][0] += n
            outcome[spec["name"]][1] += failures
            parts.append(path)
            records.append(dict(spec=spec, summary=summary, data_sha256=sha(path), metadata_sha256=sha(meta)))
        arrays = _concat(parts)
        fit = _fit(model, arrays, 40, 3e-4, 512, args.training_seed+i, .25)
        report = {"iteration": i, "allocation": specs, "collection": records,
                  "collection_failure_counts": outcome, "fit": fit,
                  "cumulative_transitions": len(arrays["state"])}
        adapter = directory/"adapter.pt"
        report["artifact"] = save_gated_longitudinal_adapter(adapter, model,
            base_model=args.base_model, lateral_adapter=args.lateral_adapter,
            training={"algorithm":"r1_curriculum_dagger", "mode":args.mode,
                      "budget":args.budget, "training_seed":args.training_seed,
                      "iteration":i, "split":"r1_train"}, dataset=arrays)
        rounds.append(report)
        write_json(root/"rounds.json", rounds)
        previous = outcome
    result = {**plan, "status":"training_complete_not_evaluated", "rounds":rounds,
              "collected_episodes": sum(v[0] for r in rounds for v in r["collection_failure_counts"].values()),
              "final_artifact":rounds[-1]["artifact"]}
    if result["collected_episodes"] != args.budget:
        raise RuntimeError("episode budget mismatch")
    write_json(root/"result.json", result)
    return result


def make_plan(args):
    first = round_specs(args.budget, args.mode, 0)
    if args.training_seed not in SEEDS:
        raise ValueError("use an independent R1 initialization seed")
    return {"schema":"r1_curriculum_v1", "status":"planned", "mode":args.mode,
            "budget":args.budget, "training_seed":args.training_seed, "split":"r1_train",
            "seed_range":[TRAIN_START,TRAIN_END], "first_round":first,
            "mix_betas":list(BETAS), "epochs_per_round":40, "batch_size":512,
            "max_stage_steps":800, "variant":"GPL", "validation_accessed":False,
            "release_accessed":False, "claim_boundary":"collection only; no raw-policy performance"}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--budget", type=int, choices=BUDGETS, required=True)
    p.add_argument("--mode", choices=["standard","mixed","adaptive"], default="standard")
    p.add_argument("--training-seed", type=int, choices=SEEDS, default=SEEDS[0])
    p.add_argument("--base-model", default=str(ROOT/"models/metadrive_ppo_state_capability_distilled_v28.pt"))
    p.add_argument("--lateral-adapter", default=str(ROOT/"models/metadrive_curve_route_adapter_v32.pt"))
    p.add_argument("--output", required=True)
    p.add_argument("--execute", action="store_true", help="requires pinned weights and real MetaDrive")
    args = p.parse_args()
    try:
        plan = make_plan(args)
    except ValueError as exc:
        p.error(str(exc))
    if args.execute:
        result = execute(args, plan)
        print(json.dumps({"status":result["status"], "episodes":result["collected_episodes"],
                          "artifact":result["final_artifact"]}, indent=2))
    else:
        print(json.dumps(plan, indent=2))


if __name__ == "__main__":
    main()
