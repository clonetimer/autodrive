"""Out-of-sample short-route follow-up only. Never imported by Studio."""

import argparse
import json
import secrets
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_o import campaign as c

J = c.simulation.ShortPlanner
docs = ROOT / "docs/development/R23O"


class EndAwareShort(J):
    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        # Reuse H's exact distance rule, without the long-road voting changes.
        if (
            self.road
            and self.target == self.lane
            and not self.recover
            and not self.required
            and not self.zones
            and self.goal is None
            and self.road.route["finish"] - s < max(62, 8 * v)
        ):
            block.update(k for k in range(self.n) if k != self.lane)
        return super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)


def fingerprint():
    return {
        **c.fingerprint(),
        "followup": c.audit.sha(Path(__file__)),
        **{
            f: c.audit.sha(docs / f)
            for f in ("manifest.json", "regression.json", "cutins.json")
        },
    }


def runs():
    return {
        **c.audit.read(docs / "regression.json")["inputs"]["cutins"],
        **c.audit.read(docs / "manifest.json")["inputs"]["cutins"],
    }


def draw(token):
    fresh = c.draw(token)["cutins"]
    new = {str(102000 + j): p for j, p in enumerate(fresh.values())}
    known = {**c.audit.read(docs / "manifest.json")["inputs"]["roads"], **runs()}
    assert set(new).isdisjoint(known)
    for field in ("traffic", "arcs"):
        assert not {
            json.dumps(row[field], sort_keys=True) for row in known.values()
        } & {json.dumps(row[field], sort_keys=True) for row in new.values()}
    return new


def job(args):
    base, key, p, mode, ref = args
    with patch.object(c.simulation, "ShortPlanner", J if ref else EndAwareShort):
        return c.audit.job((base, "cutins", key, p, mode))


def batch(root, inputs, mode, n, paired):
    arms = [(root, False)]
    if paired:
        arms.append((root / "reference", True))
    jobs = [
        (folder, k, p, mode, ref) for k, p in inputs.items() for folder, ref in arms
    ]
    out = {}
    with ProcessPoolExecutor(max_workers=n, max_tasks_per_child=1) as pool:
        for task, (key, m) in zip(jobs, pool.map(job, jobs), strict=True):
            assert task[1] == key
            out.setdefault(key, {})["j" if task[-1] else "trial"] = m
    return out


def counts(data):
    return {
        arm: sum(pair[arm]["ok"] for pair in data.values())
        for arm in next(iter(data.values()))
    }


def execute(root, mode, n):
    before = fingerprint()
    known = runs()
    assert len(known) == 56
    report = root / "disclosed.json"
    manifest = root / "manifest.json"
    blind = root / "paired.json"
    if mode == "run":
        (root / "cutins").mkdir(parents=True)
        (root / "reference/cutins").mkdir(parents=True)
    ref = c.audit.read(docs / "cutins.json")
    result = batch(root, known, mode, n, False)
    for k, pair in result.items():
        pair["j"] = ref[k]
    print("disclosed", counts(result), flush=True)
    assert before == fingerprint()
    if mode == "run":
        c.audit.publish(report, {"sources": before, "pairs": result})
    assert c.audit.read(report) == {"sources": before, "pairs": result}
    if not all(p["trial"]["ok"] for p in result.values()):
        return 1
    if mode == "run":
        token = secrets.token_hex(32)
        c.audit.publish(
            manifest,
            {
                "token": token,
                "inputs": draw(token),
                "sources": before,
                "disclosed": c.audit.sha(report),
            },
        )
    sealed = c.audit.read(manifest)
    digest = c.audit.sha(manifest)
    assert sealed["sources"] == before and sealed["disclosed"] == c.audit.sha(report)
    rows = draw(sealed["token"])
    assert rows == sealed["inputs"]
    scores = batch(root, rows, mode, n, True)
    assert digest == c.audit.sha(manifest) and fingerprint() == before
    if mode == "run":
        c.audit.publish(blind, scores)
    assert scores == c.audit.read(blind)
    print("supplement", counts(scores))
    return int(not all(p["trial"]["ok"] for p in scores.values()))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("run", "verify"))
    ap.add_argument("folder", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    sys.exit(execute(args.folder.resolve(), args.mode, args.workers))
