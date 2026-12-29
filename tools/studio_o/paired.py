"""Summarize physical trials without excluding failed coverage or driving cases."""

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_k.paired import aggregate, compact, read
from tools.studio_n.exposure import inspect, totals

DOCS = ROOT / "docs/development/R23N"


def compare(score, exposure):
    metrics = compact(score)
    waits = exposure["return_delay_ticks"]
    metrics.update(
        rear_gap_m=score["rear_gap_m"],
        quick=sum(t < 150 for t in waits),
        within_30=sum(t < 300 for t in waits),
        **exposure,
    )
    return metrics


def pool(group):
    result = aggregate(group)
    result.update(totals(group))
    result["rear_min"] = min(
        (s["rear_gap_m"] for s in group if s["rear_gap_m"] is not None), default=None
    )
    result["within_30"] = sum(s["within_30"] for s in group)
    return result


def report(folder, scope="all", workers=2):
    reg = read(folder / "regression.json")
    known = reg["inputs"]["roads"]
    old = read(DOCS / "summary.json")
    assert set(old) == set(known)
    baseline = (
        read(DOCS / "known-exposure.json")["pairs"]
        | read(DOCS / "blind-exposure.json")["pairs"]
    )
    assert set(baseline) == set(known)
    result = {}
    cohorts = {}
    if scope != "blind":
        cohorts["known"] = (known, {"n": (None, old), "o": (folder, reg["results"])})
    if scope != "known":
        fresh = read(folder / "manifest.json")["inputs"]["roads"]
        assert not fresh.keys() & known.keys()
        ref = folder / "reference"
        control = folder / "matched"
        arms = {
            "n": (ref, read(ref / "summary.json")),
            "matched": (control, read(control / "summary.json")),
            "o": (folder, read(folder / "summary.json")),
        }
        assert set(fresh) == set(arms["n"][1]) == set(arms["matched"][1])
        cohorts["blind"] = (fresh, arms)
    with ProcessPoolExecutor(max_workers=workers) as executor:
        for name, (cases, arms) in cohorts.items():
            measurements = {}
            for label, (path, records) in arms.items():
                if path is None:
                    measurements[label] = {k: baseline[k]["n"] for k in cases}
                else:
                    jobs = [(path / f"{key}.json.gz", records[key]) for key in cases]
                    measurements[label] = dict(
                        zip(cases, executor.map(inspect, jobs), strict=True)
                    )
            pairs = {}
            for key in sorted(cases):
                pair = {
                    label: compare(scores[key], measurements[label][key])
                    for label, (_, scores) in arms.items()
                }
                for metrics in pair.values():
                    assert abs(metrics["length_m"] - cases[key]["expected_m"]) < 0.02
                pairs[key] = pair
            result[name] = {
                "pairs": pairs,
                "totals": {
                    label: pool([v[label] for v in pairs.values()]) for label in arms
                },
            }
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--scope", choices=["known", "blind", "all"], default="all")
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    print(
        json.dumps(
            report(args.folder, args.scope, args.workers), allow_nan=False, indent=2
        )
    )
