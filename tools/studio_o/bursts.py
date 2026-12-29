"""Describe the >5 m/s³ samples in exposure.py without changing the score."""

import argparse
import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_k.diagnostics import read
from tools.studio_m.compare import jerk


def count(rows):
    values = jerk(rows)
    peaks = []
    last = -2
    phases = Counter()
    changes = Counter()
    for i, x in enumerate(values):
        if x is None or x <= 5:
            continue
        phases[rows[i][14]] += 1
        speed_delta = rows[i + 1][1] - 2 * rows[i][1] + rows[i - 1][1]
        changes[
            "rising_acceleration" if speed_delta > 0 else "falling_acceleration"
        ] += 1
        if i != last + 1:
            peaks.append([i, 0, i, x])
        p = peaks[-1]
        p[1] += 1
        if x > p[3]:
            p[2:] = [i, x]
        last = i
    return {
        "runs": len(peaks),
        "longest": max((p[1] for p in peaks), default=0),
        "peak": max(peaks, key=lambda p: p[3], default=None),
        "phases": dict(sorted(phases.items())),
        "direction": dict(changes),
        "over_5": sum(phases.values()),
    }


def inspect(job):
    path, expected = job
    if sha256(path.read_bytes()).hexdigest() != expected["sha256"]:
        raise ValueError(path)
    out = count(read(path)["rows"])
    if out["over_5"] != expected["over_5"]:
        raise ValueError("Mismatch with exposure.py")
    return out


def report(root, scope, workers):
    doc = ROOT / "docs/development/R23O"
    data = json.loads((doc / (scope + ".json")).read_bytes())[scope]
    o = root / "round_o23"
    folders = (
        {"n": root / "round_n23"}
        if scope == "known"
        else {"n": o / "reference", "matched": o / "matched"}
    )
    folders["o"] = o
    # Include every road, including duplicates. Only read identical bytes once.
    jobs = {}
    for k, arms in data["pairs"].items():
        for arm, item in arms.items():
            entry = (folders[arm] / (k + ".json.gz"), item)
            jobs[item["sha256"]] = entry
    with ProcessPoolExecutor(max_workers=workers) as pool:
        measured = dict(zip(jobs, pool.map(inspect, jobs.values()), strict=True))
    pairs = {
        k: {arm: measured[item["sha256"]] for arm, item in arms.items()}
        for k, arms in data["pairs"].items()
    }
    totals = {}
    for arm in folders:
        values = [pair[arm] for pair in pairs.values()]
        agg = {
            field: sum((Counter(row[field]) for row in values), Counter())
            for field in ("phases", "direction")
        }
        totals[arm] = {
            **agg,
            "runs": sum(row["runs"] for row in values),
            "longest": max(row["longest"] for row in values),
            "over_5": sum(row["over_5"] for row in values),
        }
        assert totals[arm]["over_5"] == data["totals"][arm]["over_5"]
    return {"pairs": pairs, "totals": totals}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("scope", choices=("known", "blind"))
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    print(
        json.dumps(
            report(args.root, args.scope, args.workers), allow_nan=False, indent=2
        )
    )
