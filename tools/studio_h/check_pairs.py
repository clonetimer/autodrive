"""Audit the original G traces with the H measurement rules, without driving."""

import argparse
import gzip
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
from campaign_h23 import PREVIOUS
from interaction_metrics import coverage, summarize
from validate import rollup


def baseline(original):
    scenarios = json.loads(PREVIOUS.read_bytes())["input"]["cases"]
    g_scores = json.loads(PREVIOUS.with_name("summary.json").read_bytes())
    for key, params in scenarios.items():
        path = original / f"{key}.json.gz"
        assert sha256(path.read_bytes()).hexdigest() == g_scores[key]["trace_sha256"]
        with gzip.open(path) as f:
            data = json.load(f)
        assert data["params"] == params
        score = rollup(data)
        assert dict(score, trace_sha256=g_scores[key]["trace_sha256"]) == g_scores[key]
        inter = summarize(data)
        counts = Counter(event[1] for event in data["events"])
        yield key, {
            "ego_counts": dict(counts),
            "g_pass": score["ok"],
            "ok": score["ok"] and all(coverage(inter).values()),
            "traffic": inter,
            "gap_m": score["gap_m"],
            "peak_lateral": score["peak_lateral"],
            "frames": score["frames"],
        }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("original", type=Path)
    ap.add_argument("out", type=Path)
    args = ap.parse_args()
    scores = dict(baseline(args.original))
    for key, info in scores.items():
        print(key, info["ok"], info["ego_counts"], info["traffic"]["late_moves"])
    args.out.write_text(json.dumps(scores, separators=(",", ":")), encoding="utf-8")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions are required")
    main()
