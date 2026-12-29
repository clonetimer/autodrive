"""Recompute executed decisions, physical outcomes and held-out paired rewards."""

import argparse
import gzip
import json
import secrets
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean
from multiprocessing import get_context

from episodes import read, put, sha, history, conditions, check_partition, NAMES
from rollout import sample
from recover import check
from learn import GAMMA, rewards, train
from tools.studio_r.scenarios import BRANCHES
from tools.studio_j.campaign import quality


def stats(d, start):
    r = d["rows"]
    ctrl = [(x[2], x[5], x[8]) for x in r]
    m = d["metrics"]
    q = quality(d)
    fail = [k for k, v in m["checks"].items() if not v]
    if (m["gap_m"] or 0) < 2:
        fail.append("clearance_2m")
    s = d["params"]["traffic"][1]
    stop = any(v == 0 for _, v in s["speeds"])
    if stop:
        if min(x[9][1][2] for x in r[start:]) >= 0.2:
            fail.append("actor_stop")
        if max((x[1] for x in r[s["speeds"][-1][0] :]), default=0) < 4:
            fail.append("resume")
    score = sum(GAMMA**i * v for i, v in enumerate(rewards(d)[:119]))
    return dict(
        failed=fail,
        score=score,
        frames=len(r),
        gap=m["gap_m"],
        brake_frames=sum(x[2] < -0.04 for x in r[start : start + 85]),
        jerk_peak=q["brake_jerk_peak"],
        integral=q["brake_jerk_mean"] * q["brake_frames"] * 0.1,
    ), ctrl


def evaluate(spec):
    folder, arms, key, params, record, short = spec
    assert set(record) == set(arms)
    pair = {}
    controls = {}
    ds = {}
    prefix = {}
    script = params["traffic"][1]
    start = script["moves"][0][0]
    branch = start + script["moves"][0][2]
    for a, model in arms.items():
        _, _, verified = check((folder, key, params, a, model, short))
        assert verified == record[a]
        if short:
            continue
        with gzip.open(folder / a / (key + ".json.gz")) as f:
            d = json.load(f)
        stat, ctrl = stats(d, start)
        stat["decisions"] = len(verified["votes"])
        stat["different_votes"] = sum(t[2] != 1 for t in verified["votes"])
        stat["brake_lead_s"] = verified["response"]["brake_lead_s"]
        stat["exercised"] = verified["response"]["exercised"]
        stat["min_speed"] = verified["response"]["min_speed"]
        if not stat["exercised"]:
            stat["failed"].append("missing_interaction")
        controls[a] = ctrl
        ds[a] = [x[1] for x in d["rows"]]
        prefix[a] = ctrl[:branch]
        pair[a] = stat
    for a, s in pair.items():
        s["first_control"] = next(
            (i for i, (x, y) in enumerate(zip(controls["q"], controls[a])) if x != y),
            None,
        )
        s["peak_speed_difference"] = max(
            (abs(x - y) for x, y in zip(ds["q"], ds[a])), default=0
        )
        s["first_pedal"] = next(
            (
                i
                for i, (x, y) in enumerate(zip(controls["q"], controls[a]))
                if x[0] != y[0]
            ),
            None,
        )
    return key, pair, prefix


def summarize(pairs, model):
    values = [p[model] for p in pairs.values()]

    def total(k):
        return sum(v[k] for v in values)

    return dict(
        n=len(values),
        passed=sum(not v["failed"] for v in values),
        failed={k: p[model]["failed"] for k, p in pairs.items() if p[model]["failed"]},
        exercised=sum(v["exercised"] for v in values),
        decisions=total("decisions"),
        different_votes=total("different_votes"),
        changed_controls=sum(v["first_control"] is not None for v in values),
        changed_pedals=sum(v["first_pedal"] is not None for v in values),
        changed_motion=sum(v["peak_speed_difference"] > 1e-6 for v in values),
        changed_roads=sorted(
            {
                k.split("-")[0]
                for k, p in pairs.items()
                if p[model]["peak_speed_difference"] > 1e-6
            }
        ),
        slower_brake=[
            k
            for k, p in pairs.items()
            if p["q"]["brake_lead_s"] is not None
            and (
                p[model]["brake_lead_s"] is None
                or p[model]["brake_lead_s"] < p["q"]["brake_lead_s"]
            )
        ],
        minimum_gap=min(v["gap"] or 0 for v in values),
        worst_gap_delta=min(
            (p[model]["gap"] or 0) - (p["q"]["gap"] or 0) for p in pairs.values()
        ),
        elapsed=total("frames") * 0.1,
        brake_frames=total("brake_frames"),
        integral=total("integral"),
        peak_jerk=max(v["jerk_peak"] for v in values),
        mean_reward_delta=mean(
            p[model]["score"] - p["q"]["score"] for p in pairs.values()
        ),
        wins=sum(p[model]["score"] > p["q"]["score"] + 1e-7 for p in pairs.values()),
        losses=sum(p[model]["score"] < p["q"]["score"] - 1e-7 for p in pairs.values()),
    )


def review(root, part, n):
    folder = root / part
    expected = read(folder / "results.json")
    inputs = read(folder / "inputs.json")
    assert set(inputs) == set(expected)
    model = read(root / "policy.json")
    assert model["sources"] == conditions() == read(folder / "sources.json")
    arms = {"q": 1, "rl": model["policy"]}
    if part == "train":
        arms = NAMES
        assert train(root) == model
    elif part == "blind":
        arms.update(keep=0, ease=2)
        lock = read(root / "blind.json")
        assert lock["policy"] == sha(root / "policy.json") and lock["dev"] == sha(
            root / "dev/results.json"
        )
        assert inputs == lock["input"] == sample(lock["token"], 112000, 32)
        assert lock["reviewer"] == sha(Path(__file__))
        check_partition(
            [
                *history(),
                sample("train-v1", 110000, 40),
                sample("dev-v1", 111000, 10),
                inputs,
            ]
        )
    else:
        assert inputs == sample("dev-v1", 111000, 10)
    assert {folder / a / (k + ".json.gz") for k in inputs for a in arms} == set(
        folder.rglob("*.json.gz")
    )
    jobs = [
        (folder, arms, k, p, expected[k], part == "train") for k, p in inputs.items()
    ]
    pairs = {}
    histories = {}
    with ProcessPoolExecutor(max_workers=n, mp_context=get_context("spawn")) as pool:
        for k, pair, prefix in pool.map(evaluate, jobs):
            name = k.split("-")[0]
            assert histories.setdefault(name, prefix) == prefix
            pairs[k] = pair
    result = dict(
        result_sha=sha(folder / "results.json"),
        verified=len(jobs) * len(arms),
        families=len(histories),
    )
    if part != "train":
        result.update(
            totals={a: summarize(pairs, a) for a in arms},
            pairs=pairs,
            branches={
                kind: {
                    a: summarize(
                        {k: v for k, v in pairs.items() if k.endswith("-" + kind)}, a
                    )
                    for a in arms
                }
                for kind in BRANCHES
            },
        )
    return result


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("stage", choices=["train", "dev", "blind", "seal"])
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    r = args.root
    if args.stage == "seal":
        for part in ["train", "dev"]:
            s = read(r / (part + "-audit.json"))
            assert s["result_sha"] == sha(r / part / "results.json")
        assert train(r) == read(r / "policy.json")
        token = secrets.token_hex(32)
        new = sample(token, 112000, 32)
        check_partition(
            [
                *history(),
                sample("train-v1", 110000, 40),
                sample("dev-v1", 111000, 10),
                new,
            ]
        )
        put(
            r / "blind.json",
            dict(
                token=token,
                input=new,
                policy=sha(r / "policy.json"),
                dev=sha(r / "dev/results.json"),
                reviewer=sha(Path(__file__)),
            ),
        )
        print(sha(r / "blind.json"))
    else:
        out = review(r, args.stage, args.workers)
        path = r / (args.stage + "-audit.json")
        if not path.exists():
            put(path, out)
        assert read(path) == out
        print(out.get("totals", out))
        if "totals" in out and out["totals"]["rl"]["failed"]:
            raise SystemExit(1)
