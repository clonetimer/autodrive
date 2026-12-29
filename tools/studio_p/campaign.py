"""R2.3-P. Keep every disclosed input, then freeze a paired unopened batch."""

import argparse
import json
import secrets
import sys
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "studio/driving"))
from planner_p23 import CorridorPlanner, ShortPlanner

from tools.studio_o import campaign as old

audit, simulation = old.audit, old.simulation
DOC = ROOT / "docs/development/R23O"


def regression():
    fixed = audit.read(DOC / "regression.json")["inputs"]
    for group, items in audit.read(DOC / "manifest.json")["inputs"].items():
        assert items.keys().isdisjoint(fixed[group])
        fixed[group].update(items)
    more = audit.read(DOC / "terminal-manifest.json")["inputs"]
    assert more.keys().isdisjoint(fixed["cutins"])
    fixed["cutins"].update(more)
    assert [len(fixed[g]) for g in ("roads", "cutins")] == [50, 72]
    return fixed


def draw(token):
    # O's generator checks the H-N exclusion pool and balances road length,
    # family and observation delay. Add O's full disclosed pool before use.
    new = old.draw("P-v1/" + token)
    selected = {
        group: {str(first + i): p for i, p in enumerate(new[group].values())}
        for group, first in (("roads", 103000), ("cutins", 104000))
    }
    prior = old.history()
    pool = {}
    for cohort in (prior, regression()):
        for rows in cohort.values():
            pool.update(rows)
    for group in ("regression", "stress", "blind", "navigation_trial"):
        pool.update(audit.read(DOC.parent / "R23H" / group / "manifest.json")["cases"])
    pool.update(audit.read(DOC.parent / "R23I/manifest.json")["cases"])
    for rows in selected.values():
        assert rows.keys().isdisjoint(pool)
        pool.update(rows)
    for field in ("arcs", "traffic"):
        assert len(
            {json.dumps(p[field], sort_keys=True) for p in pool.values()}
        ) == len(pool)
    return selected


def fingerprint():
    return old.fingerprint() | {
        "campaign_p": audit.sha(Path(__file__)),
        **{
            f"o/{n}": audit.sha(DOC / n)
            for n in (
                "regression.json",
                "manifest.json",
                "terminal-manifest.json",
                "summary.json",
                "cutins.json",
            )
        },
    }


def jobs(root, inputs, mode, paired=False):
    return [
        (root / "reference" if ref else root, group, k, p, mode, ref)
        for group, rows in inputs.items()
        for k, p in rows.items()
        for ref in ([False, True] if paired else [False])
    ]


def worker(job):
    directory, group, k, p, mode, ref = job
    # Never replace the candidate. This must exercise the real Studio entry.
    assert simulation.CooperativePlanner is CorridorPlanner
    assert simulation.ShortPlanner is ShortPlanner
    assert simulation.flow_k23 is old.flow_o23
    with ExitStack() as ctx:
        if ref:
            ctx.enter_context(
                patch.object(simulation, "CooperativePlanner", old.IntegratedPlanner)
            )
            ctx.enter_context(patch.object(simulation, "ShortPlanner", old.LegacyShort))
        key, m = audit.job((directory, group, k, p, mode))
        assert key == k
        return m


def batch(items, n):
    by_length = sorted(items, key=lambda j: -j[3]["expected_m"])
    result = {"P": {}, "O": {}}
    with ProcessPoolExecutor(max_workers=n, max_tasks_per_child=1) as pool:
        for job, score in zip(by_length, pool.map(worker, by_length), strict=True):
            arm = "O" if job[-1] else "P"
            result[arm][job[2]] = score
    return result


def check_fixed(root, scores):
    assert set(scores) == set().union(*regression().values())
    earlier = set().union(*old.regression().values())
    old.check_targets({k: scores[k] for k in earlier}, root)
    failures = {
        k: [f for f, passed in m["checks"].items() if not passed]
        for k, m in scores.items()
        if not m["ok"]
    }
    assert not failures, failures
    assert not audit.read(DOC / "cutins.json")["101007"]["checks"]["settled"]
    assert scores["101007"]["checks"]["settled"]
    base = audit.read(DOC / "summary.json")
    assert scores["98009"]["rear_gap_m"] >= base["98009"]["rear_gap_m"]
    assert scores["98009"]["frames"] <= base["98009"]["frames"]
    for key in ("100010", "98009"):
        counts = scores[key]["ego_counts"]
        assert counts.get("complete", 0) >= base[key]["ego_counts"]["complete"]
        assert counts.get("abort", 0) <= base[key]["ego_counts"].get("abort", 0)
    assert not scores["100010"]["ego_counts"].get("abort", 0)


def files(root, inputs, scores):
    for group, rows in inputs.items():
        folder = root / "cutins" if group == "cutins" else root
        for k in rows:
            assert audit.sha(folder / (k + ".json.gz")) == scores[k]["trace_sha256"], k


def directory(root):
    root.mkdir()
    (root / "cutins").mkdir()


def execute(action, root, n):
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    sources = fingerprint()
    fixed = regression()
    reg = root / "regression.json"
    manifest = root / "manifest.json"
    report = root / "paired.json"
    if action in ("regress", "collect"):
        if action == "regress":
            directory(root)
        elif reg.exists() or manifest.exists():
            raise FileExistsError(root)
        # Collect independently scheduled fixed trials only after recomputing
        # every score from their native traces and validating policy digests.
        mode = "run" if action == "regress" else "verify"
        scores = batch(jobs(root, fixed, mode), n)["P"]
        if action == "collect":
            for group, cases in fixed.items():
                for k in cases:
                    meta = audit.read(root / "records" / (k + ".json"))
                    assert (meta["key"], meta["group"]) == (k, group)
                    assert (
                        meta["sources"] == audit.policy() and meta["score"] == scores[k]
                    ), k
        assert sources == fingerprint()
        audit.publish(reg, {"sources": sources, "inputs": fixed, "results": scores})
        check_fixed(root, scores)
        print("Fixed", len(scores), "passed")
        return 0
    record = audit.read(reg)
    assert record["inputs"] == fixed and record["sources"] == sources
    check_fixed(root, record["results"])
    files(root, fixed, record["results"])
    if action == "seal":
        if manifest.exists() or report.exists():
            raise FileExistsError(manifest)
        token = secrets.token_hex(32)
        inputs = draw(token)
        with manifest.open("x", encoding="utf8") as f:
            json.dump(
                {
                    "inputs": inputs,
                    "token": token,
                    "sources": sources,
                    "regression": audit.sha(reg),
                },
                f,
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            )
        print(audit.sha(manifest), flush=True)
        return 0
    sealed = audit.read(manifest)
    assert sealed["regression"] == audit.sha(reg) and sealed["sources"] == sources
    fresh = draw(sealed["token"])
    assert sealed["inputs"] == fresh
    digest = audit.sha(manifest)
    if action == "run":
        directory(root / "reference")
    tasks = jobs(root, fresh, action, True)
    if action == "verify":
        tasks += jobs(root, fixed, "verify")
    data = batch(tasks, n)
    assert sources == fingerprint() and digest == audit.sha(manifest)
    if action == "verify":
        for k, m in record["results"].items():
            assert data["P"].pop(k) == m, k
    for folder, groups in ((root, [fixed, fresh]), (root / "reference", [fresh])):
        all_files = {
            folder / ("cutins" if group == "cutins" else "") / (k + ".json.gz")
            for inputs in groups
            for group, rows in inputs.items()
            for k in rows
        }
        assert all_files == set(folder.glob("*.json.gz")) | set(
            (folder / "cutins").glob("*.json.gz")
        )
    data["manifest"] = digest
    if action == "run":
        audit.publish(report, data)
    assert data == audit.read(report)
    for arm in ("O", "P"):
        for g, rows in fresh.items():
            failed = {
                k: [c for c, v in data[arm][k]["checks"].items() if not v]
                for k in rows
                if not data[arm][k]["ok"]
            }
            print(arm, g, len(rows) - len(failed), "/", len(rows), failed)
    return int(any(not m["ok"] for m in data["P"].values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=("regress", "collect", "seal", "run", "verify")
    )
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    sys.exit(execute(args.action, args.root.resolve(), args.workers))
