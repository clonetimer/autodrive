"""Fixed SOTA-R1 scheduling and raw result collection; no simulator invocation.

The execution authorization is intentionally separate. This module cannot
open the final domain; it only enumerates the predeclared scenario keys.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from sota_final_checkpoint_audit import ROOT, SOURCE, key, require, fetch
from sota_final_input_freeze import read_verified_zip
from sota_final_provenance_audit import FREEZE, SMOKE, candidate_index
from sota_final_protocol import build_manifest
from sota_final_receipts import validate_stage, analyze

PROVENANCE = dict(artifact_id=15314531283,
                  archive_sha256="b8c66f629f2ef0cccc967b577e3b29ad5473a76c21c3d8239c6feac77fc7c698")


def object_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def git_tree():
    return subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"],
                                   cwd=ROOT, text=True).strip()


def make_plan(frozen, provenance, source, tree):
    rows = candidate_index(frozen, source)
    require(provenance["schema"] == "sota_r1_read_only_provenance_v1"
            and provenance["freeze"] == FREEZE and provenance["smoke"] == SMOKE
            and provenance["candidate_count"] == 75
            and provenance["audited_smoke_arms"] == 9
            and provenance["audited_existing_rollouts"] == 27
            and provenance["runtime_sha256"] == frozen["runtime"]["pip_freeze_sha256"]
            and provenance["new_rollouts"] == provenance["new_training_steps"] == 0
            and provenance["final_accessed"] is False
            and provenance["final_authorized"] is False, "invalid provenance envelope")
    manifest = build_manifest()
    specs = [spec for suite in ("capability", "interaction")
             for spec in manifest[suite]["stages"]]
    arms = []
    for method, budget, lineage in sorted(rows, key=lambda k: (k[0], k[1] or 0, k[2])):
        candidate = rows[(method, budget, lineage)]
        arm_id = f"{method}-{budget or 'frozen'}-{lineage}"
        stages = [dict(stage_id=f"{arm_id}--{spec['name']}", spec=spec,
                       spec_sha256=object_hash(spec)) for spec in specs]
        arms.append(dict(arm_id=arm_id, method=method, budget=budget,
                         lineage=lineage, candidate=candidate,
                         candidate_sha256=object_hash(candidate), stages=stages))
    require(len(arms) == len({a["arm_id"] for a in arms}) == 75, "invalid arm roster")
    stage_ids = [s["stage_id"] for a in arms for s in a["stages"]]
    require(len(stage_ids) == len(set(stage_ids)) == 675, "invalid stage roster")
    require(sum(len(s["spec"]["seeds"]) for a in arms for s in a["stages"]) == 45000,
            "invalid planned rollout count")
    return dict(schema="sota_r1_execution_contract_v1", source_tree=tree,
                freeze=FREEZE, provenance=PROVENANCE, manifest=manifest,
                manifest_sha256=object_hash(manifest), runtime=frozen["runtime"],
                contrasts=frozen["proposed_contrasts"], arms=arms,
                planned_arms=75, planned_stage_jobs=675, planned_rollouts=45000,
                new_rollouts=0, final_accessed=False, final_authorized=False)


def collect(plan, directory, authorization_sha256):
    """Read-only collection of original raw results, never a fallback evaluator.

    The caller must supply the separately frozen authorization digest. That
    authorization must be validated by the future execution workflow; this
    function only binds results to it, not grant permission.
    """
    require(isinstance(authorization_sha256, str) and len(authorization_sha256) == 64
            and all(c in "0123456789abcdef" for c in authorization_sha256),
            "authorization digest required")
    directory = Path(directory)
    require(plan["manifest"] == build_manifest(), "manifest changed")
    plan_hash = object_hash(plan)
    expected = {a["arm_id"]: a for a in plan["arms"]}
    folders = {p.name: p for p in directory.iterdir()}
    require(set(folders) == set(expected) and all(p.is_dir() for p in folders.values()),
            "missing or extra arm directories")
    arms = []
    for arm_id, arm in expected.items():
        root = folders[arm_id]
        stage_folders = {p.name: p for p in root.iterdir()}
        require(set(stage_folders) == {s["stage_id"] for s in arm["stages"]}
                and all(p.is_dir() for p in stage_folders.values()), "missing or extra stage directories")
        receipts = []
        for stage in arm["stages"]:
            path = stage_folders[stage["stage_id"]]
            meta = json.loads((path/"execution.json").read_text(encoding="utf-8"))
            receipt = validate_stage(path, stage["spec"], arm["lineage"])
            binding = dict(schema="sota_r1_final_stage_execution_v1", status="complete",
                           plan_sha256=plan_hash, authorization_sha256=authorization_sha256,
                           arm_id=arm_id, stage_id=stage["stage_id"],
                           source_tree=plan["source_tree"],
                           candidate_sha256=arm["candidate_sha256"],
                           checkpoint_sha256=arm["candidate"]["checkpoint_sha256"],
                           runtime_sha256=plan["runtime"]["pip_freeze_sha256"],
                           spec_sha256=stage["spec_sha256"], raw_sha256=receipt["sha256"],
                           new_training_steps=0, runtime_assists=False,
                           r1_holdout_accessed=False, final_accessed=True)
            require(meta == binding, "stage execution binding mismatch")
            receipts.append(receipt)
        arms.append(dict(method=arm["method"], budget=arm["budget"],
                         lineage=arm["lineage"], stages=receipts))
    result = analyze(arms, plan["manifest"])
    return dict(result, plan_sha256=plan_hash, authorization_sha256=authorization_sha256)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--plan-only", action="store_true", required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        f, v = Path(tmp)/"freeze.zip", Path(tmp)/"provenance.zip"
        fetch(FREEZE, f)
        fetch(PROVENANCE, v)
        frozen = read_verified_zip(f, FREEZE, "sota_final_input_pre_freeze.json")
        provenance = read_verified_zip(v, PROVENANCE, "sota_final_provenance.json")
        plan = make_plan(frozen, provenance, json.loads(SOURCE.read_text()), git_tree())
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(plan, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({k: plan[k] for k in ("source_tree", "planned_arms",
                     "planned_stage_jobs", "planned_rollouts", "new_rollouts",
                     "final_accessed", "final_authorized")}))
    print("plan_sha256=" + object_hash(plan))


if __name__ == "__main__":
    main()
