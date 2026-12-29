"""Separate post-regression check of low-speed brake release on known traffic."""

import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "studio/driving"))
from planner_a23 import front
from planner_l23 import PredictivePlanner

from tools.studio_l import campaign as c


class FinalApproach(PredictivePlanner):
    def control(self, goal, v, cars, lanes, enter):
        a = self.lane
        gap, u = front(0, cars[a])
        # Catch an incipient release before the normal ACC reopens the throttle.
        if self.tick <= self.stop_coast_until and (
            self.target == a
            and not self.recover
            and not self.required
            and not self.held
            and u < 1.0
            and 0 <= v < 1.2
            and 8 < gap < 12
            and self.pedal < 0
        ):
            goal = 0.0
            self.pedal = min(self.pedal, -0.06)
            self.finishing = True
        if getattr(self, "finishing", False):
            if (
                self.target != a
                or self.recover
                or self.required
                or u >= 1.0
                or gap >= 12
                or self.held
                or v > 1.3
            ):
                self.finishing = False
            else:
                goal = 0.0
        goal, urgent = super().control(goal, v, cars, lanes, enter)
        if getattr(self, "finishing", False):
            self.pedal = min(self.pedal, -0.06)
        return goal, urgent


def task(args):
    root, k, mode = args
    with patch.object(c.simulation, "CooperativePlanner", FinalApproach):
        key, m = c.audit.job((root, "roads", k, c.regression()["roads"][k], mode))
    with gzip.open(root / (k + ".json.gz")) as f:
        d = json.load(f)
    pulses = []
    for a, b in d["params"]["stops"]:
        rows = d["rows"][a:b]
        pulses.append(max([0] + [q[2] for q in rows if q[9][0][2] < 0.4]))
    print(k, m["ok"], m["quality"], pulses, flush=True)
    return key, {"metrics": m, "stationary_lead_throttle": pulses}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("run", "verify"))
    ap.add_argument("root", type=Path)
    args = ap.parse_args()
    source = c.fingerprint() | {"study": c.audit.sha(Path(__file__))}
    if args.mode == "run":
        args.root.mkdir()
    with ProcessPoolExecutor(max_workers=2, max_tasks_per_child=1) as pool:
        result = dict(
            pool.map(task, [(args.root, k, args.mode) for k in ("91000", "91006")])
        )
    assert source == c.fingerprint() | {"study": c.audit.sha(Path(__file__))}
    out = {"sources": source, "results": result}
    if args.mode == "run":
        c.audit.publish(args.root / "summary.json", out)
    assert out == c.audit.read(args.root / "summary.json")
