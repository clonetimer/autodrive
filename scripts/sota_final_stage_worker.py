"""Stage execution worker; final execution remains disabled pending separate authorization.

The development smoke traverses the same archive, worker and raw receipt path,
with an exact previously consumed scenario roster. No training or fallback.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tempfile

from sota_final_checkpoint_audit import ROOT, SOURCE, fetch, digest, require, validate_sources, key
from sota_final_execution_contract import (FREEZE, PROVENANCE, make_plan, git_tree, object_hash)
from sota_final_input_freeze import read_verified_zip
from sota_final_provenance_audit import verify_runtime
from sota_final_receipts import validate_stage
from sota_final_runner_smoke import materialize, build_agent, smoke_spec

# The manual workflow supplies this only after its protected environment gate.
# The digest is a binding, not a signature or an independent identity proof.
FINAL_APPROVAL_ENV = "SOTA_R1_WORKFLOW_APPROVED_DIGEST"
DEV_ROSTER = {"r1": (None, 101), "bc": (100000, 202), "sac": (32000, 303)}


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, data):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")


def trusted_plan():
    with tempfile.TemporaryDirectory() as tmp:
        f, v = Path(tmp)/"freeze.zip", Path(tmp)/"provenance.zip"
        fetch(FREEZE, f)
        fetch(PROVENANCE, v)
        return make_plan(read_verified_zip(f, FREEZE, "sota_final_input_pre_freeze.json"),
                         read_verified_zip(v, PROVENANCE, "sota_final_provenance.json"),
                         read(SOURCE), git_tree())


def authorization_envelope(plan):
    return dict(schema="sota_r1_final_authorization_v1", decision="authorize_fixed_roster",
                plan_sha256=object_hash(plan), source_tree=plan["source_tree"],
                runtime_sha256=plan["runtime"]["pip_freeze_sha256"],
                manifest_sha256=plan["manifest_sha256"], planned_arms=75,
                planned_stage_jobs=675, planned_rollouts=45000,
                new_training_steps=0, runtime_assists=False, r1_holdout_accessed=False)


def verify_authorization(plan, authorization, independent_digest):
    require(isinstance(independent_digest, str) and len(independent_digest) == 64
            and all(c in "0123456789abcdef" for c in independent_digest),
            "independent authorization digest required")
    require(authorization == authorization_envelope(plan)
            and object_hash(authorization) == independent_digest, "authorization binding mismatch")


def select_task(plan, mode, arm_id, stage_id=None, authorization=None, independent_digest=None):
    require(plan["source_tree"] == git_tree(), "execution source tree mismatch")
    require(plan["final_accessed"] is False and plan["final_authorized"] is False,
            "expected sealed plan")
    matches = [a for a in plan["arms"] if a["arm_id"] == arm_id]
    require(len(matches) == 1, "unknown arm")
    arm = matches[0]
    require(object_hash(arm["candidate"]) == arm["candidate_sha256"], "candidate binding mismatch")
    if mode == "final":
        require(independent_digest is not None and
                os.environ.get(FINAL_APPROVAL_ENV) == independent_digest,
                "final execution disabled without workflow approval")
        verify_authorization(plan, authorization, independent_digest)
        stages = [s for s in arm["stages"] if s["stage_id"] == stage_id]
        require(len(stages) == 1, "unknown final stage")
        stage = stages[0]
        require(object_hash(stage["spec"]) == stage["spec_sha256"], "spec binding mismatch")
        require(all(65000 <= s <= 65599 for s in stage["spec"]["seeds"]), "wrong final domain")
    else:
        require(mode == "development" and authorization is None and independent_digest is None
                and stage_id is None, "development mode cannot accept final authorization or stage")
        require(DEV_ROSTER.get(arm["method"]) == (arm["budget"], arm["lineage"]),
                "unregistered development worker arm")
        spec = smoke_spec().to_dict()
        require(spec["seeds"] == [64000, 64001, 64002], "wrong development domain")
        stage = dict(stage_id=arm_id+"--dev-curve", spec=spec, spec_sha256=object_hash(spec))
    return arm, stage


def check_runtime(plan):
    # Source provenance is not just a user-provided string.
    subprocess.run(["git", "diff", "--quiet", "HEAD", "--"], cwd=ROOT, check=True)
    require(git_tree() == plan["source_tree"], "wrong source tree")
    lock = subprocess.check_output([sys.executable, "-m", "pip", "freeze"], text=True)
    version = subprocess.check_output([sys.executable, "--version"], text=True)
    verify_runtime(plan["runtime"], lock, version)
    for name, field in (("metadrive_simulator-0.4.3-py3-none-any.whl", "metadrive_wheel_sha256"),
                        ("assets.zip", "assets_sha256")):
        with (ROOT/"external/r1-inputs"/name).open("rb") as f:
            require(digest(f) == plan["runtime"][field], "runtime asset hash mismatch")


def verify_weights(weights, candidate):
    names = {PurePosixPath(k).name: h for k, h in candidate["checkpoint_sha256"].items()}
    method = candidate["method"]
    expected = {"base.pt", "curve.pt", "longitudinal.pt"} if method == "r1" else (
        {"student.pt"} if method in ("bc", "dagger") else {"model.zip"})
    require(len(names) == len(candidate["checkpoint_sha256"])
            and set(names) == expected and {p.name for p in weights.iterdir()} == expected,
            "unexpected extracted weights")
    if method == "r1":
        require(names == candidate["expected_weights"], "R1 component identity mismatch")
    for name, h in names.items():
        require(not (weights/name).is_symlink(), "symlink checkpoint")
        with (weights/name).open("rb") as f:
            require(digest(f) == h, "worker checkpoint hash mismatch")
    return names


def worker(task_path, weights, output):
    task = read(task_path)
    plan = task["plan"]
    arm, stage = select_task(plan, task["mode"], task["arm_id"], task["stage_id"],
                             task["authorization"], task["independent_digest"])
    check_runtime(plan)
    hashes = verify_weights(weights, arm["candidate"])
    # No simulator import before source/runtime/domain/checkpoint checks.
    import _bootstrap
    from run_sota_sb3 import config
    from src.evaluation.learned_adapter_evaluator import evaluate
    spec = stage["spec"]
    agent = build_agent(arm["method"], arm["lineage"], weights, hashes)
    cfg = config(arm["lineage"], spec["metadrive_map"], spec["traffic_density"],
                 spec["target_speed"], spec["max_steps"])
    evaluate(lambda name, seed: agent, cfg, spec["seeds"], output=output,
             label="sota_stage_worker:"+stage["stage_id"])
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


def run_stage(plan, mode, arm_id, output, stage_id=None, authorization=None, independent_digest=None):
    arm, stage = select_task(plan, mode, arm_id, stage_id, authorization, independent_digest)
    check_runtime(plan)
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    source = next(r for r in validate_sources(read(SOURCE)) if key(r) == key(arm))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        archive, weights, task_path = root/"source.zip", root/"weights", root/"task.json"
        fetch(source, archive)
        require(materialize(archive, weights, source) == arm["candidate"],
                "archive differs from frozen candidate")
        write(task_path, dict(plan=plan, mode=mode, arm_id=arm_id, stage_id=stage_id,
                              authorization=authorization, independent_digest=independent_digest))
        env = {**os.environ, "OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
        env.pop("GH_TOKEN", None)
        env.pop("GITHUB_TOKEN", None)
        with (output/"worker.log").open("x", encoding="utf-8") as log:
            subprocess.run([sys.executable, str(Path(__file__).resolve()), "--worker",
                            "--task", str(task_path), "--weights", str(weights),
                            "--output", str(output)], env=env, stdout=log,
                           stderr=subprocess.STDOUT, check=True, timeout=3600)
    receipt = validate_stage(output, stage["spec"], arm["lineage"])
    binding = dict(schema=("sota_r1_final_stage_execution_v1" if mode == "final"
                           else "sota_r1_development_stage_execution_v1"), status="complete",
                   plan_sha256=object_hash(plan), authorization_sha256=independent_digest,
                   arm_id=arm_id, stage_id=stage["stage_id"], source_tree=plan["source_tree"],
                   candidate_sha256=arm["candidate_sha256"],
                   checkpoint_sha256=arm["candidate"]["checkpoint_sha256"],
                   runtime_sha256=plan["runtime"]["pip_freeze_sha256"],
                   spec_sha256=stage["spec_sha256"], raw_sha256=receipt["sha256"],
                   new_training_steps=0, runtime_assists=False, r1_holdout_accessed=False,
                   final_accessed=mode == "final")
    write(output/"execution.json", binding)
    print(json.dumps(dict(binding, rollouts=len(receipt["episodes"]))))
    return binding


def main():
    p = argparse.ArgumentParser(description=__doc__)
    modes = p.add_mutually_exclusive_group(required=True)
    modes.add_argument("--development", choices=DEV_ROSTER)
    modes.add_argument("--worker", action="store_true")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--task", type=Path)
    p.add_argument("--weights", type=Path)
    a = p.parse_args()
    if a.worker:
        require(a.task is not None and a.weights is not None, "worker inputs required")
        worker(a.task, a.weights, a.output)
    else:
        require(a.task is None and a.weights is None, "development must fetch pinned inputs")
        budget, lineage = DEV_ROSTER[a.development]
        run_stage(trusted_plan(), "development",
                  f"{a.development}-{budget or 'frozen'}-{lineage}", a.output)


if __name__ == "__main__":
    main()
