"""Reconstruct a training shard using verified first-party physics outputs."""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import get_context
from pathlib import Path
from random import Random
from episodes import read, sha, put, conditions, NAMES
from rollout import job, action, sample, simulation, approach, Release, ShortPlanner
from sensing import Sensing


def replay(d, model):
    rng = Random("R1-explore/" + str(d["seed"]))

    class Check(Release, ShortPlanner):
        def choose(self, state):
            if isinstance(model, int):
                return model
            if model == "mix":
                return rng.randrange(3)
            return action(model, state)

    plan = Check.from_map(d["route"])
    obs = Sensing(d["seed"], d["params"]["lagged"])
    for i, r in enumerate(d["rows"]):
        sensed = obs.read([[x, y, u, h] for _, _, u, x, y, h in r[9]])
        y = plan.frame(i, *r[10:13], r[1], sensed)
        assert all(y[j] == r[j] for j in (2, 5, 7, 8)), (d["seed"], i)
    assert plan.events == d["events"]
    return plan.release_log


def check(spec):
    folder, k, params, arm, model, prefix = spec
    f = folder / arm / (k + ".json.gz")
    if prefix:
        params = dict(params, steps=120)
    with gzip.open(f) as h:
        d = json.load(h)
    assert d["params"] == params and d["seed"] == int(k.split("-")[0])
    m = simulation.evaluate(d)
    assert m == d["metrics"] and len(d["predictions"]) == len(d["rows"])
    return (
        k,
        arm,
        dict(
            sha=sha(f),
            votes=replay(d, model),
            frames=len(d["rows"]),
            gap=m["gap_m"],
            bad=d["bad"],
            npc=d["npc"],
            response=approach.observe(d),
            ok=m["ok"],
            checks=m["checks"],
        ),
    )


def complete(spec):
    folder, k, p, a, _, _ = spec
    if (folder / a / (k + ".json.gz")).is_file():
        return check(spec)
    return job(spec)


def shard(r, n):
    folder = r / "train"
    assert conditions() == read(folder / "sources.json")
    items = read(folder / "inputs.json")
    assert (
        items == sample("train-v1", 110000, 40)
        and not (folder / "results.json").exists()
    )
    specs = [
        (folder, k, items[k], a, m, True)
        for k in sorted(items)
        for a, m in NAMES.items()
    ]
    result = {}
    print("Retain", len(list(folder.glob("*/*.json.gz"))), flush=True)
    with ProcessPoolExecutor(max_workers=n, mp_context=get_context("spawn")) as pool:
        futures = [pool.submit(complete, s) for s in specs]
        for count, f in enumerate(as_completed(futures), 1):
            k, a, rec = f.result()
            result.setdefault(k, {})[a] = rec
            if count % 32 == 0:
                print(count, len(specs), flush=True)
    assert conditions() == read(folder / "sources.json")
    assert set(result) == set(items) and all(
        set(g) == set(NAMES) for g in result.values()
    )
    put(folder / "results.json", result)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    shard(a.root, a.workers)
