"""Isolate two L modules on previously known roads with identical K traffic."""

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
from planner_l23 import PredictivePlanner
from stop_l23 import StoppingMixin

from tools.studio_l import campaign as c


class StopOnK(StoppingMixin, c.CooperativePlanner):
    pass


class RearOnK(c.CooperativePlanner):
    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        a = self.lane
        if not self.recover and not self.zones and v > 0.7 and self.target == a:
            for b in (a - 1, a + 1):
                if (
                    0 <= b < self.n
                    and b not in rear | block | enter
                    and PredictivePlanner.contested(self, b, v, cars, s)
                ):
                    block.add(b)
        return super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)


class WithoutRear(PredictivePlanner):
    def contested(self, b, v, cars, s):
        return False


# Skip only the L stopping mixin. K's original release remains enabled.
class WithoutStop(PredictivePlanner):
    release_preview = c.CooperativePlanner.release_preview


def worker(args):
    path, variant, key, mode = args
    cls = {
        "K_plus_rear": RearOnK,
        "L_minus_rear": WithoutRear,
        "K_plus_stop": StopOnK,
        "L_minus_stop": WithoutStop,
    }[variant]
    with patch.object(c.simulation, "CooperativePlanner", cls):
        if cls is WithoutStop:
            # One process per run. Remove the mixin but retain L's feedforward.
            with patch.object(StoppingMixin, "control", c.CooperativePlanner.control):
                return c.audit.job(
                    (path / variant, "roads", key, c.history()["roads"][key], mode)
                )
        return c.audit.job(
            (path / variant, "roads", key, c.history()["roads"][key], mode)
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    path = args.folder
    variants = {
        "K_plus_rear": "91003",
        "L_minus_rear": "91003",
        "K_plus_stop": "91006",
        "L_minus_stop": "91006",
    }
    source = c.fingerprint() | {"ablation": c.audit.sha(Path(__file__))}
    if args.mode == "run":
        path.mkdir()
        for v in variants:
            (path / v).mkdir()
    jobs = [(path, v, k, args.mode) for v, k in variants.items()]
    with ProcessPoolExecutor(max_workers=args.workers, max_tasks_per_child=1) as pool:
        results = {}
        for v, (key, m) in zip(variants, pool.map(worker, jobs), strict=True):
            assert key == variants[v]
            results[v] = {"case": key, "metrics": m}
            print(v, key, m["ok"], m["ego_counts"], m["frames"] / 10, flush=True)
    assert source == c.fingerprint() | {"ablation": c.audit.sha(Path(__file__))}
    summary = {"sources": source, "results": results}
    if args.mode == "run":
        c.audit.publish(path / "summary.json", summary)
    assert summary == c.audit.read(path / "summary.json")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    main()
