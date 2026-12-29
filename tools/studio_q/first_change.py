"""Explain the first P/Q control difference. Never extrapolate an open-loop replay."""

import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_q import campaign as c
from finish_q23 import FinishMixin
from intent_q23 import WithdrawalPolicy
from navigation_q23 import NavigationMixin
from precaution_q23 import Precaution
from route_g23 import CorridorRoad
from sensing import Sensing


def command(row):
    return [row[2], row[5], row[8]]


def isolate(old, new):
    """Drive independent P+one variants only while observations are shared."""
    assert old["params"] == new["params"] and old["route"] == new["route"]
    assert old["seed"] == new["seed"]
    end = None
    for i, (a, b) in enumerate(zip(old["rows"], new["rows"])):
        assert a[1] == b[1] and a[9:13] == b[9:13], i
        if command(a) != command(b):
            end = i
            break
    if end is None:
        assert len(old["rows"]) == len(new["rows"])
        return {"frame": None, "matches": []}
    long = "start_position" in old["params"]
    base = c.p.simulation.planner_class(long)
    variants = {"finish": FinishMixin, "withdraw": WithdrawalPolicy}
    if long:
        variants.update(navigation=NavigationMixin, precaution=Precaution)
    plans = {}
    # Each variant reads the same static road and positions. Do not share
    # mutable controller state or control history between variants.
    road = None
    for name, cls in {
        "P": base,
        "Q": c.p.simulation.planner_class(long, "Q"),
        **{k: type(k, (v, base), {}) for k, v in variants.items()},
    }.items():
        plan = cls.from_map(old["route"])
        if road is None:
            road = CorridorRoad(old["route"]) if long else plan.road
            road.locate = lru_cache(maxsize=128)(road.locate)
        plan.road = road
        plans[name] = plan

    sensed = Sensing(old["seed"], old["params"]["lagged"])
    changes = {}
    for i, row in enumerate(old["rows"][: end + 1]):
        obs = sensed.read([[x, y, u, h] for _, _, u, x, y, h in row[9]])
        for name, plan in plans.items():
            if name in changes:
                continue
            action = command(plan.frame(i, *row[10:13], row[1], obs))
            if name == "P":
                assert action == command(row), (i, name)
            if name == "Q":
                assert action == command(new["rows"][i]), (i, name)
            if name in variants and action != command(row):
                changes[name] = dict(frame=i, command=action)
    ref = command(old["rows"][end])
    full = command(new["rows"][end])
    return dict(
        frame=end,
        P=ref,
        Q=full,
        isolated=changes,
        matches=[k for k, v in changes.items() if v == dict(frame=end, command=full)],
    )


def inspect(job):
    group, k, rows = job
    logs = []
    for path, sha in rows:
        assert c.audit.sha(path) == sha
        with gzip.open(path) as f:
            logs.append(json.load(f))
    assert logs[0]["seed"] == int(k.split("-")[0])
    return k, dict(group=group, **isolate(*logs))


def tasks(baseline, root, scores):
    for group, info in scores.items():
        long = group in ("fixed", "blind")
        directory = "" if long else group.removeprefix("fixed_")
        source = baseline if group.startswith("fixed") else root / "reference"
        for k in info["changed"]:
            pair = info["pairs"][k]
            yield (
                group,
                k,
                [
                    (
                        d / directory / (k + ".json.gz"),
                        pair[a]["sha256" if long else "trace_sha256"],
                    )
                    for d, a in [(source, "P"), (root, "Q")]
                ],
            )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable integrity checks")
    ap = argparse.ArgumentParser()
    ap.add_argument("baseline", type=Path)
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    scores = c.audit.read(args.root / "quality.json")
    jobs = list(tasks(args.baseline, args.root, scores))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        result = dict(pool.map(inspect, jobs))
    assert len(result) == len(jobs)
    print(json.dumps(result, indent=2, allow_nan=False))
