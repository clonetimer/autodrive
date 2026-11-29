"""Read-only checkpoint byte audit. No model loading or simulator import."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/sota_r1_final_checkpoint_sources.json"
METHODS = ("ppo", "sac", "td3", "bc", "dagger", "sac_lag", "sac_pid", "egpo_adapted")
SEEDS = (101, 202, 303)
BUDGETS = (32000, 100000, 200000)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(stream):
    h = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(chunk)
    return h.hexdigest()


def key(row):
    return row["method"], row["budget"], row["lineage"]


def validate_sources(source):
    rows = [r for group in source["groups"].values() for r in group]
    expected = {(m, b, s) for m in METHODS for b in BUDGETS for s in SEEDS}
    expected |= {("r1", None, s) for s in SEEDS}
    require(len(rows) == len(expected) and {key(r) for r in rows} == expected,
            "incorrect candidate roster")
    require(len({r["artifact_id"] for r in rows}) == len(rows), "duplicate archive")
    return rows


def inspect_archive(path, row):
    with path.open("rb") as f:
        require(digest(f) == row["archive_sha256"], "archive SHA-256 mismatch")
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        require(len(names) == len(set(names)), "duplicate ZIP entries")
        weights = {}
        if row["method"] == "r1":
            for name, expected in row["expected_weights"].items():
                matches = [n for n in names if n.endswith("/experiments/r1_validation/models/" + name)
                           or n == "experiments/r1_validation/models/" + name]
                require(len(matches) == 1, "missing/ambiguous R1 weight: " + name)
                with z.open(matches[0]) as f:
                    require(digest(f) == expected, "R1 weight hash mismatch")
                weights[matches[0]] = expected
        else:
            receipts = []
            for n in names:
                if PurePosixPath(n).name != "result.json":
                    continue
                result = json.loads(z.read(n))
                if result.get("suites") and result.get("schema", "").startswith("sota_r1_") and result.get("method") == row["method"]:
                    receipts.append((n, result))
            require(len(receipts) == 1, "missing/ambiguous top-level training receipt")
            receipt_name, result = receipts[0]
            require(result.get("lineage", result.get("seed")) == row["lineage"], "lineage mismatch")
            require(result.get("actual_training_steps") == row["budget"], "budget mismatch")
            require(result.get("status") in ("development_comparison_complete", "development_evaluated_not_promoted"), "incomplete arm")
            require(result.get("final_accessed") is False and result.get("r1_holdout_accessed") is False,
                    "invalid holdout access flags")
            expected = result["model_sha256"]
            root = str(PurePosixPath(receipt_name).parent)
            prefix = "" if root == "." else root + "/"
            filename = "student.pt" if row["method"] in ("bc", "dagger") else "model.zip"
            for n in names:
                if n.startswith(prefix) and PurePosixPath(n).name == filename:
                    with z.open(n) as f:
                        if digest(f) == expected:
                            weights[n] = expected
            require(len(weights) == 1, "missing/ambiguous final checkpoint matching receipt")
        return {**row, "checkpoint_sha256": weights, "archive_verified": True,
                "model_loaded": False, "environment_created": False, "episode_executed": False}


def fetch(row, path):
    token = os.environ["GH_TOKEN"]
    repo = os.environ["GITHUB_REPOSITORY"]
    subprocess.run(["curl", "--silent", "--show-error", "--fail", "--location", "--retry", "3",
                    "-H", "Authorization: Bearer " + token,
                    "-H", "Accept: application/vnd.github+json",
                    "--output", str(path),
                    f"https://api.github.com/repos/{repo}/actions/artifacts/{row['artifact_id']}/zip"], check=True)


def aggregate(source, directory):
    expected = {key(r): r for r in validate_sources(source)}
    actual = {}
    for p in sorted(directory.rglob("checkpoint-*.json")):
        for row in json.loads(p.read_text())["rows"]:
            k = key(row)
            require(k in expected and k not in actual, "unexpected/duplicate checkpoint")
            require(all(row.get(field) == value for field, value in expected[k].items()),
                    "source provenance mismatch")
            require(row.get("archive_verified") is True and row.get("checkpoint_sha256"),
                    "unverified weights")
            require(all(row.get(f) is False for f in ("model_loaded", "environment_created", "episode_executed")),
                    "execution not permitted")
            actual[k] = row
    require(set(actual) == set(expected), "incomplete checkpoint audit")
    return {"schema": "sota_r1_checkpoint_byte_audit_v1", "checkpoint_count": len(actual),
            "rows": list(actual.values()), "final_accessed": False, "final_authorized": False,
            "evaluation_code_dependency_and_contrast_freeze_pending": True}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--group")
    mode.add_argument("--aggregate", type=Path)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    source = json.loads(SOURCE.read_text())
    validate_sources(source)
    if args.aggregate:
        report = aggregate(source, args.aggregate)
    else:
        rows = []
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "source.zip"
            for row in source["groups"][args.group]:
                fetch(row, path)
                rows.append(inspect_archive(path, row))
                path.unlink()
        report = {"group": args.group, "rows": rows, "final_accessed": False}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"verified": len(report["rows"]), "final_accessed": False}))


if __name__ == "__main__":
    main()
