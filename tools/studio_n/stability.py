"""Measure rapid reversals with M's unchanged event definition."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_m.stability import examine, total
from tools.studio_n.paired import DOCS, read


def review(folder, blind):
    if blind:
        baseline = read(folder / "reference/summary.json")
        current = read(folder / "summary.json")
        keys = read(folder / "manifest.json")["inputs"]["roads"]
    else:
        baseline = read(DOCS / "summary.json")
        stable = (
            read(DOCS / "known-stability.json")["pairs"]
            | read(DOCS / "blind-stability.json")["pairs"]
        )
        reg = read(folder / "regression.json")
        current = reg["results"]
        keys = reg["inputs"]["roads"]
    assert set(keys) == set(baseline)
    pairs = {}
    for key in sorted(keys):
        name = key + ".json.gz"
        n = examine(folder / name, current[key])
        if blind:
            m = examine(folder / "reference" / name, baseline[key])
        else:
            # M fixed-road logs were already verified during local M acceptance.
            m = stable[key]["m"]
            assert m["samples"] == baseline[key]["frames"]
            assert m["completed"] == baseline[key]["ego_counts"].get("complete", 0)
            assert m["aborted"] == baseline[key]["ego_counts"].get("abort", 0)
        if baseline[key]["trace_sha256"] == current[key]["trace_sha256"]:
            assert m == n
        pairs[key] = {"m": m, "n": n}
    return {
        "pairs": pairs,
        "totals": {v: total([pair[v] for pair in pairs.values()]) for v in ("m", "n")},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("group", choices=("known", "blind"))
    args = parser.parse_args()
    print(
        json.dumps(
            review(args.folder, args.group == "blind"), indent=2, allow_nan=False
        )
    )
