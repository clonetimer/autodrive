"""Recompute the commands from the observed state on each recorded drive."""

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "studio/driving"))
from planner_o23 import IntegratedPlanner

from tools.studio_k.diagnostics import read
from tools.studio_l.diagnostics import Trace, review
from tools.studio_m.compare import jerk, stops
from tools.studio_m.diagnostics import reversals
from tools.studio_n.diagnostics import Instrumented, comfort
from tools.studio_n.traffic_review import crossings

FOCUS = ("98008", "84010", "93001", "91000")


class Measured(Trace, IntegratedPlanner):
    def decide(self, *args):
        super().decide(*args)
        if self.leader_contested:
            self.stats["lead_competition"] += 1

    def gap_plan(self, *args):
        cap, ready = super().gap_plan(*args)
        if self.protect_rear:
            assert not ready
            self.stats["rear_pacing"] += 1
        if self.hold_entry:
            self.stats["hold_entry"] += 1
        return cap, ready

    def queue_brake_step(self, *args):
        limit = super().queue_brake_step(*args)
        if limit < 0.115:
            self.stats["gentler_ramp"] += 1
        return limit


def compute(job):
    root, k, arm = job
    path = root / f"round_{arm}23" / f"{k}.json.gz"
    m = review(path, Measured if arm == "o" else Instrumented)
    data = read(path)
    rows = data["rows"]
    m["quick"] = reversals(m["events"])
    m["brake"] = comfort(rows)
    m["peak_frame"] = (
        max(range(len(rows)), key=lambda i: values[i] or -1)
        if (values := jerk(rows))
        else None
    )
    if k in {"91000", "93001"}:
        m["stop_windows"] = stops(data)
        m["launch_s"] = data["metrics"]["launch_s"]
    if k == "98008":
        m["crossings"] = crossings(rows, data["route"]["finish"], 2)
    if k == "84010":
        m["wait_s"] = sum(q[14] == "prepare" for q in rows) / 10
        m["slow_prepare_s"] = sum(q[14] == "prepare" and q[1] < 4.5 for q in rows) / 10
    return m


def compare(root, workers):
    jobs = [(root, k, arm) for k in FOCUS for arm in ("n", "o")]
    result = {k: {} for k in FOCUS}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for (_, k, arm), metrics in zip(jobs, pool.map(compute, jobs), strict=True):
            result[k][arm] = metrics
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()
    print(json.dumps(compare(args.root, args.workers), indent=2, allow_nan=False))
