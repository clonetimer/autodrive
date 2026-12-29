"""Reconstruct controls and distinguish timing changes from actual reductions."""

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "studio/driving"))
from planner_n23 import StablePlanner

from tools.studio_k.diagnostics import read
from tools.studio_l.diagnostics import Trace, review
from tools.studio_m.compare import jerk, stops
from tools.studio_m.diagnostics import Measured, reversals
from tools.studio_n.compare import ROUTES

FOCUS = (*ROUTES, "85002", "84010", "93001")


class Instrumented(Trace, StablePlanner):
    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        count = len(self.entries)
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
        for reason in sorted(self.wait_reasons):
            self.stats[reason] += 1
        if len(self.entries) > count:
            self.entries[-1].update(
                station_m=round(s, 2),
                guided=self.guided,
                horizon_preferred=self.target in self.preferred,
            )

    def control(self, goal, v, cars, lanes, enter):
        result = super().control(goal, v, cars, lanes, enter)
        if self.unloading:
            assert self.pedal < 0 and self.standstill
            self.stats["unloading"] += 1
        if self.confirm_at == self.tick + 1:
            assert self.pedal <= 0
            self.stats["light_preview"] += 1
        return result


def comfort(rows):
    values = [j for j in jerk(rows) if j is not None]
    seconds = len(rows) / 10
    return {
        "brake_samples": len(values),
        "mean_abs": mean(values) if values else None,
        "peak_abs": max(values, default=None),
        "abs_integral": sum(values) * 0.1,
        "over_5": sum(x > 5 for x in values),
        "over_5_per_min": sum(x > 5 for x in values) * 60 / seconds,
    }


def inspect(job):
    path, version = job
    result = review(path, Instrumented if version == "n" else Measured)
    result["quick_returns"] = reversals(result["events"])
    d = read(path)
    rows = d["rows"]
    result["comfort"] = comfort(rows)
    if path.name in ("91000.json.gz", "96001.json.gz"):
        result["stop_windows"] = stops(d)
        result["launch_s"] = d["metrics"]["launch_s"]
    if path.name == "96001.json.gz":
        segment = rows[4887:4901]
        result["prebrake_window"] = {
            "frames": [4887, 4900],
            "min_pedal": min(q[2] for q in segment),
            "min_speed_mps": min(q[1] for q in segment),
            "start_m": segment[0][0],
            "abs_integral": 0.1 * sum(x or 0 for x in jerk(rows)[4887:4901]),
        }
    return result


def compare(root, workers):
    jobs = [
        (root / f"round_{v}23" / f"{key}.json.gz", v)
        for key in FOCUS
        for v in ("m", "n")
    ]
    pairs = {key: {} for key in FOCUS}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for (path, v), result in zip(jobs, pool.map(inspect, jobs), strict=True):
            pairs[path.name.split(".")[0]][v] = result
    return pairs


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    print(json.dumps(compare(args.root, args.workers), indent=2, allow_nan=False))
