"""Fresh, paired physical trials with an extra arm to identify traffic effects."""

import argparse
import json
import secrets
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from random import Random
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "studio/driving"))
import flow_k23
import flow_o23
import simulation
from planner_j23 import ShortPlanner as LegacyShort
from planner_n23 import StablePlanner
from planner_o23 import IntegratedPlanner

from tools.studio_j import campaign as audit
from tools.studio_n import campaign as previous

DOCS = ROOT / "docs/development/R23N"
PRIOR = DOCS / "manifest.json"
BASELINE = DOCS / "summary.json"
REGRESSION = DOCS / "regression.json"

# Arms share the road, initial traffic and sensing configuration, not the
# resulting trajectory. The N planner on O traffic isolates the planner effect.
ARMS = {
    "candidate": (IntegratedPlanner, flow_o23),
    "reference": (StablePlanner, flow_k23),
    "matched": (StablePlanner, flow_o23),
}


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
        roads[str(100000 + i)] = audit.sample(rng, idx, km)
    cutins = {}
    # Two independent blocks from the existing stress generator. Take
    # a balanced prefix of each, without scoring or rejecting draws.
    for block in range(2):
        short = audit.generate(f"O-crossing/{block}/{token}")["cutins"]
        for i in range(8):
            cutins[str(101000 + 8 * block + i)] = short[str(89000 + i)]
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
        **previous.fingerprint(),
        "campaign_o": audit.sha(Path(__file__)),
        "regression_n": audit.sha(REGRESSION),
        "prior_n": audit.sha(PRIOR),
        "summary_n": audit.sha(BASELINE),
    }


def worker(job):
    folder, group, key, params, mode, arm = job
    planner, flow = ARMS[arm]
    with (
        patch.object(simulation, "CooperativePlanner", planner),
        patch.object(simulation, "ShortPlanner", LegacyShort),
        patch.object(simulation, "flow_k23", flow),
    ):
        return audit.job((folder, group, key, params, mode))


def tasks(root, inputs, mode, arm="candidate"):
    folder = root if arm == "candidate" else root / arm
    return [
        (folder, g, k, p, mode, arm)
        for g, entries in inputs.items()
        if arm == "candidate" or g == "roads"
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
    assert set(scores) == set().union(*regression().values())
    failures = {
        k: [c for c, ok in v["checks"].items() if not ok]
        for k, v in scores.items()
        if not v["ok"]
    }
    assert not failures, failures
    old = set().union(*previous.regression().values())
    previous.check_targets({k: scores[k] for k in old}, root)
    base = audit.read(BASELINE)
    assert scores["98008"]["interaction_metrics"]["thirds"][2]["moves"] > 0
    assert scores["84010"]["rear_gap_m"] > base["84010"]["rear_gap_m"]
    counts = scores["93001"]["ego_counts"]
    assert counts.get("complete", 0) > 0 and not counts.get("abort", 0), counts
    assert (
        scores["91000"]["quality"]["brake_jerk_peak"]
        < base["91000"]["quality"]["brake_jerk_peak"]
    )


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
    lists = [tasks(root, fresh, mode, arm) for arm in ARMS]
    count = len(fresh["roads"])
    batch = [
        j
        for triple in zip(*(jobs[:count] for jobs in lists), strict=True)
        for j in triple
    ] + lists[0][count:]
    if mode == "run":
        for arm in ("reference", "matched"):
            (root / arm).mkdir()
    if mode == "verify":
        batch += tasks(root, reg, mode)
    data = run(batch, n)
    assert sealed["sources"] == fingerprint() and audit.sha(path) == digest
    results = {"candidate": record["results"].copy(), "reference": {}, "matched": {}}
    for task, (k, m) in zip(batch, data, strict=True):
        assert task[2] == k
        if k in record["results"]:
            assert m == record["results"][k]
        results[task[-1]][k] = m
    candidate = results["candidate"]
    for out, summary in (
        (root / "reference", results["reference"]),
        (root / "matched", results["matched"]),
        (root, {k: candidate[k] for k in reg["roads"] | fresh["roads"]}),
        (root / "cutins", {k: candidate[k] for k in reg["cutins"] | fresh["cutins"]}),
    ):
        assert set(out.glob("*.json.gz")) == {out / (k + ".json.gz") for k in summary}
        if mode == "run":
            audit.publish(out / "summary.json", summary)
        assert audit.read(out / "summary.json") == summary
        print(
            out.name,
            Counter(
                ("known" if k in record["results"] else "blind", v["ok"])
                for k, v in summary.items()
            ),
        )
    return int(not all(m["ok"] for m in candidate.values()))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["regress", "seal", "run", "verify"])
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    sys.exit(execute(args.mode, args.root.resolve(), args.workers))
