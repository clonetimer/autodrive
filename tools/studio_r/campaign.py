"""R production-path runs on all disclosed inputs, then one sealed comparison."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from functools import partial
import json
from multiprocessing import get_context
from pathlib import Path
import secrets
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_q import campaign as q
from tools.studio_q import quality
from tools.studio_p.quality import collect
from tools.studio_r.scenarios import sample

a = q.audit
sim = q.p.simulation
doc = q.DOC.parent / "R23Q"


def fixed():
    data = a.read(doc / "regression.json")["inputs"]
    for g, b in a.read(doc / "manifest.json")["inputs"].items():
        assert set(b).isdisjoint(data.get(g, {}))
        data.setdefault(g, {}).update(b)
    assert [len(data[k]) for k in ("roads", "cutins", "stops", "approaches")] == [
        74,
        104,
        8,
        18,
    ]
    return data


def sources():
    return q.fingerprint() | {
        "campaign_r": a.sha(Path(__file__)),
        "scenarios_r": a.sha(Path(__file__).with_name("scenarios.py")),
        **{
            "q/" + n: a.sha(doc / (n + ".json"))
            for n in ("regression", "manifest", "paired", "quality")
        },
    }


def fresh(token, held):
    picked = q.draw("R-closed-loop/" + token)
    cohort = {
        g: {str(n + i): p for i, p in enumerate(picked[g].values())}
        for g, n in [("roads", 113000), ("cutins", 114000), ("stops", 115000)]
    }
    history = [
        *fixed().values(),
        held,
        sample("pilot", 109000, 6),
        sample("train-v1", 110000, 40),
        sample("dev-v1", 111000, 10),
    ]
    for group in cohort.values():
        for b in history:
            assert not (set(group) & set(b))
            for field in ("arcs", "traffic"):

                def fingerprints(pop):
                    return {json.dumps(p[field], sort_keys=True) for p in pop.values()}

                assert not (fingerprints(group) & fingerprints(b))
    return cohort


def jobs(folder, pool, mode, paired=False):
    for group, items in pool.items():
        for key, params in items.items():
            for arm in ["Q", "R"] if paired else ["R"]:
                yield (
                    folder if arm == "R" else folder / "reference",
                    group,
                    key,
                    params,
                    mode,
                    arm,
                )


def one(task):
    root, group, k, p, mode, arm = task
    if group in ("stops", "approaches"):
        return q.studio_job(root, group, k, p, mode, arm)
    with patch.object(a, "drive", partial(sim.drive, planner=arm)):
        key, score = a.job((root, group, k, p, mode))
        assert key == k
    return score


def batch(tasks, n):
    result = {"R": {}, "Q": {}}
    with ProcessPoolExecutor(max_workers=n, mp_context=get_context("spawn")) as pool:
        futures = {pool.submit(one, t): t for t in tasks}
        for f in as_completed(futures):
            _, _, k, _, _, arm = futures[f]
            assert k not in result[arm]
            result[arm][k] = f.result()
    return result


def failures(scores):
    return {
        k: [n for n, v in m["checks"].items() if not v]
        for k, m in scores.items()
        if not m["ok"]
    }


def check(root, results):
    assert not failures(results), failures(results)
    assert set(results) == set().union(*fixed().values())
    earlier = set().union(*q.fixed().values())
    q.check_fixed(root, {k: results[k] for k in earlier})
    assert results["105008"]["near_thirds"][2] >= 4


def path(t):
    d, g, k, *_ = t
    return (d if g == "roads" else d / g) / (k + ".json.gz")


def report(root, reg, new, paired, n):
    old = a.read(doc / "regression.json")["results"] | a.read(doc / "paired.json")["Q"]
    oldreport = a.read(doc / "quality.json")
    baseline = {
        k: r["Q"]
        for group in ("fixed", "blind")
        for k, r in oldreport[group]["pairs"].items()
    }
    assert all(old[k]["trace_sha256"] == b["sha256"] for k, b in baseline.items())
    with ProcessPoolExecutor(max_workers=n, mp_context=get_context("spawn")) as pool:

        def measured(keys, dest, scores):
            return dict(
                zip(
                    keys,
                    pool.map(collect, [(dest, k, scores[k]) for k in keys]),
                    strict=True,
                )
            )

        def compare(before, after):
            summary = quality.compare(before, after)
            for row in [summary["totals"], *summary["pairs"].values()]:
                row["R"] = row.pop("Q")
                row["Q"] = row.pop("P")
            return summary

        out = dict(
            fixed=compare(baseline, measured(fixed()["roads"], root, reg)),
            blind=compare(
                measured(new["roads"], root / "reference", paired["Q"]),
                measured(new["roads"], root, paired["R"]),
            ),
        )
    for label, groups, left, right in [
        ("fixed_", fixed(), old, reg),
        ("blind_", new, paired["Q"], paired["R"]),
    ]:
        for g, keys in groups.items():
            if g == "roads":
                continue
            block = quality.other(keys, left, right)
            for item in block["pairs"].values():
                item["R"] = item.pop("Q")
                item["Q"] = item.pop("P")
            out[label + g] = block
    return out


def main(root, cmd, n, hold):
    if not __debug__:
        raise RuntimeError("Assertions required")
    expected = sources()
    base = fixed()
    reg, manifest, paired = [
        root / f for f in ("regression.json", "manifest.json", "paired.json")
    ]
    if cmd == "regress":
        q.mkdir(root)
        run = list(jobs(root, base, "run"))
        focus = (
            "105008",
            "105000",
            "103003",
            "103011",
            "100003",
            "90001",
            "98008",
            "93001",
            "84010",
            "91000",
        )
        run.sort(key=lambda x: (x[2] not in focus, -x[3]["expected_m"]))
        results = batch(run, n)["R"]
        assert expected == sources()
        a.publish(reg, dict(sources=expected, inputs=base, results=results))
        check(root, results)
        print("Fixed passed", len(results))
        return 0
    saved = a.read(reg)
    assert expected == saved["sources"] and saved["inputs"] == base
    check(root, saved["results"])
    for job in jobs(root, base, "verify"):
        assert a.sha(path(job)) == saved["results"][job[2]]["trace_sha256"]
    if cmd == "seal":
        assert not manifest.exists() and not paired.exists()
        token = secrets.token_hex(32)
        rl = a.read(hold)["input"]
        a.publish(
            manifest,
            dict(
                token=token,
                inputs=fresh(token, rl),
                rl=a.sha(hold),
                regression=a.sha(reg),
                sources=expected,
            ),
        )
        print(a.sha(manifest))
        return 0
    lock = a.read(manifest)
    assert (
        lock["regression"] == a.sha(reg)
        and lock["sources"] == expected
        and lock["rl"] == a.sha(hold)
    )
    new = fresh(lock["token"], a.read(hold)["input"])
    assert new == lock["inputs"]
    digest = a.sha(manifest)
    tasks = list(jobs(root, new, cmd, True))
    if cmd == "run":
        q.mkdir(root / "reference")
    else:
        tasks += list(jobs(root, base, cmd))
    data = batch(sorted(tasks, key=lambda t: -t[3]["expected_m"]), n)
    if cmd == "verify":
        for k, v in saved["results"].items():
            assert data["R"].pop(k) == v
    assert expected == sources() and digest == a.sha(manifest)
    assert {
        path(t)
        for t in list(jobs(root, base, "verify"))
        + list(jobs(root, new, "verify", True))
    } == set(root.rglob("*.json.gz"))
    data["manifest"] = digest
    if cmd == "run":
        a.publish(paired, data)
    assert data == a.read(paired)
    for arm in ("Q", "R"):
        print(arm, failures(data[arm]))
    if cmd == "verify":
        result = report(root, saved["results"], new, data, n)
        out = root / "quality.json"
        if not out.exists():
            a.publish(out, result)
        assert result == a.read(out)
    return int(bool(failures(data["R"])))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["regress", "seal", "run", "verify"])
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--rl", type=Path, default=Path("rl_r/blind.json"))
    args = ap.parse_args()
    raise SystemExit(main(args.root.resolve(), args.action, args.workers, args.rl))
