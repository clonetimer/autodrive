"""SOTA-R1/10: shared inference-only loader and sealed-domain-safe smoke.

Only the already consumed development curve stage is executable here.
Final execution is deliberately not implemented/authorized in this entrypoint.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
import zipfile

from sota_final_checkpoint_audit import SOURCE, METHODS, validate_sources, inspect_archive, fetch, digest

SMOKE_METHODS = (*METHODS, "r1")
SMOKE_LINEAGE = 101
SMOKE_SEEDS = (64000, 64001, 64002)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def source_row(method):
    require(method in SMOKE_METHODS, "unregistered smoke method")
    rows = validate_sources(json.loads(SOURCE.read_text(encoding="utf-8")))
    return next(r for r in rows if r["method"] == method and r["lineage"] == SMOKE_LINEAGE
                and r["budget"] == (None if method == "r1" else 200000))


def smoke_spec():
    from run_sota_sb3 import eval_specs
    spec = eval_specs()["capability"][0]
    require(spec.name == "curve_tracking" and tuple(spec.seeds) == SMOKE_SEEDS,
            "smoke stage must be consumed development curve stage")
    return spec


def materialize(archive, destination, row):
    """Extract only the exact, independently hash-verified checkpoint bytes."""
    receipt = inspect_archive(archive, row)
    destination.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(archive) as z:
        for member, expected in receipt["checkpoint_sha256"].items():
            target = destination / PurePosixPath(member).name
            require(not target.exists(), "ambiguous checkpoint basename")
            with z.open(member) as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            with target.open("rb") as src:
                require(digest(src) == expected, "extracted checkpoint hash mismatch")
    return receipt


def verify_materialized(weights, receipt):
    row = source_row(receipt["method"])
    require(all(receipt.get(k) == v for k, v in row.items()), "source identity mismatch")
    require(receipt.get("archive_verified") is True, "unverified archive")
    expected = {PurePosixPath(k).name: v for k, v in receipt["checkpoint_sha256"].items()}
    required = {"base.pt", "curve.pt", "longitudinal.pt"} if row["method"] == "r1" else (
        {"student.pt"} if row["method"] in ("bc", "dagger") else {"model.zip"})
    require(set(expected) == required and {p.name for p in weights.iterdir()} == required,
            "unexpected extracted weight roster")
    if row["method"] == "r1":
        require(expected == row["expected_weights"], "R1 component identity mismatch")
    for name, h in expected.items():
        with (weights / name).open("rb") as f:
            require(digest(f) == h, "worker checkpoint hash mismatch")
    return expected


def build_agent(method, lineage, weights, hashes):
    """One raw action interface; no runtime teacher or assist."""
    import _bootstrap
    import numpy as np
    from run_sota_sb3 import model_class, verify_r1
    if method == "r1":
        from src.navigation.gated_longitudinal_adapter import GatedFactorizedDrivingAgent
        return GatedFactorizedDrivingAgent(*verify_r1(weights, lineage))
    if method in ("bc", "dagger"):
        from src.navigation.sota_imitation import load_actor
        from run_r1_curriculum_comparison import PAIRS
        agent, _ = load_actor(weights / "student.pt", lineage, method, PAIRS[lineage], 2)
        agent.policy = agent.net
        agent.fingerprint = hashes["student.pt"]
        return agent
    if method in ("ppo", "sac", "td3"):
        cls = model_class(method)
    elif method in ("sac_lag", "sac_pid"):
        from src.agents.sota_pid_sac import CostAwareSAC
        cls = CostAwareSAC
    elif method == "egpo_adapted":
        from src.agents.sota_pid_sac import EGPOCostAwareSAC
        cls = EGPOCostAwareSAC
    else:
        raise ValueError("unregistered loader")
    model = cls.load(weights / "model.zip", device="cpu")

    class Agent:
        policy = model.policy
        fingerprint = hashes["model.zip"]
        def reset(self):
            pass
        def predict(self, obs, deterministic=True):
            action, _ = model.predict(obs, deterministic=deterministic)
            return np.asarray(action, np.float32)

    return Agent()


def worker(method, weights, receipt_path, output):
    import _bootstrap
    from run_sota_sb3 import config
    from src.evaluation.learned_adapter_evaluator import evaluate
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    require(receipt["method"] == method, "worker method mismatch")
    hashes = verify_materialized(weights, receipt)
    spec = smoke_spec()
    agent = build_agent(method, SMOKE_LINEAGE, weights, hashes)
    cfg = config(SMOKE_LINEAGE, spec.metadrive_map, spec.traffic_density, spec.target_speed, spec.max_steps)
    evaluate(lambda name, seed: agent, cfg, list(SMOKE_SEEDS), output=output,
             label="sota_final_runner_dev_smoke:" + method)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


def run_smoke(method, output):
    from run_sota_sb3 import verify_eval
    from summarize_r1_rebuild import score
    output = output.resolve()
    require(not output.exists() or not any(output.iterdir()), "choose empty output")
    output.mkdir(parents=True, exist_ok=True)
    row = source_row(method)
    spec = smoke_spec()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive = root / "source.zip"
        weights = root / "weights"
        fetch(row, archive)
        receipt = materialize(archive, weights, row)
        path = output / "checkpoint.json"
        path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        stage = output / "stage"
        stage.mkdir()
        cmd = [sys.executable, str(Path(__file__).resolve()), "--worker", "--method", method,
               "--weights", str(weights), "--receipt", str(path), "--output", str(stage)]
        env = {**os.environ, "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
        env.pop("GH_TOKEN", None)
        with (output / "worker.log").open("w", encoding="utf-8") as log:
            subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=env,
                           check=True, timeout=300)
        rows = verify_eval(stage, spec)
        with (stage / "evaluation.json").open("rb") as f:
            evaluation_hash = digest(f)
        with (stage / "failure_traces.json").open("rb") as f:
            failure_hash = digest(f)
        report = dict(schema="sota_r1_final_runner_dev_smoke_v1", status="complete",
                      method=method, budget=row["budget"], lineage=SMOKE_LINEAGE,
                      source=receipt, spec=spec.to_dict(), episodes=rows, metrics=score(rows),
                      evaluation_sha256=evaluation_hash, failure_sha256=failure_hash,
                      new_training_steps=0, runtime_assists=False, final_accessed=False,
                      r1_holdout_accessed=False)
        (output / "smoke.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({k: report[k] for k in ("method", "status", "metrics", "final_accessed")}))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--worker", action="store_true")
    p.add_argument("--method", choices=SMOKE_METHODS, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--weights", type=Path)
    p.add_argument("--receipt", type=Path)
    a = p.parse_args()
    if a.worker:
        require(a.weights is not None and a.receipt is not None, "worker inputs required")
        worker(a.method, a.weights, a.receipt, a.output)
    else:
        require(a.weights is None and a.receipt is None, "smoke must fetch pinned archive")
        run_smoke(a.method, a.output)


if __name__ == "__main__":
    main()
