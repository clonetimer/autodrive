"""R1 training-only diagnostics; never evaluates a validation/release scenario."""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
import sys

BASE = "e8346bd17b3cf9a78d5f987806bce19ada298841820bfa4805ced18ddef8b69c"
LATERAL = "4230d110459468a31cad87bb3fa12fe556f3a951e66ed880e5d5ce3c44bb92a4"
STAGES = ("curve_tracking", "ramp_merge", "bottleneck_yield", "intersection_yield", "dense_progress")


def sha(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def preflight(base, lateral):
    checks = {}
    for key, path, expected in (("base", base, BASE), ("lateral", lateral, LATERAL)):
        path = Path(path)
        actual = sha(path) if path.is_file() else None
        checks[key] = {"path": str(path), "expected_sha256": expected,
                       "actual_sha256": actual, "ok": actual == expected}
    try:
        version = importlib.metadata.version("metadrive-simulator")
    except importlib.metadata.PackageNotFoundError:
        version = None
    checks["metadrive"] = {"installed_version": version, "ok": version == "0.4.3"}
    return {"status": "prerequisites_present_smoke_required" if all(
        c["ok"] for c in checks.values()) else "blocked",
        "checks": checks, "real_simulator_steps": 0,
        "next": "Run scripts/doctor.py --smoke; import/version is not simulator evidence."}


def diagnose(arrays):
    import numpy as np
    state = np.asarray(arrays["state"])
    n = len(state)
    if state.ndim != 2 or state.shape[1] < 27 or (state.shape[1]-20) % 7 or not n:
        raise ValueError("invalid policy-visible state shape")
    def col(name, shape):
        a = np.asarray(arrays[name])
        if a.shape != shape or not np.isfinite(a).all():
            raise ValueError(f"invalid {name}")
        return a
    if not np.isfinite(state).all():
        raise ValueError("nonfinite state")
    seed = col("seed", (n,))
    step = col("step", (n,))
    if seed.dtype.kind not in "iu" or step.dtype.kind not in "iu":
        raise ValueError("seed/step must be integer")
    if not ((seed >= 47000) & (seed <= 47999)).all():
        raise ValueError("authority_train seeds only")
    base = col("lateral_action", (n, 2))
    learner = col("learner_action", (n, 2))
    teacher = col("teacher_longitudinal", (n,))
    flags = {}
    for k in ("counterfactual_safety_intervention", "collision", "out_of_road",
              "success", "environment_safety_intervention"):
        a = col(k, (n,))
        if not np.isin(a, [0, 1]).all():
            raise ValueError(f"invalid flag {k}")
        flags[k] = a.astype(bool)
    visible = (state[:, 20:].reshape(n, -1, 7)[:, :, 6] > .5).any(axis=1)
    requested = teacher - base[:, 1]
    actual = learner[:, 1] - base[:, 1]
    inter = flags["counterfactual_safety_intervention"]
    if not np.allclose(base[:, 0], learner[:, 0], atol=1e-7, rtol=0):
        raise ValueError("frozen lateral contract violated")
    def mean(x):
        return float(np.mean(x)) if len(x) else None
    def group(mask):
        error = actual[mask] - requested[mask]
        return {"steps": int(mask.sum()), "teacher_interventions": int((mask & inter).sum()),
                "teacher_braking_requests": int((mask & (requested < -1e-6)).sum()),
                "learner_teacher_mae": mean(abs(error)),
                "mean_teacher_abs_correction": mean(abs(requested[mask])),
                "mean_learner_abs_correction": mean(abs(actual[mask])),
                "under_braking_steps": int((mask & (requested < -1e-6) &
                                             (actual > requested + 1e-6)).sum())}
    episodes = []
    for s in sorted(np.unique(seed).tolist()):
        idx = np.flatnonzero(seed == s)
        order = idx[np.argsort(step[idx])]
        if not np.array_equal(step[order], np.arange(len(order))):
            raise ValueError(f"duplicate/missing steps for seed {s}")
        hit = flags["collision"][order] | flags["out_of_road"][order]
        bad = np.flatnonzero(hit)
        collision = bool(flags["collision"][order].any())
        offroad = bool(flags["out_of_road"][order].any())
        episodes.append({"seed": int(s), "steps": len(order), "collision": collision,
                         "offroad": offroad, "success_observed": bool(
                             flags["success"][order].any() and not collision and not offroad),
                         "first_failure_step": int(bad[0]) if len(bad) else None,
                         "teacher_interventions": int(inter[order].sum()),
                         "environment_interventions": int(flags["environment_safety_intervention"][order].sum())})
    # A hard presence gate cannot represent a nonzero target on absent-neighbor
    # frames, irrespective of network size. This is a label-fit bound, not a
    # causal failure attribution or a closed-loop performance metric.
    impossible = (~visible) & (abs(requested) > 1e-6)
    return {"samples": n, "episodes": episodes,
            "no_visible_neighbor": group(~visible), "visible_neighbor": group(visible),
            "teacher_intervention": group(inter),
            "teacher_no_intervention": group(~inter),
            "hard_gate_unrepresentable_steps": int(impossible.sum()),
            "hard_gate_mse_lower_bound_all_steps": float(np.sum(requested[~visible]**2)/n)}


def audit_run(root):
    import numpy as np
    root = Path(root)
    config = json.loads((root / "run_config.json").read_text(encoding="utf-8"))
    if config.get("split") != "authority_train":
        raise ValueError("only authority_train run directories are allowed")
    if config.get("base_model_sha256") != BASE or config.get("lateral_adapter_sha256") != LATERAL:
        raise ValueError("run is not bound to frozen v3.2 inputs")
    if config.get("stages") != list(STAGES):
        raise ValueError("unexpected stage list")
    count, iterations = config["seeds_per_stage"], config["iterations"]
    if type(count) is not int or type(iterations) is not int or min(count, iterations) < 1 or count * iterations * 5 > 1000:
        raise ValueError("invalid authority_train budget")
    reports, missing = [], []
    for i in range(iterations):
        for j, stage in enumerate(STAGES):
            path = root / f"iteration_{i}" / f"{stage}.npz"
            meta = path.with_suffix(".json")
            if not path.is_file() or not meta.is_file():
                missing.append(str(path.relative_to(root)))
                continue
            summary = json.loads(meta.read_text(encoding="utf-8"))
            if summary.get("status") != "complete" or summary.get("stage") != stage:
                raise ValueError(f"incomplete stage metadata: {path}")
            with np.load(path, allow_pickle=False) as data:
                start = 47000 + (i * 5 + j) * count
                if set(data["seed"].tolist()) != set(range(start, start + count)):
                    raise ValueError(f"stage seed mismatch: {path}")
                report = diagnose(data)
            reports.append({"iteration": i, "stage": stage, "data_sha256": sha(path),
                            "metadata_sha256": sha(meta), "mix_beta": summary["mix_beta"],
                            "environment_safety": summary["environment_safety"], **report})
    return {"status": "partial" if missing else "complete", "split": "authority_train",
            "scope": "collected training trajectories, not raw policy release performance",
            "run_config_sha256": sha(root / "run_config.json"),
            "training_seed": config.get("training_seed"), "missing": missing, "stages": reports}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    pre = sub.add_parser("preflight")
    pre.add_argument("--base-model", required=True)
    pre.add_argument("--lateral-adapter", required=True)
    audit = sub.add_parser("diagnose")
    audit.add_argument("--run", required=True)
    for cmd in (pre, audit):
        cmd.add_argument("--output")
    args = p.parse_args()
    result = preflight(args.base_model, args.lateral_adapter) if args.command == "preflight" else audit_run(args.run)
    payload = json.dumps(result, indent=2, allow_nan=False)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 2 if result["status"] in ("blocked", "partial") else 0


if __name__ == "__main__":
    sys.exit(main())
