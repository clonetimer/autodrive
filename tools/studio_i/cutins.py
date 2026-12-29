"""Controlled close-entry trials, using the long-route planner on a short road."""

import argparse
import gzip
import json
import random
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
import simulation
from cases_f23 import sample
from planner_i23 import CorridorPlanner
from runner import publish
from validate import policy


def scenario(index):
    p = sample(random.Random(87000 + index), 1, False)
    p["lagged"] = index % 2 == 1
    outer, inner = p["traffic"][:2]
    inner["lane"] = 2 if index // 2 % 2 else 0
    outer["lane"] = 2 - inner["lane"]
    outer["moves"] = [[8, 1, 32]]
    inner.update(
        dx=[15, 12, 10][index // 4],
        v=p["ego_v"] - 0.8,
        moves=[[14, 1, 29]],
        speeds=[[44, 4.5], [76, 8.6]],
    )
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("path", type=Path)
    args = ap.parse_args()
    out = args.path / "cutins"
    out.mkdir()
    trials = {str(87000 + j): scenario(j) for j in range(12)}
    publish(out / "manifest.json", {"sources": policy(), "cases": trials})
    with patch.object(simulation, "IntentPlanner", CorridorPlanner):
        results = {}
        for k, p in trials.items():
            d = simulation.drive(int(k), p)
            m = d["metrics"]
            entry = next((r for r in m["cutins"] if r[1] == 1), None)
            gap = entry[2] if entry else None
            results[k] = {
                "metrics": m,
                "entry": entry,
                "passed": m["ok"] and gap is not None and 0 < gap < 20,
            }
            print(
                k,
                gap,
                m["gap_m"],
                [x for x, y in m["checks"].items() if not y],
                flush=True,
            )
            (out / (k + ".json.gz")).write_bytes(
                gzip.compress(
                    json.dumps(d, separators=(",", ":"), allow_nan=False).encode(),
                    compresslevel=1,
                    mtime=0,
                )
            )
    publish(out / "summary.json", results)
    return int(not all(r["passed"] for r in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
