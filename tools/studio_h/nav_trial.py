"""Isolated follow-up for the missed navigation deadline in 84010.

This planner is only used for the follow-up, never in the sealed H batch.
No change to gap tests, target stations, vehicles or scoring.
"""

import argparse
import json
import random
import secrets
import sys
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
import simulation
from campaign_h23 import task
from cases_h23 import sample
from planner_h23 import InteractionPlanner
from runner import publish
from validate import policy


class RouteBudgetPlanner(InteractionPlanner):
    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        if (
            self.goal is not None
            and self.target == self.lane
            and not self.recover
            and not self.zones
        ):
            count = abs(self.goal - self.lane)
            # Cost to settle on a new lane, then prepare from the new lane.
            outward = max(62, 8 * v)
            prepare = self.navigation_reserve + max(230, 26 * v) + 118 * count
            if self.deadline - s <= outward + prepare:
                for lane in (self.lane - 1, self.lane + 1):
                    if 0 <= lane < self.n and abs(lane - self.goal) > count:
                        block.add(lane)
        return super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)


def inputs(root, token):
    old = json.loads((root / "blind/manifest.json").read_bytes())["cases"]
    rng = random.Random(token)
    result = {"84010": old["84010"]}
    for j, index in enumerate((4, 5, 10, 11)):
        lo = 5 + 2.5 * (j // 2)
        result[str(85000 + j)] = sample(rng, index, rng.uniform(lo, lo + 2.5))
    seen = list(old.values())
    for g in ("regression", "stress"):
        seen.extend(
            json.loads((root / g / "manifest.json").read_bytes())["cases"].values()
        )
    seen.extend(list(result.values())[1:])
    for key in ("arcs", "traffic"):
        assert len({json.dumps(v[key], sort_keys=True) for v in seen}) == len(seen)
    return result


def evaluate(args):
    with patch.object(simulation, "InteractionPlanner", RouteBudgetPlanner):
        return task(*args)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=("run", "verify"))
    ap.add_argument("root", type=Path)
    args = ap.parse_args()
    folder = args.root / "navigation_trial"
    path = folder / "manifest.json"
    sources = policy()
    sources["nav_trial.py"] = sha256(Path(__file__).read_bytes()).hexdigest()
    if args.action == "run":
        folder.mkdir(exist_ok=False)
        token = secrets.token_hex(32)
        publish(
            path,
            {"sources": sources, "token": token, "cases": inputs(args.root, token)},
        )
    config = json.loads(path.read_bytes())
    assert config["sources"] == sources and config["cases"] == inputs(
        args.root, config["token"]
    )
    keys = config["cases"]
    with ProcessPoolExecutor(max_workers=5, max_tasks_per_child=1) as pool:
        results = dict(
            zip(
                keys,
                pool.map(
                    evaluate, [(folder, k, p, args.action) for k, p in keys.items()]
                ),
                strict=True,
            )
        )
    assert config == json.loads(path.read_bytes())
    if args.action == "run":
        publish(folder / "summary.json", results)
    else:
        assert results == json.loads((folder / "summary.json").read_bytes())
    assert set(folder.glob("*.json.gz")) == {folder / f"{k}.json.gz" for k in keys}
    print(
        "known 84010",
        results["84010"]["ok"],
        "fresh",
        sum(v["ok"] for k, v in results.items() if k != "84010"),
        "of 4",
    )
    return int(not all(v["ok"] for v in results.values()))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions are required")
    raise SystemExit(main())
