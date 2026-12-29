"""Collect independent MetaDrive interactions, held out by road template."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import get_context
import hashlib
import json
from pathlib import Path
from rollout import job, sample, ROOT

NAMES = {"keep": 0, "q": 1, "ease": 2, "mix": "mix"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(p):
    return json.loads(p.read_bytes())


def put(p, x):
    with p.open("x") as h:
        json.dump(x, h, sort_keys=True, allow_nan=False, separators=(",", ":"))


def conditions():
    src = ROOT / "studio/driving"
    return {
        p.name: sha(p)
        for p in [
            src / "release_r23.py",
            Path(__file__).with_name("scenarios.py"),
            Path(__file__).with_name("rollout.py"),
        ]
    }


def check_partition(sets):
    seen = set()
    geometry = set()
    traffic = set()
    for batch in sets:
        fresh = {k.split("-")[0] for k in batch}
        geom = {json.dumps(p["arcs"], sort_keys=True) for p in batch.values()}
        flows = {json.dumps(p["traffic"], sort_keys=True) for p in batch.values()}
        assert not (seen & fresh or geometry & geom or traffic & flows)
        assert len(geom) == len(fresh) and len(flows) == len(batch)
        seen.update(fresh)
        geometry.update(geom)
        traffic.update(flows)


def history():
    docs = ROOT / "docs/development/R23Q"
    for a in ["regression", "manifest"]:
        yield from read(docs / (a + ".json"))["inputs"].values()
    yield sample("pilot", 109000, 6)


def batch(folder, items, arms, short, n):
    folder.mkdir()
    for arm in arms:
        (folder / arm).mkdir()
    put(folder / "inputs.json", items)
    put(folder / "sources.json", conditions())
    inputs = [
        (folder, k, p, a, model, short)
        for k, p in items.items()
        for a, model in arms.items()
    ]
    ret = {}
    with ProcessPoolExecutor(max_workers=n, mp_context=get_context("spawn")) as pool:
        futures = [pool.submit(job, row) for row in inputs]
        for count, f in enumerate(as_completed(futures), 1):
            k, a, rec = f.result()
            ret.setdefault(k, {})[a] = rec
            if count % 24 == 0 or count == len(inputs):
                print(count, len(inputs), flush=True)
    assert conditions() == read(folder / "sources.json")
    assert len(ret) == len(items) and all(set(v) == set(arms) for v in ret.values())
    put(folder / "results.json", ret)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("stage", choices=["collect", "dev", "blind"])
    ap.add_argument("--workers", type=int, default=5)
    args = ap.parse_args()
    r = args.root
    train = sample("train-v1", 110000, 40)
    dev = sample("dev-v1", 111000, 10)
    check_partition([*history(), train, dev])
    if args.stage == "collect":
        r.mkdir()
        batch(r / "train", train, NAMES, True, args.workers)
    else:
        model = read(r / "policy.json")
        assert model["sources"] == conditions()
        if args.stage == "dev":
            batch(r / "dev", dev, {"q": 1, "rl": model["policy"]}, False, args.workers)
        else:
            seal = read(r / "blind.json")
            assert seal["policy"] == sha(r / "policy.json")
            assert seal["dev"] == sha(r / "dev/results.json")
            tests = sample(seal["token"], 112000, 32)
            assert tests == seal["input"]
            check_partition([*history(), train, dev, tests])
            batch(
                r / "blind",
                tests,
                {"keep": 0, "q": 1, "ease": 2, "rl": model["policy"]},
                False,
                args.workers,
            )
