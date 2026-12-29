"""Interventions on an already disclosed route, kept outside both cohorts."""

import argparse
import gzip
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_q import campaign as q
from tools.studio_p.encounters import variants, KEY, ACTOR, measure


def samples():
    for name, start, params in variants():
        yield name, start, params
    for name, start, params in variants():
        if name.endswith("withdraw"):
            car = params["traffic"][ACTOR]
            car["moves"][1] = [start + 23, 1, 26]
            car["speeds"] = [[start + 42, 0.0], [start + 84, 9.0]]
            yield f"{start}-stop", start, params
    for start in (350, 420, 440, 444, 449, 454, 470):
        params = q.p.regression()["cutins"][KEY]
        params["traffic"][1]["speeds"].append([start, 6.5])
        yield f"{start}-pass", start, params


def single(job):
    folder, name, start, params, arm, action = job
    dest = folder / (name + "-" + arm)
    if action == "run":
        q.p.directory(dest)
    m = q.job((dest, "cutins", KEY, params, action, arm))
    with gzip.open(dest / "cutins" / (KEY + ".json.gz")) as f:
        d = json.load(f)
    after = d["rows"][start:]
    window = after[:80]
    entry = {} if name.endswith("pass") else measure(d, start)
    if name.endswith("stop"):
        entry.update(
            actor_min_mps=min((r[9][ACTOR][2] for r in after), default=None),
            stopped_and_resumed=any(r[1] < 0.15 for r in after[:84])
            and any(r[1] > 4 for r in after[84:]),
        )
    entry.update(
        ok=m["ok"],
        failed=[k for k, v in m["checks"].items() if not v],
        start_remaining_m=[
            d["route"]["finish"] - d["rows"][i][0]
            for i, a, *_ in d["events"]
            if a == "start"
        ],
        gap_m=m["gap_m"],
        rear_gap_m=m["rear_gap_m"],
        peak_lateral=m["peak_lateral"],
        peak_jerk=m["quality"]["brake_jerk_peak"],
        min_speed=min((r[1] for r in window), default=None),
        braking_samples=sum(r[2] < -0.04 for r in window),
        frames=m["frames"],
        sha256=m["trace_sha256"],
    )
    return name, arm, entry


def check(result):
    assert set(result) == {name for name, _, _ in samples()}
    for name, pair in result.items():
        a, b = pair["P"], pair["Q"]
        assert a["ok"] and b["ok"], name
        if name.endswith("withdraw"):
            assert b["returned"] and b["crossed_frame"] is None
            assert (
                b["min_speed"] > a["min_speed"]
                and b["braking_samples"] < a["braking_samples"]
            )
        if not name.endswith("pass"):
            assert b["first_sustained_brake_frame"] is not None
            assert b["first_sustained_brake_frame"] <= a["first_sustained_brake_frame"]
        if name.endswith(("merge", "slow")):
            assert b["settled"] and b["sha256"] == a["sha256"]
        if name.endswith("stop"):
            assert (
                b["settled"] and b["actor_min_mps"] < 0.2 and b["stopped_and_resumed"]
            )
        if name.endswith("pass"):
            assert b["frames"] <= a["frames"]
    assert not result["470-pass"]["Q"]["start_remaining_m"]
    assert any(
        result[f"{t}-pass"]["Q"]["frames"] < result[f"{t}-pass"]["P"]["frames"]
        for t in (440, 444, 449, 454)
    )


def execute(root, action, n):
    if not __debug__:
        raise RuntimeError("Assertions required")
    if action == "run":
        root.mkdir()
    jobs = [
        (root, name, start, p, arm, action)
        for name, start, p in samples()
        for arm in ("P", "Q")
    ]
    out = {}
    with ProcessPoolExecutor(max_workers=n, max_tasks_per_child=1) as pool:
        for name, arm, record in pool.map(single, jobs):
            out.setdefault(name, {})[arm] = record
    path = root / "probes.json"
    if action == "run":
        q.audit.publish(path, out)
    assert q.audit.read(path) == out
    assert {
        root / (name + "-" + arm) / "cutins" / (KEY + ".json.gz")
        for name in out
        for arm in ("P", "Q")
    } == set(root.rglob("*.json.gz"))
    check(out)
    print(len(out), "paired interventions passed")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["run", "verify"])
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    execute(args.root.resolve(), args.action, args.workers)
