"""Independent review of lane use on every paired long road (10 Hz)."""

import argparse
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_k.diagnostics import read
from tools.studio_m.diagnostics import reversals

DOCS = ROOT / "docs/development/R23L"


def examine(path, record):
    if sha256(path.read_bytes()).hexdigest() != record["trace_sha256"]:
        raise ValueError(f"Unmatched trajectory: {path.name}")
    trace = read(path)
    events = trace["events"]
    rows = trace["rows"]
    if (
        Counter(e[1] for e in events) != record["ego_counts"]
        or len(rows) != record["frames"]
        or str(trace["seed"]) != path.name.split(".")[0]
    ):
        raise ValueError(f"Unexpected events: {path.name}")
    return {
        "follow_ticks": sum(q[14] == "follow" for q in rows),
        "quick_returns": reversals(events),
        "completed": sum(e[1] == "complete" for e in events),
        "aborted": sum(e[1] == "abort" for e in events),
        "samples": len(rows),
    }


def total(rows):
    return {
        "follow_s": sum(row["follow_ticks"] for row in rows) / 10,
        "quick_returns": sum(len(row["quick_returns"]) for row in rows),
        "completed": sum(row["completed"] for row in rows),
        "aborted": sum(row["aborted"] for row in rows),
        "time_s": sum(row["samples"] for row in rows) / 10,
    }


def review(root, blind):
    folder = root / "round_m23"
    if blind:
        base = folder / "reference"
        baseline = json.loads((base / "summary.json").read_bytes())
        current = json.loads((folder / "summary.json").read_bytes())
        keys = json.loads((folder / "manifest.json").read_bytes())["inputs"]["roads"]
        assert set(keys) == set(baseline)
    else:
        base = root / "round_l23"
        baseline = json.loads((DOCS / "summary.json").read_bytes())
        reg = json.loads((folder / "regression.json").read_bytes())
        current = reg["results"]
        keys = reg["inputs"]["roads"]
    pairs = {}
    for k in sorted(keys):
        name = f"{k}.json.gz"
        m = examine(folder / name, current[k])
        # Use one copy when compressed raw trajectories are byte-identical.
        l = (
            m
            if baseline[k]["trace_sha256"] == current[k]["trace_sha256"]
            else examine(base / name, baseline[k])
        )
        pairs[k] = {"l": l, "m": m}
    return {
        "pairs": pairs,
        "totals": {v: total([pair[v] for pair in pairs.values()]) for v in ("l", "m")},
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("group", choices=("known", "blind"))
    args = ap.parse_args()
    print(
        json.dumps(review(args.root, args.group == "blind"), indent=2, allow_nan=False)
    )
