"""N native regression, then an unseen paired campaign. Never resample failures."""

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
from planner_m23 import HorizonPlanner

from tools.studio_j import campaign as audit
from tools.studio_m import campaign as previous
from tools.studio_m import diagnostics as lane_audit

DOCS = ROOT / "docs/development/R23M"
PRIOR = DOCS / "manifest.json"
BASELINE = DOCS / "summary.json"
REGRESSION = DOCS / "regression.json"


def history():
    records = previous.history()
    for group, cases in audit.read(PRIOR)["inputs"].items():
        records[group].update(cases)
    return records


def regression():
    fixed = audit.read(REGRESSION)["inputs"]
    added = audit.read(PRIOR)["inputs"]
    return {group: earlier | added[group] for group, earlier in fixed.items()}


def draw(token):
    rng = Random(token)
    roads = {}
    # Reverse distance/sensing assignment within the second block.
    for i, idx in enumerate((3, 9, 4, 10, 5, 11, 9, 3, 10, 4, 11, 5)):
        km = rng.uniform(5, 7.5) + 2.5 * (i % 2)
        roads[str(98000 + i)] = audit.sample(rng, idx, km)
    cutins = {}
    # Two independent blocks from the existing stress generator. Take
    # a balanced prefix of each, without scoring or rejecting draws.
    for block in range(2):
        short = audit.generate(f"N-crossing/{block}/{token}")["cutins"]
        for i in range(8):
            cutins[str(99000 + 8 * block + i)] = short[str(89000 + i)]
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
    assert sum(p["lagged"] for p in roads.values()) == 6
    assert sum(p["lagged"] for p in cutins.values()) == 8
    return {"roads": roads, "cutins": cutins}


def fingerprint():
    return {
        **{
            f"prior/{k}": v
            for k, v in previous.fingerprint().items()
            if k in ("previous", "baseline", "queue")
        },
        **audit.fingerprint(),
        "campaign_n": audit.sha(Path(__file__)),
        "lane_audit": audit.sha(Path(lane_audit.__file__)),
        "campaign_m": audit.sha(Path(previous.__file__)),
        "campaign_l": audit.sha(Path(previous.previous.__file__)),
        "campaign_k": audit.sha(Path(previous.previous.previous.__file__)),
        "regression_m": audit.sha(REGRESSION),
        "prior_m": audit.sha(PRIOR),
        "summary_m": audit.sha(BASELINE),
    }


def worker(job):
    folder, group, k, params, mode, control = job
    # Only the planner changes. Both arms use identical K traffic rules.
    # Each process creates a new MetaDrive world for exactly one drive.
    context = (
        patch.object(simulation, "CooperativePlanner", HorizonPlanner)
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
    # Longest first to balance process lifetimes. Restore input order
    # before matching the two arms and comparing archived metrics.
    order = sorted(range(len(batch)), key=lambda i: -batch[i][3]["expected_m"])
    result = [None] * len(batch)
    with ProcessPoolExecutor(max_workers=n, max_tasks_per_child=1) as pool:
        for index, row in zip(
            order, pool.map(worker, [batch[i] for i in order]), strict=True
        ):
            result[index] = row
    return result


def check_targets(scores, root):
    previous.check_targets(scores, root)
    # Preserve M's criteria. Do not allow safety/coverage regressions
    # to be hidden by aggregation of the new comfort diagnostics.
    assert set(scores) == set().union(*regression().values())
    assert all(m["ok"] for m in scores.values())
    base = audit.read(BASELINE)
    for key in ("93004", "96003"):
        with gzip.open(root / f"{key}.json.gz") as stream:
            events = json.load(stream)["events"]
        assert not lane_audit.reversals(events), key
    # Check both the conditional mean and the integral. Changing the
    # number of braking samples must not masquerade as a smoother trip.
    new, old = (s["96001"]["quality"] for s in (scores, base))
    assert new["brake_jerk_mean"] < old["brake_jerk_mean"]
    assert (
        new["brake_jerk_mean"] * new["brake_frames"]
        < old["brake_jerk_mean"] * old["brake_frames"]
    )
    assert scores["91000"]["frames"] < base["91000"]["frames"]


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
