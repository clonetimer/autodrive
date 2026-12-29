"""Check sensitivity to the return threshold and changes in brake sample count."""

import argparse
import json
import sys
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from math import isclose
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_k.diagnostics import read as trace
from tools.studio_m.compare import jerk
from tools.studio_m.diagnostics import reversals
from tools.studio_n.paired import DOCS, read

# The first cut is M's diagnostic. The next marks the end of N's cost.
LIMITS = (150, 240, 300, 600)


def delays(events):
    last = None
    out = []
    for tick, kind, a, b, *_ in events:
        if kind == "complete":
            last = tick, a, b
        elif kind == "start" and last and last[1:] == (b, a):
            out.append(tick - last[0])
    assert sum(w < LIMITS[0] for w in out) == len(reversals(events))
    return out


def inspect(job):
    path, score = job
    assert sha256(path.read_bytes()).hexdigest() == score["trace_sha256"]
    data = trace(path)
    assert (
        path.name == f"{data['seed']}.json.gz" and len(data["rows"]) == score["frames"]
    )
    q = score["quality"]
    values = [v for v in jerk(data["rows"]) if v is not None]
    assert len(values) == q["brake_frames"]
    assert isclose(sum(values), q["brake_jerk_mean"] * len(values))
    return {
        "km": score["length"] / 1000,
        "return_delay_ticks": delays(data["events"]),
        "brake_samples": len(values),
        "over_5": sum(v > 5 for v in values),
        "abs_integral": sum(values) * 0.1,
    }


def totals(items):
    km = sum(x["km"] for x in items)
    intervals = [0] * (len(LIMITS) + 1)
    for x in items:
        for tick in x["return_delay_ticks"]:
            intervals[bisect_right(LIMITS, tick)] += 1
    high = sum(x["over_5"] for x in items)
    integral = sum(x["abs_integral"] for x in items)
    return {
        "km": km,
        "return_bins": intervals,
        "brake_samples": sum(x["brake_samples"] for x in items),
        "over_5": high,
        "over_5_per_km": high / km,
        "abs_integral": integral,
        "abs_integral_per_km": integral / km,
    }


def report(root, group, workers):
    base = root / "round_n23"
    if group == "known":
        ref = root / "round_m23"
        old = read(DOCS / "summary.json")
        reg = read(base / "regression.json")
        scores = reg["results"]
        roads = reg["inputs"]["roads"]
    else:
        ref = base / "reference"
        old = read(ref / "summary.json")
        scores = read(base / "summary.json")
        roads = read(base / "manifest.json")["inputs"]["roads"]
    assert set(roads) == set(old)
    jobs = {}
    pairs = {}
    for k in sorted(roads):
        assert isclose(old[k]["length"], scores[k]["length"], abs_tol=0.02)
        # The M archive need only supply files that differ from N.
        for directory, score in [(base, scores[k]), (ref, old[k])]:
            jobs.setdefault(score["trace_sha256"], (directory / f"{k}.json.gz", score))
    with ProcessPoolExecutor(max_workers=workers) as pool:
        by_hash = dict(zip(jobs, pool.map(inspect, jobs.values()), strict=True))
    for k in sorted(roads):
        pairs[k] = {
            v: by_hash[s[k]["trace_sha256"]] for v, s in (("m", old), ("n", scores))
        }
    return {
        "boundaries_ticks": LIMITS,
        "pairs": pairs,
        "totals": {v: totals([p[v] for p in pairs.values()]) for v in ("m", "n")},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("group", choices=("known", "blind"))
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    print(
        json.dumps(
            report(args.root, args.group, args.workers), indent=2, allow_nan=False
        )
    )
