"""Test whether additional physical exploration propagates delayed rewards."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from multiprocessing import get_context
from pathlib import Path
from secrets import token_hex
from episodes import NAMES, batch, conditions, check_partition, read, put, sha
from sequence import partitions, grid, spaced
from inspect_rl import evaluate, summarize
from learn import ROADS, fit, load_trace, rewards, transitions
from rollout import sample, key


def pooled(state):
    # Follow-up votes occur after an action-dependent change in brake pressure.
    # Pool by predicted gap and repeated-vote index, retaining all physical vetoes.
    if state is None or state[-1] == "0":
        return state
    return state[0] + "**" + state[-1]


def table(policy):
    exact = [key((*s, i)) for s in product(range(2), repeat=3) for i in range(3)]
    return {s: policy[pooled(s)] for s in exact if pooled(s) in policy}


def inspect_grid(spec):
    folder, arms, k, p, rec = spec
    # Replay the actual planner against the saved observation stream.
    evaluate((*spec, True))
    rs = {}
    for arm, act in arms.items():
        d = load_trace(folder, k, arm, rec[arm], dict(p, steps=120))
        assert len(d["rows"]) == 120 or d["bad"]
        rs[arm] = rewards(d)
        assert all(a == act.get(key(s), 1) for _, s, a, *_ in rec[arm]["votes"])
    return make_rows(k, rec, rs)


def make_rows(k, rec, rs):
    return [
        row
        for arm, v in rec.items()
        for row in transitions(k.split("-")[0], v["votes"], rs[arm], rs["q"])
    ]


def backup(events):
    data = [(road, pooled(s), a, r, g, pooled(nxt)) for road, s, a, r, g, nxt in events]
    best, values, resid = fit(data)
    immediate, one, _ = fit([(*row[:-1], None) for row in data])
    future = Counter(row[-1] for row in data if row[-1] is not None)

    def usable(state):
        return [
            v
            for v, n in zip(values[state]["values"], values[state]["roads"])
            if n >= ROADS
        ]

    def changed(s):
        return any(
            x is not None and abs(x - y) > 1e-10
            for x, y in zip(values[s]["values"], one[s]["values"])
        )

    return dict(
        policy=table(best),
        pooled_policy=best,
        values=values,
        residual=resid,
        transitions=len(data),
        secondary=dict(future),
        backed_up=sum(n for s, n in future.items() if usable(s)),
        nonzero=sum(
            n for s, n in future.items() if abs(max(usable(s), default=0)) > 1e-10
        ),
        updated_values=sorted(s for s in best if changed(s)),
        updated_choices=sorted(s for s in best if best[s] != immediate[s]),
        immediate=immediate,
    )


def fit_grid(r, n):
    check_partition(partitions(r))
    folder = r / "grid"
    records = read(folder / "results.json")
    arms = grid()
    assert read(folder / "inputs.json") == spaced()
    assert read(folder / "sources.json") == conditions()
    assert set(records) == set(spaced())
    assert {folder / a / (k + ".json.gz") for k in records for a in arms} == set(
        folder.rglob("*.json.gz")
    )
    jobs = [(folder, arms, k, p, records[k]) for k, p in spaced().items()]
    with ProcessPoolExecutor(n, mp_context=get_context("spawn")) as pool:
        events = [x for block in pool.map(inspect_grid, jobs) for x in block]
    extra = [v for items in records.values() for v in items.values()]
    counts = dict(
        episodes=len(extra),
        frames=sum(v["frames"] for v in extra),
        active=sum(bool(v["votes"]) for v in extra),
        multi=sum(len(v["votes"]) > 1 for v in extra),
        roads=len({row[0] for row in events}),
        multi_roads=len({row[0] for row in events if row[-1] is not None}),
        unsafe=sum(
            bool(
                v["bad"]
                or v["npc"]
                or (v["gap"] or 0) < 2
                or not v["checks"]["continuity"]
            )
            for v in extra
        ),
    )
    # Preserve all original transitions. Recheck both action support and data.
    original = read(r / "policy.json")
    train = r / "train"
    assert (
        original["train"]
        == sha(train / "results.json")
        == read(r / "train-audit.json")["result_sha"]
    )
    old = read(train / "results.json")
    base = []
    for k, p in sample("train-v1", 110000, 40).items():
        scores = {
            a: rewards(load_trace(train, k, a, old[k][a], dict(p, steps=120)))
            for a in NAMES
        }
        base.extend(make_rows(k, old[k], scores))
    assert fit(base) == (original["policy"], original["values"], original["residual"])
    return dict(
        **backup(base + events),
        counts=counts,
        baseline=sha(r / "policy.json"),
        grid=sha(folder / "results.json"),
        sources=fingerprint(),
    )


def fingerprint():
    return conditions() | {
        p.name: sha(p)
        for p in Path(__file__).parent.glob("*.py")
        if p.stem
        in ("credit", "learn", "recover", "sequence", "episodes", "inspect_rl")
    }


def verify(root, part, inputs, models, n):
    folder = root / part
    res = read(folder / "results.json")
    assert set(res) == set(inputs) and read(folder / "inputs.json") == inputs
    assert read(folder / "sources.json") == conditions()
    assert {folder / a / (k + ".json.gz") for k in inputs for a in models} == set(
        folder.rglob("*.json.gz")
    )
    jobs = [(folder, models, k, p, res[k], False) for k, p in inputs.items()]
    pairs = {}
    prefix = {}
    with ProcessPoolExecutor(n, mp_context=get_context("spawn")) as pool:
        for k, p, hist in pool.map(evaluate, jobs):
            assert prefix.setdefault(k.split("-")[0], hist) == hist
            pairs[k] = p
    result = dict(
        pairs=pairs,
        result_sha=sha(folder / "results.json"),
        verified=len(pairs) * len(models),
        families=len(prefix),
        totals={a: summarize(pairs, a) for a in models},
    )
    path = root / (part + "-audit.json")
    if not path.exists():
        put(path, result)
    assert read(path) == result
    print(result["totals"])
    return int(bool(result["totals"]["credit"]["failed"]))


def main(r, stage, n):
    src = r / "credit.json"
    if stage in ("train", "check"):
        model = fit_grid(r, n)
        if stage == "train":
            put(src, model)
        assert read(src) == model
        print(
            {k: v for k, v in model.items() if k not in ("policy", "sources", "values")}
        )
        return 0
    model = read(src)
    assert model["sources"] == fingerprint()
    assert model["grid"] == sha(r / "grid/results.json") and model["baseline"] == sha(
        r / "policy.json"
    )
    dev = sample("dev-v1", 111000, 10)
    arms = {"q": 1, "credit": model["policy"]}
    if stage.startswith("dev"):
        if stage == "dev":
            batch(r / "credit-dev", dev, arms, False, n)
        return verify(r, "credit-dev", dev, arms, n)
    pre = read(r / "credit-dev-audit.json")
    assert pre["result_sha"] == sha(r / "credit-dev/results.json")
    assert pre["families"] == 10 and pre["verified"] == 80
    claim = r / "credit-lock.json"
    if stage == "seal":
        token = token_hex(32)
        fresh = sample(token, 117000, 24)
        check_partition([*partitions(r), fresh])
        put(
            claim,
            dict(
                policy=sha(src),
                dev=sha(r / "credit-dev-audit.json"),
                token=token,
                inputs=fresh,
            ),
        )
        print(sha(claim))
        return 0
    locked = read(claim)
    assert locked["policy"] == sha(src) and locked["dev"] == sha(
        r / "credit-dev-audit.json"
    )
    fresh = sample(locked["token"], 117000, 24)
    assert fresh == locked["inputs"]
    check_partition([*partitions(r), fresh])
    arms["rl"] = read(r / "policy.json")["policy"]
    if stage == "run":
        batch(r / "credit-blind", fresh, arms, False, n)
    return verify(r, "credit-blind", fresh, arms, n)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument(
        "stage", choices=["train", "check", "dev", "dev-check", "seal", "run", "verify"]
    )
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    raise SystemExit(main(args.root, args.stage, args.workers))
