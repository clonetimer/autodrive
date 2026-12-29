"""One explicit, targeted sensitivity study of rapid braking after a merge."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from random import Random
from secrets import token_hex

from episodes import check_partition, conditions, read, put, sha
from recover import check
from rollout import sample, job
from sequence import partitions
from stop_probe import probe


def inputs(token):
    rng = Random("short-gap/" + token)
    roads = sample(token, 118000, 24)
    selected = {}
    for k, p in roads.items():
        if not k.endswith("-stop"):
            continue
        actor = p["traffic"][1]
        lane = actor["lane"]
        start = rng.randint(11, 15)
        duration = rng.randint(18, 21)
        middle = start + duration
        partial = lane + (1 - lane) * rng.uniform(0.28, 0.32)
        v = p["ego_v"]
        stop = middle + rng.randint(18, 23)
        actor.update(
            dx=rng.uniform(10.3, 11.5),
            v=v + rng.uniform(0.05, 0.35),
            moves=[[start, partial, duration], [middle, 1, 24]],
            speeds=[
                [start + 9, v - rng.uniform(1.7, 2.35)],
                [stop, 0],
                [stop + 45, rng.uniform(8.5, 9.2)],
            ],
        )
        selected[k] = p
    assert len(selected) == 24 and sum(p["lagged"] for p in selected.values()) == 12
    return selected


def one(spec):
    dst, k, p, a, table, run = spec
    source = dst / "reference"
    base_spec = (source, k, p, a, table, False)
    record = check(base_spec)
    return probe((source, dst, k, a, p, record[2], table, run))


def acquire(spec):
    dst, k, p, a, table, run = spec
    baseline = (dst / "reference", k, p, a, table, False)
    _, _, ref = job(baseline)
    result = one(spec)
    assert result[2]["base"] == ref["sha"]
    return result


def main(rl, engineering, out, stage, workers):
    lock = out / "manifest.json"
    code = conditions() | {
        n: sha(Path(__file__).with_name(n + ".py"))
        for n in ["stress", "stop_probe", "recover", "inspect_rl"]
    }
    assert sha(rl / "credit.json") == read(rl / "credit-lock.json")["policy"]
    token = token_hex(32) if stage == "seal" else read(lock)["token"]
    roads = inputs(token)
    check_partition(
        [
            *partitions(rl),
            read(rl / "credit-lock.json")["inputs"],
            *read(engineering / "manifest.json")["inputs"].values(),
            roads,
        ]
    )
    data = dict(
        token=token,
        roads=roads,
        code=code,
        credit=sha(rl / "credit.json"),
        engineering=sha(engineering / "manifest.json"),
    )
    if stage == "seal":
        out.mkdir()
        put(lock, data)
        print(sha(lock))
        return 0
    assert read(lock) == data
    arms = {"q": {}, "credit": read(rl / "credit.json")["policy"]}
    run = stage == "run"
    if run:
        for folder in (out, out / "reference"):
            for arm in arms:
                (folder / arm).mkdir(parents=True)
    specs = [(out, k, p, a, m, run) for k, p in roads.items() for a, m in arms.items()]
    pairs = {}
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        for k, a, v in pool.map(acquire if run else one, specs):
            pairs.setdefault(k, {})[a] = v
    assert len(pairs) == 24 and all(set(p) == set(arms) for p in pairs.values())
    assert set(out.rglob("*.json.gz")) == {
        d / a / (k + ".json.gz")
        for d in [out, out / "reference"]
        for a in arms
        for k in roads
    }
    target = out / "probe.json"
    report = dict(manifest=sha(lock), pairs=pairs)
    if run:
        put(target, report)
    assert read(target) == report
    for a in arms:
        rows = [p[a] for p in pairs.values()]
        print(a, "changed", sum(v["first"] is not None for v in rows))
        for period in ["before", "after"]:
            failures = {
                k: v[a][period]["failed"]
                for k, v in pairs.items()
                if v[a][period]["failed"]
            }
            print(period, failures)
    return int(any(v["after"]["failed"] for p in pairs.values() for v in p.values()))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    for name in ["learning", "engineering", "output"]:
        ap.add_argument(name, type=Path)
    ap.add_argument("stage", choices=["seal", "run", "verify"])
    ap.add_argument("--workers", type=int, default=4)
    opt = ap.parse_args()
    raise SystemExit(
        main(opt.learning, opt.engineering, opt.output, opt.stage, opt.workers)
    )
