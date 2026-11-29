"""Read-only integration audit on the nine existing real runner smoke artifacts.

No simulator invocation, training, or access to final/R1 holdout scenarios.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import tempfile
import zipfile
from sota_final_checkpoint_audit import SOURCE, METHODS, key, require, fetch, digest, validate_sources
from sota_final_input_freeze import SMOKE, read_verified_zip
from sota_final_receipts import validate_stage

FREEZE = dict(artifact_id=15310590112, archive_sha256="b2300324956016292b1b93db6ff862cd34ba39901a5934148fd73a4407d1fa99")
PINS = {
    "egpo_adapted": (15307485019, "ff2ee753d4385af627c639dfa49c049cb3e7ca9393e17ccf5bbdab167b3a9efd"),
    "bc": (15307410091, "19ed8d0d486b6ec50335141938fe2a4b5b7216694770ef4d9e0f3e9b58fc8cb8"),
    "td3": (15307395324, "97fa501fbdbb2555661cd62e013179a4dabe768c31b753c3813ab0096aac734b"),
    "sac_lag": (15307165742, "adddefe985452f14e1247df5acbe4f2e412a66222d6e9a70a5ae3b768e2ba16d"),
    "r1": (15307012557, "bc86f1f7012f7b162854df746120c676e416b309f5ae979b2d5c30b5f271b6b8"),
    "ppo": (15306698712, "85e0e8457a8c4fbef183ac0ad11d64841543e5e9f45b808c647eb5c738df81c8"),
    "dagger": (15306639048, "620619b9d99463944f630559ac34e2ae90d5b863bffd9d760fd87918789e7f98"),
    "sac_pid": (15306544891, "7869210730ddfcf97c8d0f5348cea4158552ceecbceac1de4d99c50fdd21cd0b"),
    "sac": (15306214549, "e367f4fd94377e06641427e20d24d13820d6df4b9a935d11430b80b347869406"),
}


def candidate_index(frozen, source):
    expected = {key(r): r for r in validate_sources(source)}
    require(frozen["schema"] == "sota_r1_final_input_pre_freeze_v1"
            and frozen["candidate_count"] == 75 and frozen["planned_rollouts"] == 45000
            and frozen["new_rollouts"] == 0 and frozen["final_accessed"] is False
            and frozen["final_authorized"] is False, "incorrect freeze envelope")
    rows = {key(r): r for r in frozen["candidates"]}
    require(len(frozen["candidates"]) == len(rows) == 75 and set(rows) == set(expected),
            "incorrect frozen roster")
    for k, row in rows.items():
        require(all(row.get(f) == v for f, v in expected[k].items())
                and row["archive_verified"] is True and bool(row["checkpoint_sha256"]),
                "incorrect frozen candidate")
    return rows


def verify_runtime(runtime, lock, version):
    require(lock == runtime["pip_freeze"] and version.strip() == runtime["python_version"]
            and hashlib.sha256(lock.encode()).hexdigest() == runtime["pip_freeze_sha256"],
            "runtime lock mismatch")


def member(z, name):
    matches = [n for n in z.namelist() if PurePosixPath(n).name == name]
    require(len(matches) == 1, "missing/ambiguous member: " + name)
    return z.read(matches[0])


def audit_arm(path, pin, method, frozen, expected, old):
    with path.open("rb") as f:
        require(digest(f) == pin["archive_sha256"], "smoke archive hash mismatch")
    with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory() as tmp:
        require(len(z.namelist()) == len(set(z.namelist())), "duplicate ZIP entries")
        smoke = json.loads(member(z, "smoke.json"))
        receipt = json.loads(member(z, "checkpoint.json"))
        require(smoke == old and receipt == smoke["source"] == expected,
                "runner checkpoint provenance mismatch")
        require(smoke["method"] == method and smoke["lineage"] == 101
                and smoke["status"] == "complete" and smoke["new_training_steps"] == 0
                and all(smoke[f] is False for f in
                        ("runtime_assists", "final_accessed", "r1_holdout_accessed")),
                "invalid smoke identity")
        verify_runtime(frozen["runtime"], member(z, "pip-freeze.txt").decode(),
                       member(z, "python-version.txt").decode())
        spec = smoke["spec"]
        require(spec["name"] == "curve_tracking" and spec["seeds"] == [64000,64001,64002],
                "only consumed development stage allowed")
        root = Path(tmp)
        for name in ("evaluation.json", "evaluation.complete.json", "failure_traces.json"):
            (root / name).write_bytes(member(z, name))
        stage = validate_stage(root, spec, 101)
        require(stage["sha256"]["evaluation.json"] == smoke["evaluation_sha256"]
                and stage["sha256"]["failure_traces.json"] == smoke["failure_sha256"],
                "original stage hash mismatch")
        # The previous smoke receipt lacks only the derived catastrophic field.
        require([{k:v for k,v in e.items() if k != "catastrophic"} for e in stage["episodes"]]
                == smoke["episodes"], "original episode content mismatch")
        return dict(method=method, lineage=101, budget=expected["budget"], pin=pin,
                    checkpoint_sha256=expected["checkpoint_sha256"], stage=stage)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        f, s = root/"freeze.zip", root/"smoke.zip"
        fetch(FREEZE, f)
        fetch(SMOKE, s)
        frozen = read_verified_zip(f, FREEZE, "sota_final_input_pre_freeze.json")
        old = read_verified_zip(s, SMOKE, "sota_final_runner_smoke_matrix.json")
        rows = candidate_index(frozen, json.loads(SOURCE.read_text()))
        require(set(PINS) == set(old["arms"]) == set(METHODS) | {"r1"}, "incomplete smoke roster")
        results = []
        for method, (aid, h) in PINS.items():
            pin = dict(artifact_id=aid, archive_sha256=h)
            path = root/"arm.zip"
            fetch(pin, path)
            results.append(audit_arm(path, pin, method, frozen,
                           rows[(method, None if method == "r1" else 200000, 101)],
                           old["arms"][method]))
            path.unlink()
        report = dict(schema="sota_r1_read_only_provenance_v1", freeze=FREEZE,
                      smoke=SMOKE, candidate_count=len(rows), audited_smoke_arms=len(results),
                      audited_existing_rollouts=sum(len(x["stage"]["episodes"]) for x in results),
                      runtime_sha256=frozen["runtime"]["pip_freeze_sha256"], arms=results,
                      new_rollouts=0, new_training_steps=0, final_accessed=False,
                      final_authorized=False)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k != "arms"}))


if __name__ == "__main__":
    main()
