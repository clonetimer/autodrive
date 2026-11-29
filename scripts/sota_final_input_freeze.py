"""SOTA-R1 pre-freeze: independently bind prior byte-audit and smoke receipts.
Read-only: never loads models, runs environments, or authorizes final execution.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import tempfile
import zipfile

from sota_final_checkpoint_audit import SOURCE, METHODS, SEEDS, BUDGETS, validate_sources, key, fetch, digest, require

CHECKPOINT = {"artifact_id": 15304965747, "archive_sha256": "ba2cd57aeecc887c8b37f1c4b766914c49b50121e70e8f28bec23bca27b929b0"}
SMOKE = {"artifact_id": 15306828768, "archive_sha256": "14d8486e7621cfb94a52ac0e16d819c3d80917538fe361cacde16e19ce65ae92"}


def read_verified_zip(path, pin, filename):
    with path.open("rb") as f:
        require(digest(f) == pin["archive_sha256"], "input archive hash mismatch")
    with zipfile.ZipFile(path) as z:
        matches = [n for n in z.namelist() if PurePosixPath(n).name == filename]
        require(len(matches) == 1, "missing or ambiguous input receipt")
        return json.loads(z.read(matches[0]))


def freeze_inputs(source, audit, smoke):
    expected = {key(r): r for r in validate_sources(source)}
    require(audit.get("schema") == "sota_r1_checkpoint_byte_audit_v1"
            and audit.get("checkpoint_count") == 75
            and audit.get("final_accessed") is False and audit.get("final_authorized") is False,
            "invalid checkpoint audit envelope")
    rows = {}
    for row in audit["rows"]:
        k = key(row)
        require(k in expected and k not in rows, "unexpected or duplicate candidate")
        require(all(row.get(f) == v for f, v in expected[k].items()), "candidate provenance mismatch")
        require(row.get("archive_verified") is True and all(row.get(f) is False for f in
                ("model_loaded", "environment_created", "episode_executed")), "invalid checkpoint evidence")
        hashes = row["checkpoint_sha256"]
        names = {PurePosixPath(p).name: h for p, h in hashes.items()}
        required = {"base.pt", "curve.pt", "longitudinal.pt"} if k[0] == "r1" else (
            {"student.pt"} if k[0] in ("bc", "dagger") else {"model.zip"})
        require(set(names) == required and len(names) == len(hashes)
                and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in names.values()), "invalid checkpoint hashes")
        if k[0] == "r1":
            require(names == row["expected_weights"], "R1 hash mismatch")
        rows[k] = row
    require(set(rows) == set(expected), "incomplete candidate roster")
    require(smoke.get("schema") == "sota_r1_final_runner_smoke_matrix_v1"
            and smoke.get("unique_development_cases") == 3 and smoke.get("total_rollouts") == 27
            and smoke.get("new_training_steps") == 0 and smoke.get("final_accessed") is False,
            "invalid smoke envelope")
    require(set(smoke["arms"]) == set(METHODS) | {"r1"}, "incomplete smoke roster")
    for method, arm in smoke["arms"].items():
        row = rows[(method, None if method == "r1" else 200000, 101)]
        require(arm.get("method") == method and arm.get("status") == "complete"
                and arm.get("lineage") == 101 and arm.get("budget") == row["budget"]
                and arm.get("new_training_steps") == 0
                and all(arm.get(f) is False for f in ("runtime_assists", "final_accessed", "r1_holdout_accessed")),
                "invalid smoke arm")
        require(all(arm["source"].get(f) == v for f, v in row.items()), "smoke checkpoint differs from audit")
        require(sorted(e["seed"] for e in arm["episodes"]) == [64000, 64001, 64002],
                "unexpected smoke seeds")
    lock = smoke["pip_freeze"]
    version = smoke["python_version"]
    require(version == "Python 3.11.18" and isinstance(lock, str) and lock.strip(), "missing runtime lock")
    # pip freeze uses distribution metadata names, e.g. stable_baselines3.
    # PEP 503 canonicalization changes spelling only, never the pinned version.
    pins = {"stable-baselines3": {"2.7.1"}, "numpy": {"1.26.4"},
            "gymnasium": {"1.2.3"}, "torch": {"2.5.1", "2.5.1+cpu"}}
    found = {}
    for line in lock.splitlines():
        name, sep, value = line.strip().partition("==")
        canonical = re.sub(r"[-_.]+", "-", name).lower()
        if canonical in pins:
            require(sep == "==" and canonical not in found,
                    "invalid or duplicate runtime pin: " + canonical)
            found[canonical] = value
    for name, versions in pins.items():
        require(found.get(name) in versions, "runtime pin mismatch: " + name)
    return {
        "schema": "sota_r1_final_input_pre_freeze_v1",
        "sources": {"checkpoint": CHECKPOINT, "smoke": SMOKE},
        "candidates": [rows[k] for k in sorted(rows, key=lambda k: (k[0], k[1] or 0, k[2]))],
        "candidate_count": 75, "planned_scenarios": 600, "planned_rollouts": 45000,
        "runtime": {"python_version": version, "pip_freeze": lock,
                    "pip_freeze_sha256": hashlib.sha256(lock.encode()).hexdigest(),
                    "metadrive_wheel_sha256": "c6f8a42baac939a0af53a8e1cd9d48ec2bf0051917e7c19083e156a6506493d9",
                    "assets_sha256": "4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9"},
        "proposed_contrasts": {"primary": [{"reference": "r1", "comparator": m, "budget": 200000}
                                           for m in METHODS],
                               "secondary": [{"reference": "r1", "comparator": m, "budget": b}
                                             for m in METHODS for b in BUDGETS if b != 200000],
                               "paired_on": "scenario_seed", "retain_lineages": list(SEEDS),
                               "ci": "95% scenario-cluster bootstrap", "r1_budget_equivalent": False},
        "evaluation_code_freeze_pending": True, "statistical_implementation_freeze_pending": True,
        "final_accessed": False, "final_authorized": False, "new_rollouts": 0,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        checkpoint, smoke = root / "checkpoint.zip", root / "smoke.zip"
        fetch(CHECKPOINT, checkpoint)
        fetch(SMOKE, smoke)
        result = freeze_inputs(json.loads(SOURCE.read_text()),
                               read_verified_zip(checkpoint, CHECKPOINT, "sota_final_checkpoint_byte_audit.json"),
                               read_verified_zip(smoke, SMOKE, "sota_final_runner_smoke_matrix.json"))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("candidate_count", "planned_rollouts", "new_rollouts",
                     "final_accessed", "final_authorized")}))
    print("pip_freeze_sha256=" + result["runtime"]["pip_freeze_sha256"])


if __name__ == "__main__":
    main()
