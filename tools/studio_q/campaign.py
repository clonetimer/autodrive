"""R2.3-Q. Frozen regression, fresh matched physics and extra stop scenarios."""

import argparse
from functools import partial
import gzip
import json
import secrets
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from random import Random
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_p import campaign as p
from tools.studio_o import bursts
import cases_f23
from tools.studio_q import approach
from planner_q23 import CorridorPlanner, ShortPlanner

audit = p.audit
DOC = p.DOC.parent / "R23P"
ARMS = {"P": (p.CorridorPlanner, p.ShortPlanner), "Q": (CorridorPlanner, ShortPlanner)}


def fixed():
    items = p.regression()
    for group, batch in audit.read(DOC / "manifest.json")["inputs"].items():
        assert batch.keys().isdisjoint(items[group])
        items[group].update(batch)
    assert [len(items[g]) for g in ("roads", "cutins")] == [62, 88]
    return items


def reference():
    return (
        audit.read(DOC / "regression.json")["results"]
        | audit.read(DOC / "paired.json")["P"]
    )


def draw(token):
    # Independent of the disclosed population. No redraw on adverse outcomes.
    sample = p.draw("Q-1/" + token)
    result = {
        group: {str(start + i): x for i, x in enumerate(sample[group].values())}
        for group, start in (("roads", 105000), ("cutins", 106000))
    }
    rng = Random("Q-stop-1/" + token)
    result["stops"] = {
        str(107000 + i): cases_f23.sample(rng, 2 + (i % 2) + 6 * ((i // 2) % 2), False)
        for i in range(8)
    }
    known = p.old.history()
    pool = {}
    for cohort in (known, fixed()):
        for rows in cohort.values():
            pool.update(rows)
    for group in ("regression", "stress", "blind", "navigation_trial"):
        pool.update(audit.read(DOC.parent / "R23H" / group / "manifest.json")["cases"])
    pool.update(audit.read(DOC.parent / "R23I/manifest.json")["cases"])
    for batch in result.values():
        assert batch.keys().isdisjoint(pool)
        pool.update(batch)
    for key in ("arcs", "traffic"):
        assert len({json.dumps(x[key], sort_keys=True) for x in pool.values()}) == len(
            pool
        )
    result["approaches"] = approach.draw(token, cases_f23.sample)
    for k, v in result["approaches"].items():
        assert k.split("-")[0] not in pool
        assert not any(
            v["arcs"] == b["arcs"] or v["traffic"] == b["traffic"]
            for b in pool.values()
        )
    assert len({json.dumps(p["arcs"]) for p in result["approaches"].values()}) == 6
    assert len({json.dumps(p["traffic"]) for p in result["approaches"].values()}) == 18
    return result


def fingerprint():
    return p.fingerprint() | {
        "campaign_q": audit.sha(Path(__file__)),
        "approach_q": audit.sha(Path(approach.__file__)),
        **{
            "p/" + name: audit.sha(DOC / name)
            for name in (
                "manifest.json",
                "regression.json",
                "paired.json",
                "quality.json",
            )
        },
    }


def studio_job(folder, group, k, params, mode, arm):
    # The P crossing benchmark requires a double incursion. Stops instead
    # use Studio's brake, launch and stationary retention gates directly.
    path = folder / group / (k + ".json.gz")
    if mode == "run":
        data = p.simulation.drive(int(k.split("-")[0]), params, planner=arm)
        with path.open("xb") as stream:
            stream.write(
                gzip.compress(
                    json.dumps(data, separators=(",", ":"), allow_nan=False).encode(),
                    compresslevel=1,
                    mtime=0,
                )
            )
    with gzip.open(path) as stream:
        data = json.load(stream)
    assert data["params"] == params and data["seed"] == int(k.split("-")[0])
    assert len(data["rows"]) == len(data["predictions"]) <= params["steps"]
    score = p.simulation.evaluate(data)
    assert score == data["metrics"]
    if group == "approaches":
        score["response"] = approach.observe(data)
        score["checks"]["clearance_2m"] = (
            score["gap_m"] is not None and score["gap_m"] >= 2
        )
        score["ok"] = all(score["checks"].values())
    else:
        assert group == "stops" and params["stops"]
    score["quality"] = audit.quality(data)
    score["trace_sha256"] = audit.sha(path)
    print(
        k, [f for f, v in score["checks"].items() if not v], score["frames"], flush=True
    )
    return score


def job(task):
    root, group, k, params, mode, arm = task
    long, short = ARMS[arm]
    assert p.simulation.flow_k23 is p.old.flow_o23
    assert p.simulation.planner_class(True, arm) is long
    assert p.simulation.planner_class(False, arm) is short
    if group in ("stops", "approaches"):
        return studio_job(root, group, k, params, mode, arm)
    # The legacy scorer imports drive directly. Use the same selector as Studio.
    with patch.object(audit, "drive", partial(p.simulation.drive, planner=arm)):
        key, score = audit.job((root, group, k, params, mode))
        assert k == key
        return score


def jobs(root, groups, mode, paired):
    work = []
    for group, rows in groups.items():
        for k, v in rows.items():
            for arm in ("Q", "P") if paired else ("Q",):
                work.append(
                    (root if arm == "Q" else root / "reference", group, k, v, mode, arm)
                )
    return work


def file(task):
    folder, group, k, *_ = task
    return (folder if group == "roads" else folder / group) / (k + ".json.gz")


def batch(tasks, n):
    result = {"Q": {}, "P": {}}
    with ProcessPoolExecutor(max_workers=n, max_tasks_per_child=1) as pool:
        pending = {pool.submit(job, t): t for t in tasks}
        for f in as_completed(pending):
            *_, key, params, mode, arm = pending[f]
            result[arm][key] = f.result()
    return {a: dict(sorted(v.items())) for a, v in result.items()}


def check_fixed(root, scores):
    assert set(scores) == set(reference())
    fail = {
        k: [f for f, v in s["checks"].items() if not v]
        for k, s in scores.items()
        if not s["ok"]
    }
    assert not fail, fail
    prior = set().union(*p.regression().values())
    p.check_fixed(root, {k: scores[k] for k in prior})
    base = reference()
    for k in ("100003", "103003"):
        assert scores[k]["ego_counts"].get("complete", 0) >= base[k]["ego_counts"].get(
            "complete", 0
        )
    assert (
        scores["103003"]["ego_counts"].get("abort", 0)
        < base["103003"]["ego_counts"]["abort"]
    )
    with gzip.open(root / "100003.json.gz") as f:
        hits = bursts.count(json.load(f)["rows"])
    assert hits["runs"] < 56 and hits["over_5"] < 95

    def impulse(s):
        return s["quality"]["brake_jerk_mean"] * s["quality"]["brake_frames"]

    assert impulse(scores["100003"]) < impulse(base["100003"])


def mkdir(root):
    root.mkdir()
    for name in ("cutins", "stops", "approaches"):
        (root / name).mkdir()


def execute(action, root, n):
    if not __debug__:
        raise RuntimeError("Assertions required")
    reg, manifest, paired = (
        root / f for f in ("regression.json", "manifest.json", "paired.json")
    )
    expected = fingerprint()
    pool = fixed()
    if action == "regress":
        mkdir(root)
        tasks = jobs(root, pool, "run", False)
        priority = {
            "100003",
            "103003",
            "103011",
            "100004",
            "98009",
            "100010",
            "98003",
            "98010",
            "101007",
            "104003",
        }
        tasks.sort(key=lambda t: (t[2] not in priority, -t[3]["expected_m"]))
        scores = batch(tasks, n)["Q"]
        assert fingerprint() == expected
        audit.publish(reg, {"sources": expected, "inputs": pool, "results": scores})
        check_fixed(root, scores)
        print("Fixed", len(scores), "passed")
        return 0
    record = audit.read(reg)
    assert record["inputs"] == pool and record["sources"] == expected
    check_fixed(root, record["results"])
    p.files(root, pool, record["results"])
    if action == "seal":
        if manifest.exists() or paired.exists():
            raise FileExistsError(manifest)
        token = secrets.token_hex(32)
        new = draw(token)
        with manifest.open("x") as stream:
            json.dump(
                dict(
                    sources=expected, token=token, regression=audit.sha(reg), inputs=new
                ),
                stream,
                separators=(",", ":"),
                allow_nan=False,
            )
        print(audit.sha(manifest))
        return 0
    frozen = audit.read(manifest)
    assert frozen["sources"] == expected and frozen["regression"] == audit.sha(reg)
    fresh = draw(frozen["token"])
    assert fresh == frozen["inputs"]
    digest = audit.sha(manifest)
    if action == "run":
        mkdir(root / "reference")
    tasks = jobs(root, fresh, action, True)
    if action == "verify":
        tasks += jobs(root, pool, "verify", False)
    data = batch(sorted(tasks, key=lambda t: -t[3]["expected_m"]), n)
    assert fingerprint() == expected and audit.sha(manifest) == digest
    if action == "verify":
        for k, v in record["results"].items():
            assert data["Q"].pop(k) == v, k
    assert {
        file(t)
        for t in jobs(root, pool, "verify", False) + jobs(root, fresh, "verify", True)
    } == set(root.rglob("*.json.gz"))
    data["manifest"] = digest
    if action == "run":
        audit.publish(paired, data)
    assert audit.read(paired) == data
    for arm in ("P", "Q"):
        for group, rows in fresh.items():
            fail = {
                k: [f for f, v in data[arm][k]["checks"].items() if not v]
                for k in rows
                if not data[arm][k]["ok"]
            }
            print(arm, group, len(rows) - len(fail), "/", len(rows), fail)
    return int(any(not m["ok"] for m in data["Q"].values()))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["regress", "seal", "run", "verify"])
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    sys.exit(execute(args.action, args.root.resolve(), args.workers))
