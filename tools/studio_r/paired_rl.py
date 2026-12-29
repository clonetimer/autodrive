"""Report independent road-level differences, including zero-effect families."""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from random import Random
from statistics import mean
from math import comb, isclose


def read(path):
    return json.loads(path.read_bytes())


def effects(pairs, arm, base="q"):
    grouped = defaultdict(dict)
    for k, v in pairs.items():
        road, branch = k.split("-")
        assert branch not in grouped[road]
        grouped[road][branch] = v[arm]["score"] - v[base]["score"]
    assert all(
        set(x) == {"enter", "withdraw", "pause", "stop"} for x in grouped.values()
    )
    ds = [mean(grouped[k].values()) for k in sorted(grouped)]
    n = len(ds)
    pos = sum(d > 1e-7 for d in ds)
    neg = sum(d < -1e-7 for d in ds)
    nonzero = pos + neg
    p = min(
        1.0, 2 * sum(comb(nonzero, i) for i in range(min(pos, neg) + 1)) / 2**nonzero
    )
    rng = Random(230117)
    means = sorted(sum(rng.choices(ds, k=n)) / n for _ in range(10000))
    return dict(
        roads=n,
        positive=pos,
        negative=neg,
        tied=n - nonzero,
        delta=mean(ds),
        percentile95=[means[249], means[9749]],
        sign_p=p,
        branches={
            b: mean(v[b] for v in grouped.values())
            for b in sorted(next(iter(grouped.values())))
        },
        per_road={k: mean(v.values()) for k, v in grouped.items()},
    )


def review(r, part):
    result = read(r / (part + "-audit.json"))
    pairs = result["pairs"]
    path = r / part / "results.json"
    assert result["result_sha"] == hashlib.sha256(path.read_bytes()).hexdigest()
    series = read(path)
    assert set(series) == set(pairs)
    out = {}
    for arm, tot in result["totals"].items():
        summary = effects(pairs, arm)
        assert isclose(summary["delta"], tot["mean_reward_delta"], abs_tol=1e-10)
        assert result["families"] == summary["roads"]
        episodes = [k for k, p in series.items() if p[arm]["votes"]]
        changes = [
            k for k, p in pairs.items() if p[arm]["peak_speed_difference"] > 1e-6
        ]
        summary.update(
            triggered=len(episodes),
            multi=sum(len(series[k][arm]["votes"]) > 1 for k in episodes),
            triggered_roads=len({k.split("-")[0] for k in episodes}),
            motion=changes,
            drop_gap=[
                k
                for k in pairs
                if (pairs[k][arm]["gap"] or 0) < (pairs[k]["q"]["gap"] or 0) - 1e-6
            ],
            min_speed_stop_max=max(
                p[arm]["min_speed"] for k, p in pairs.items() if k.endswith("-stop")
            ),
            stop_above_02=sum(
                p[arm]["min_speed"] >= 0.2
                for k, p in pairs.items()
                if k.endswith("-stop")
            ),
        )
        out[arm] = summary
    if "rl" in out and "credit" in out:
        out["credit_vs_rl"] = effects(pairs, "credit", "rl")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    args = ap.parse_args()
    all_results = {
        k: review(args.root, k) for k in ("dev", "blind", "credit-dev", "credit-blind")
    }
    target = args.root / "paired-roads.json"
    if not target.exists():
        target.write_text(json.dumps(all_results, sort_keys=True, allow_nan=False))
    assert read(target) == all_results
