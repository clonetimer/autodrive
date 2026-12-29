"""Locate observed boundary crossings in failed interaction windows.

A boundary crossing is not necessarily a settled lane change. This supplemental
diagnostic never replaces the original event detector or any pass condition.
"""

import argparse
import json
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "studio/driving"))
import itertools

from interaction_metrics import RANGE, WIDTH, summarize

from tools.studio_k.diagnostics import read as trace
from tools.studio_n.paired import read


def crossings(rows, finish, third):
    observed = []
    for i, (previous, current) in enumerate(itertools.pairwise(rows), 1):
        if min(2, int(3 * current[0] / finish)) != third:
            continue
        for j, (a, b) in enumerate(zip(previous[9], current[9], strict=True)):
            src, dst = round(-a[1] / WIDTH), round(-b[1] / WIDTH)
            if src != dst and abs(b[1] - a[1]) <= 0.6 + 1e-9:
                observed.append(
                    {"frame": i, "actor": j, "source": src, "target": dst, "ds_m": b[0]}
                )
    return {
        "within_range": sum(abs(o["ds_m"]) <= RANGE for o in observed),
        "outside_range": sum(abs(o["ds_m"]) > RANGE for o in observed),
        "actors": len({o["actor"] for o in observed}),
        "nearest_m": min((abs(o["ds_m"]) for o in observed), default=None),
        "observations": observed,
    }


def report(root):
    reviews = {}
    for label, directory in (("m", root / "reference"), ("n", root)):
        results = read(directory / "summary.json")
        for k in read(root / "manifest.json")["inputs"]["roads"]:
            score = results[k]
            missed = {
                name: j
                for j, name in [(1, "middle_move"), (2, "final_move")]
                if not score["checks"][name]
            }
            if not missed:
                continue
            path = directory / f"{k}.json.gz"
            assert sha256(path.read_bytes()).hexdigest() == score["trace_sha256"]
            data = trace(path)
            measured = summarize(data)
            assert measured == score["interaction_metrics"]
            record = {
                "thirds": measured["thirds"],
                "trace_sha256": score["trace_sha256"],
            }
            for name, third in missed.items():
                record[name] = crossings(data["rows"], data["route"]["finish"], third)
            reviews.setdefault(k, {})[label] = record
    return {"radius_m": RANGE, "missed": reviews}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    print(json.dumps(report(parser.parse_args().root), indent=2, allow_nan=False))
