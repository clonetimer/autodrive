"""L native regression, then an unseen paired campaign. Never resample failures."""

import argparse
import gzip
import json
import secrets
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from pathlib import Path
from random import Random
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "studio/driving"))
import simulation
from planner_k23 import CooperativePlanner

from tools.studio_j import campaign as audit
from tools.studio_k import campaign as previous

DOCS = ROOT / "docs/development/R23K"
PRIOR = DOCS / "manifest.json"
BASELINE = DOCS / "summary.json"
KNOWN = (
    "91003",
    "91000",
    "91006",
    "91007",
    "88005",
    "88007",
    "90001",
    "86004",
    "86005",
    "85002",
    "84010",
    "82003",
    "82004",
    "90003",
)


def history():
    records = previous.history()
    for g, cases in audit.read(PRIOR)["inputs"].items():
        records[g].update(cases)
    return records


def regression():
    prior = history()
    return {
        "roads": {k: prior["roads"][k] for k in KNOWN},
        "cutins": {k: v for k, v in prior["cutins"].items() if k.startswith("87")},
    }


def draw(token):
    rng = Random(token)
    # Take a different sensing mode and distance band in each family pair.
    roads = {}
    for i, idx in enumerate((3, 9, 4, 10, 5, 11, 9, 3)):
        km = rng.uniform(5, 7.5) + 2.5 * (i % 2)
        roads[str(93000 + i)] = audit.sample(rng, idx, km)
    # Use J's stress distribution with a separate random stream.
    short = audit.generate("L-crossing/" + token)["cutins"]
    cutins = {str(94000 + i): short[str(89000 + i)] for i in range(12)}
    known = history()
    pool = {**known["roads"], **known["cutins"]}
    for group in ("blind", "regression", "stress", "navigation_trial"):
        pool.update(audit.read(DOCS.parent / "R23H" / group / "manifest.json")["cases"])
    pool.update(audit.read(DOCS.parent / "R23I/manifest.json")["cases"])
    assert set(pool).isdisjoint(roads | cutins)
    pool.update(roads | cutins)
    for field in ("arcs", "traffic"):
        assert len(
            {json.dumps(p[field], sort_keys=True) for p in pool.values()}
        ) == len(pool)
    assert sum(p["lagged"] for p in roads.values()) == 4
    assert sum(p["lagged"] for p in cutins.values()) == 6
    return {"roads": roads, "cutins": cutins}


def fingerprint():
    return {
        **audit.fingerprint(),
        "campaign_l": audit.sha(Path(__file__)),
        "campaign_k": audit.sha(Path(previous.__file__)),
        "previous": audit.sha(PRIOR),
        "baseline": audit.sha(BASELINE),
    }


def worker(job):
    folder, group, k, params, mode, control = job
    # Only the planner changes. Both arms use identical K traffic rules.
    # Each process creates a new MetaDrive world for exactly one drive.
    context = (
        patch.object(simulation, "CooperativePlanner", CooperativePlanner)
        if control
        else nullcontext()
    )
    with context:
        return audit.job((folder, group, k, params, mode))


def tasks(root, inputs, mode, control=False):
    folder = root / "reference" if control else root
    return [
        (folder, g, k, p, mode, control)
        for g, entries in inputs.items()
        if not (control and g == "cutins")
        for k, p in entries.items()
    ]


def run(batch, n):
    with ProcessPoolExecutor(max_workers=n, max_tasks_per_child=1) as pool:
        return list(pool.map(worker, batch))


def check_targets(scores, root):
    for k, m in scores.items():
        if not m["ok"]:
            raise ValueError(f"{k} failed regression")
    k = audit.read(BASELINE)
    assert (
        scores["91003"]["ego_counts"].get("abort", 0)
        < k["91003"]["ego_counts"]["abort"]
    )
    assert (
        scores["91003"]["ego_counts"].get("complete", 0)
        >= k["91003"]["ego_counts"]["complete"]
    )
    assert scores["91000"]["quality"]["brake_jerk_peak"] < 20
    assert len(scores["91000"]["stops"]) >= 3
    assert scores["91006"]["frames"] < k["91006"]["frames"]
    # K reached s=2000 m at frame 2459 (10 Hz, zero-based).
    with gzip.open(root / "91006.json.gz") as f:
        rows = json.load(f)["rows"]
    start = next(i for i, q in enumerate(rows) if q[0] >= 2000)
    assert len(rows) - start < k["91006"]["frames"] - 2459
    assert scores["88005"]["ego_counts"].get("abort", 0) == 0
    assert scores["88007"]["quality"]["brake_jerk_peak"] < 20
    assert scores["90001"]["interaction_metrics"]["thirds"][2]["moves"] >= 1
    assert scores["87010"]["gap_m"] >= 3
    for key in ("86004", "86005"):
        assert scores[key]["ego_counts"].get("abort", 0) == 0


def execute(mode, root, n):
    reg = regression()
    path = root / "manifest.json"
    rfile = root / "regression.json"
    if mode == "regress":
        root.mkdir()
        (root / "cutins").mkdir()
        sources = fingerprint()
        result = dict(run(tasks(root, reg, "run"), n))
        assert sources == fingerprint()
        audit.publish(rfile, {"sources": sources, "inputs": reg, "results": result})
        check_targets(result, root)
        return 0
    record = audit.read(rfile)
    assert record["sources"] == fingerprint() and record["inputs"] == reg
    check_targets(record["results"], root)
    if mode == "seal":
        if path.exists():
            raise FileExistsError(path)
        for folder, g, k, *_ in tasks(root, reg, "verify"):
            trace = (folder / g if g == "cutins" else folder) / (k + ".json.gz")
            assert audit.sha(trace) == record["results"][k]["trace_sha256"]
        token = secrets.token_hex(32)
        audit.publish(
            path,
            {
                "token": token,
                "sources": fingerprint(),
                "regression": audit.sha(rfile),
                "inputs": draw(token),
            },
        )
        print(audit.sha(path))
        return 0
    sealed = audit.read(path)
    digest = audit.sha(path)
    assert sealed["sources"] == fingerprint() and sealed["regression"] == audit.sha(
        rfile
    )
    fresh = draw(sealed["token"])
    assert fresh == sealed["inputs"]
    if mode == "run":
        (root / "reference").mkdir()
    records = tasks(root, fresh, mode)
    ref = tasks(root, fresh, mode, True)
    # Pair the two controllers on the same routes. The short policy and
    # short road model are unchanged, so run short drives only once.
    batch = [
        j for pair in zip(records[: len(ref)], ref, strict=True) for j in pair
    ] + records[len(ref) :]
    if mode == "verify":
        batch += tasks(root, reg, mode)
    data = run(batch, n)
    assert sealed["sources"] == fingerprint() and audit.sha(path) == digest
    result = record["results"].copy()
    control = {}
    for task, (k, m) in zip(batch, data, strict=True):
        assert task[2] == k
        if k in record["results"]:
            assert m == record["results"][k]
        (control if task[-1] else result)[k] = m
    for out, summary in (
        (root / "reference", control),
        (root, {k: result[k] for k in reg["roads"] | fresh["roads"]}),
        (root / "cutins", {k: result[k] for k in reg["cutins"] | fresh["cutins"]}),
    ):
        assert set(out.glob("*.json.gz")) == {out / (k + ".json.gz") for k in summary}
        if mode == "run":
            audit.publish(out / "summary.json", summary)
        assert audit.read(out / "summary.json") == summary
        print(out.name, Counter((k[:2], v["ok"]) for k, v in summary.items()))
    return int(not all(m["ok"] for m in result.values()))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["regress", "seal", "run", "verify"])
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    sys.exit(execute(args.mode, args.root.resolve(), args.workers))
