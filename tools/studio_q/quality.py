"""Summarize every pair, without excluding failures or duplicate trajectories."""

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_q import campaign as c
from tools.studio_p import quality as prior


def compare(base, new):
    assert set(base) == set(new)
    pairs = {k: {"P": base[k], "Q": new[k]} for k in sorted(base)}
    return dict(
        pairs=pairs,
        changed=[k for k, r in pairs.items() if r["P"]["sha256"] != r["Q"]["sha256"]],
        totals={
            arm: prior.total([row[arm] for row in pairs.values()]) for arm in ("P", "Q")
        },
    )


def other(keys, old, new):
    def subset(s):
        return {
            f: s.get(f)
            for f in (
                "ok",
                "frames",
                "gap_m",
                "rear_gap_m",
                "changes",
                "peak_lateral",
                "response",
                "launch_s",
                "quality",
                "trace_sha256",
            )
        }

    pairs = {k: {"P": subset(old[k]), "Q": subset(new[k])} for k in sorted(keys)}
    return dict(
        changed=[
            k
            for k, r in pairs.items()
            if r["P"]["trace_sha256"] != r["Q"]["trace_sha256"]
        ],
        pairs=pairs,
    )


def report(root, n):
    if not __debug__:
        raise RuntimeError("Assertions required")
    reg = c.audit.read(root / "regression.json")
    blind = c.audit.read(root / "manifest.json")
    paired = c.audit.read(root / "paired.json")
    assert reg["sources"] == blind["sources"] == c.fingerprint()
    assert c.fixed() == reg["inputs"] and c.draw(blind["token"]) == blind["inputs"]
    assert blind["regression"] == c.audit.sha(root / "regression.json")
    assert paired["manifest"] == c.audit.sha(root / "manifest.json")
    previous = c.audit.read(c.DOC / "quality.json")
    base = {
        k: item["P"]
        for group in ("fixed", "blind")
        for k, item in previous[group]["pairs"].items()
    }
    old = c.reference()
    assert all(old[k]["trace_sha256"] == base[k]["sha256"] for k in base)
    out = {}
    with ProcessPoolExecutor(max_workers=n) as pool:

        def measured(keys, folder, scores):
            tasks = [(folder, k, scores[k]) for k in keys]
            return dict(zip(keys, pool.map(prior.collect, tasks), strict=True))

        fresh = blind["inputs"]
        out["fixed"] = compare(
            base, measured(reg["inputs"]["roads"], root, reg["results"])
        )
        out["blind"] = compare(
            measured(fresh["roads"], root / "reference", paired["P"]),
            measured(fresh["roads"], root, paired["Q"]),
        )
        out["fixed_cutins"] = other(reg["inputs"]["cutins"], old, reg["results"])
        for group in ("cutins", "stops", "approaches"):
            out[group] = other(fresh[group], paired["P"], paired["Q"])
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    print(json.dumps(report(args.root, args.workers), indent=2, allow_nan=False))
