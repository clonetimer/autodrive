"""R2.3-H paired regression, fresh long-route draw and evidence audit.

Run with assertions enabled. Each experiment receives its own new world.
Inputs and sources are frozen before any drive. A disclosed batch is never
counted as a new holdout and the old G checks are retained verbatim.
"""

import gzip
import json
import secrets
import time
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from hashlib import sha256
from pathlib import Path

from cases_f23 import FAMILIES
from cases_h23 import develop, draw
from interaction_metrics import coverage, summarize
from runner import publish
from simulation import drive
from validate import policy, rollup

PREVIOUS = Path(__file__).resolve().parents[2] / "docs/development/R23G/manifest.json"


def cases(group, token):
    known = json.loads(PREVIOUS.read_bytes())["input"]["cases"]
    additional = {str(k): p for k, p in develop().items()}
    if group == "regression":
        return known
    if group == "stress":
        return additional
    if group != "blind":
        raise ValueError(group)
    fresh = draw(token)
    assert len(fresh) == 14
    counts = Counter((p["family"], p["lagged"]) for p in fresh.values())
    assert counts == {
        (f, lagged): (2 if f == "queue" else 1)
        for f in FAMILIES
        for lagged in (True, False)
    }
    union = {**known, **additional, **fresh}
    assert len(union) == 24
    for k in ("arcs", "traffic"):
        assert len({json.dumps(v[k], sort_keys=True) for v in union.values()}) == len(
            union
        )
    assert all(
        5000 <= p["expected_m"] <= 10000 and len(p["traffic"]) >= 16
        for p in fresh.values()
    )
    return fresh


def assess(d):
    result = rollup(d)
    inter = summarize(d)
    events = Counter(e[1] for e in d["events"])
    result["interaction_metrics"] = inter
    result["ego_counts"] = dict(events)
    result["flow_counts"] = dict(Counter(e[1] for e in d["flow_events"]))
    result["g_pass"] = result["ok"]
    # In addition to every G requirement, ask for nearby vehicles in both
    # remaining sections and independent settled crossings by different cars.
    result["checks"].update(coverage(inter))
    result["ok"] = all(result["checks"].values())
    return result


def task(folder, key, params, mode):
    file = folder / f"{key}.json.gz"
    if mode == "run":
        start = time.monotonic()
        data = drive(int(key), params)
        with file.open("xb") as out:
            out.write(
                gzip.compress(
                    json.dumps(data, separators=(",", ":"), allow_nan=False).encode(),
                    compresslevel=1,
                    mtime=0,
                )
            )
        del data
        print(key, round(time.monotonic() - start, 1), "s", flush=True)
    with gzip.open(file) as handle:
        d = json.load(handle)
    assert d["seed"] == int(key) and d["params"] == params
    assert abs(d["route"]["finish"] - params["expected_m"]) < 0.02
    assert len(d["rows"]) <= params["steps"]
    assert len(params["arcs"]) == sum(bool(r[2]) for r in d["route"]["geometry"])
    assert (
        d["bad"]
        or len(d["rows"]) == params["steps"]
        or d["rows"][-1][0] >= d["route"]["finish"]
    )
    for car, actor in zip(d["rows"][0][9], params["traffic"], strict=True):
        assert (
            abs(car[0] - actor["dx"]) < 0.03
            and abs(car[1] + actor["lane"] * 3.5) < 0.03
        )
    m = assess(d)
    m["trace_sha256"] = sha256(file.read_bytes()).hexdigest()
    print(
        key,
        m["family"],
        [k for k, v in m["checks"].items() if not v],
        m["bad"],
        m["npc"],
        round(m["distance_m"]),
        [round(x, 1) for x in m["near_thirds"]],
        [x["moves"] for x in m["interaction_metrics"]["thirds"]],
        m["interaction_metrics"]["late_actors"],
        m["ego_counts"],
        m["flow_counts"],
        round(m["gap_m"], 2),
        round(m["peak_lateral"], 2),
        flush=True,
    )
    return m


def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["seal", "run", "verify"])
    ap.add_argument("group", choices=["regression", "stress", "blind"])
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    path = args.root.resolve() / args.group
    manifest = path / "manifest.json"
    if args.mode == "seal":
        path.mkdir(exist_ok=False, parents=True)
        token = secrets.token_hex(32) if args.group == "blind" else None
        publish(
            manifest,
            {
                "group": args.group,
                "token": token,
                "sources": policy(),
                "cases": cases(args.group, token),
            },
        )
        print(args.group, sha256(manifest.read_bytes()).hexdigest())
        return
    digest = sha256(manifest.read_bytes()).digest()
    doc = json.loads(manifest.read_bytes())
    assert doc["group"] == args.group and doc["sources"] == policy()
    inputs = cases(args.group, doc["token"])
    assert doc["cases"] == inputs
    if args.mode == "run" and (
        any(path.glob("*.gz")) or (path / "summary.json").exists()
    ):
        raise FileExistsError(path)
    with ProcessPoolExecutor(max_workers=args.workers, max_tasks_per_child=1) as pool:
        tasks = {pool.submit(task, path, s, p, args.mode): s for s, p in inputs.items()}
        results = {tasks[f]: f.result() for f in as_completed(tasks)}
    assert (
        doc["sources"] == policy() and sha256(manifest.read_bytes()).digest() == digest
    )
    assert set(path.glob("*.json.gz")) == {path / f"{key}.json.gz" for key in inputs}
    ordered = {key: results[key] for key in inputs}
    if args.mode == "run":
        publish(path / "summary.json", ordered)
    else:
        assert json.loads((path / "summary.json").read_bytes()) == ordered
    print(
        args.group,
        "G criteria",
        sum(m["g_pass"] for m in ordered.values()),
        "H criteria",
        sum(m["ok"] for m in ordered.values()),
        "total",
        len(ordered),
    )
    return int(any(not m["ok"] for m in ordered.values()))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions are required")
    raise SystemExit(main())
