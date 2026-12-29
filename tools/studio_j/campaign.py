"""Freeze the J controller and draw new roads independently of historical replay."""

import argparse
import gzip
import json
import secrets
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from pathlib import Path
from random import Random
from statistics import mean

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "studio/driving"))
sys.path.insert(0, str(ROOT / "tools/studio_i"))
import itertools

from campaign_h23 import assess
from cases_f23 import sample as incident
from cases_h23 import sample
from cutins import scenario
from runner import publish
from simulation import drive, evaluate
from validate import policy


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def fingerprint():
    return {
        **policy(),
        "campaign": sha(Path(__file__)),
        "short_generator": sha(ROOT / "tools/studio_i/cutins.py"),
    }


def generate(token):
    docs = ROOT / "docs/development"
    history = read(docs / "R23I/manifest.json")["cases"]
    cases = {
        key: history[key]
        for key in ("86004", "86005", "85002", "84010", "82004", "82003")
    }
    r = Random(token)
    # Each pair uses opposite sensing modes and different length bands.
    for j, index in enumerate((4, 10, 5, 11, 10, 4, 3, 9)):
        low = 5 + 2.5 * (j % 2)
        cases[str(88000 + j)] = sample(r, index, r.uniform(low, low + 2.5))
    for group in ("regression", "stress", "blind", "navigation_trial"):
        history.update(read(docs / "R23H" / group / "manifest.json")["cases"])
    assert not any(k in history for k in cases if k.startswith("88"))
    short = {str(87000 + j): scenario(j) for j in range(12)}
    for j in range(12):
        p = incident(r, 1, False)
        p["lagged"] = bool(j % 2)
        far, near = p["traffic"][:2]
        near["lane"] = 2 * (j // 2 % 2)
        far["lane"] = 2 - near["lane"]
        t = r.randint(7, 13)
        far["moves"] = [[t, 1, r.randint(29, 33)]]
        onset = t + r.randint(4, 8)
        duration = r.randint(27, 32)
        brake = onset + duration + r.randint(0, 5)
        near.update(
            dx=r.uniform(10, 15),
            v=p["ego_v"] - r.uniform(0.45, 1.1),
            moves=[[onset, 1, duration]],
            speeds=[
                [brake, r.uniform(4.2, 5.8)],
                [brake + r.randint(24, 36), r.uniform(8, 9)],
            ],
        )
        short[str(89000 + j)] = p
    union = {**history, **cases, **short}
    for field in ("traffic", "arcs"):
        assert len(
            {json.dumps(p[field], sort_keys=True) for p in union.values()}
        ) == len(union)
    return {"roads": cases, "cutins": short}


def quality(d):
    rows = d["rows"]
    dv = [10 * (b[1] - a[1]) for a, b in itertools.pairwise(rows)]
    # Measured speed differences. A sample includes the preceding brake
    # command so release is represented as well as onset.
    jerk = [
        10 * abs(b - a)
        for i, (a, b) in enumerate(itertools.pairwise(dv))
        if min(rows[i][2], rows[i + 1][2]) < -0.04
    ]
    return {
        "brake_jerk_mean": mean(jerk) if jerk else 0,
        "brake_jerk_peak": max(jerk, default=0),
        "peak_deceleration": -min(dv, default=0),
        "brake_frames": len(jerk),
        "hard_brake_frames": sum(row[2] <= -0.55 for row in rows),
    }


def score(d, short):
    if short:
        m = evaluate(d)
        assert m == d["metrics"]
        dx = next((x for _, j, x in m["cutins"] if j == 1), None)
        m["entry_m"] = dx
        m["checks"]["close_entry"] = dx is not None and 0 < dx < 20
        m["checks"]["clearance_2m"] = m["gap_m"] is not None and m["gap_m"] >= 2
        m["ok"] = all(m["checks"].values())
    else:
        m = assess(d)
    m["quality"] = quality(d)
    return m


def job(args):
    folder, group, key, p, mode = args
    short = group == "cutins"
    path = (folder / group if short else folder) / f"{key}.json.gz"
    if mode == "run":
        d = drive(int(key), p)
        with path.open("xb") as f:
            f.write(
                gzip.compress(
                    json.dumps(d, separators=(",", ":"), allow_nan=False).encode(),
                    compresslevel=1,
                    mtime=0,
                )
            )
        del d
    with gzip.open(path) as f:
        d = json.load(f)
    assert d["seed"] == int(key) and d["params"] == p
    assert abs(d["route"]["finish"] - p["expected_m"]) < 0.02
    assert len(d["rows"]) == len(d["predictions"]) <= p["steps"]
    assert (
        d["bad"]
        or len(d["rows"]) == p["steps"]
        or d["rows"][-1][0] >= d["route"]["finish"]
    )
    assert all(len(q[9]) == len(p["traffic"]) for q in d["rows"])
    for car, actor in zip(d["rows"][0][9], p["traffic"], strict=True):
        assert (
            abs(car[0] - actor["dx"]) < 0.03
            and abs(car[1] + 3.5 * actor["lane"]) < 0.03
        )
    m = score(d, short)
    m["trace_sha256"] = sha(path)
    print(
        key,
        [k for k, v in m["checks"].items() if not v],
        m["frames"],
        round(m["gap_m"], 2),
        round(m["max_brake_step"], 3),
        m.get("ego_counts", {}),
        round(m["margin_m"] or 0),
        flush=True,
    )
    return key, m


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("seal", "run", "verify"))
    ap.add_argument("folder", type=Path)
    ap.add_argument("--group", choices=("cutins", "roads"), default="roads")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    folder = args.folder.resolve()
    path = folder / "manifest.json"
    if args.mode == "seal":
        token = secrets.token_hex(32)
        inputs = generate(token)
        folder.mkdir()
        (folder / "cutins").mkdir()
        publish(path, {"token": token, "sources": fingerprint(), "inputs": inputs})
        print(sha(path))
        return 0
    digest = sha(path)
    meta = read(path)
    assert meta["sources"] == fingerprint() and meta["inputs"] == generate(
        meta["token"]
    )
    group = args.group
    out = folder / group if group == "cutins" else folder
    inputs = meta["inputs"][group]
    summary = out / "summary.json"
    if args.mode == "run" and (summary.exists() or any(out.glob("*.gz"))):
        raise FileExistsError(out)
    items = [(folder, group, k, v, args.mode) for k, v in inputs.items()]
    with ProcessPoolExecutor(max_workers=args.workers, max_tasks_per_child=1) as pool:
        result = dict(pool.map(job, items))
    assert meta["sources"] == fingerprint() and digest == sha(path)
    assert set(out.glob("*.json.gz")) == {out / f"{k}.json.gz" for k in inputs}
    if args.mode == "run":
        publish(summary, result)
    assert result == read(summary)
    print(Counter((k[:2], m["ok"]) for k, m in result.items()))
    return int(not all(m["ok"] for m in result.values()))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    raise SystemExit(main())
