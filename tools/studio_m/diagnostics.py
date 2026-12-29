"""Replay recorded sensor streams and audit individual manoeuvres, without physics."""

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "studio/driving"))
from planner_m23 import HorizonPlanner

from tools.studio_k.diagnostics import read
from tools.studio_l.diagnostics import Candidate, Trace, review
from tools.studio_m.compare import stops

ROADS = ("90001", "82003", "93004", "91000", "93001")


class Measured(Trace, HorizonPlanner):
    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        count = len(self.entries)
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
        if self.preferred:
            self.stats["horizon_candidates"] += 1
        if len(self.entries) > count:
            self.entries[-1].update(
                station_m=round(s, 2),
                guided=self.guided,
                horizon_preferred=self.target in self.preferred,
                delay_m=round(sum(self.losses), 2),
                follow_loss_ticks=sum(x > 0 for x in self.losses),
            )

    def control(self, goal, v, cars, lanes, enter):
        result = super().control(goal, v, cars, lanes, enter)
        if self.finishing:
            self.stats["finishing"] += 1
        if self.tick <= self.no_creep_until:
            self.stats["coasting"] += 1
        return result


def reversals(events):
    """Count attempts back into the lane left in the preceding 15 seconds."""
    last = None
    pairs = []
    for i, kind, a, b, *_ in events:
        if kind == "complete":
            last = (i, a, b)
        if kind == "start" and last and last[1:] == (b, a) and i - last[0] < 150:
            pairs.append([last[0], i])
    return pairs


def inspect(job):
    path, version = job
    result = review(path, Measured if version == "m" else Candidate)
    result["quick_returns"] = reversals(result["events"])
    if path.name in ("91000.json.gz", "93001.json.gz"):
        result["stop_windows"] = stops(read(path))
    return result


def compare(root, workers):
    jobs = [
        (root / f"round_{version}23" / f"{k}.json.gz", version)
        for k in ROADS
        for version in ("l", "m")
    ]
    pairs = {k: {} for k in ROADS}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for (path, version), result in zip(jobs, pool.map(inspect, jobs), strict=True):
            pairs[path.name.split(".")[0]][version] = result
    return pairs


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    print(json.dumps(compare(args.root, args.workers), indent=2, allow_nan=False))
