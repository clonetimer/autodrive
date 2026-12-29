"""Pair every P input with O and keep incidence, severity and exposure separate."""

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_k.paired import aggregate, compact
from tools.studio_n.exposure import delays
from tools.studio_o import bursts, clearance
from tools.studio_p import campaign as c


def interactions(events):
    final = [e for e in events if e["third"] == 2]
    enters = [e for e in final if e["ds"] > 0 and e["into_ego"]]
    return {
        "final_moves": len(final),
        "final_ahead": sum(e["ds"] > 0 for e in final),
        "final_forward_entries": len(enters),
        "final_near_braking": sum(e["brake_frame"] is not None for e in enters),
    }


def metrics(score, jerk, rear, quick):
    m = compact(score)
    n = m["brake_frames"]
    dist = m["length_m"] / 1000
    total = m["brake_jerk_mean"] * n * 0.1
    m.update(interactions(score["interaction_metrics"]["events"]))
    m.update(
        rear_gap_m=score["rear_gap_m"],
        rear_ttc_s=rear["rear_ttc_s"],
        exposure_under_3s=rear["ttc_under_3_frames"],
        integral=total,
        high_frames=jerk["over_5"],
        bursts=jerk["runs"],
        bursts_per_km=jerk["runs"] / dist if dist else None,
        bursts_per_brake_minute=600 * jerk["runs"] / n if n else None,
        integral_per_km=total / dist if dist else None,
        high_by_phase=jerk["phases"],
        quick_returns=quick,
    )
    return m


def collect(job):
    directory, k, score = job
    path = directory / (k + ".json.gz")
    assert c.audit.sha(path) == score["trace_sha256"]
    data = bursts.read(path)
    assert data["seed"] == int(k) and len(data["rows"]) == score["frames"]
    rear = clearance.measure(data["rows"])
    assert rear["rear_gap_m"] == score["rear_gap_m"]
    return metrics(
        score,
        bursts.count(data["rows"]),
        rear,
        sum(t < 150 for t in delays(data["events"])),
    )


def archived():
    docs = c.DOC
    scores = c.audit.read(docs / "summary.json")
    out = {}
    for name in ("known", "blind"):
        old = c.audit.read(docs / (name + ".json"))[name]["pairs"]
        jerk = c.audit.read(docs / ("bursts-" + name + ".json"))["pairs"]
        gap = c.audit.read(docs / ("clearance-" + name + ".json"))[name]["pairs"]
        for k, item in old.items():
            assert (
                item["o"]["sha256"]
                == scores[k]["trace_sha256"]
                == gap[k]["o"]["trace_sha256"]
            )
            out[k] = metrics(scores[k], jerk[k]["o"], gap[k]["o"], item["o"]["quick"])
    assert set(out) == set(c.regression()["roads"])
    return out


def total(items):
    out = aggregate(items)
    for key in (
        "final_moves",
        "final_ahead",
        "final_forward_entries",
        "final_near_braking",
        "high_frames",
        "bursts",
        "quick_returns",
        "exposure_under_3s",
    ):
        out[key] = sum(r[key] for r in items)
    for key in ("rear_gap_m", "rear_ttc_s"):
        out[key] = min((r[key] for r in items if r[key] is not None), default=None)
    out["integral_per_km"] = (
        sum(r["integral"] for r in items) / out["km"] if out["km"] else None
    )
    out["bursts_per_km"] = out["bursts"] / out["km"] if out["km"] else None
    samples = sum(r["brake_frames"] for r in items)
    out["bursts_per_brake_minute"] = 600 * out["bursts"] / samples if samples else None
    return out


def compare(group, old, new):
    pairs = {k: {"O": old[k], "P": new[k]} for k in sorted(group)}
    return {
        "pairs": pairs,
        "changed": [
            k for k, p in pairs.items() if p["O"]["sha256"] != p["P"]["sha256"]
        ],
        "totals": {
            arm: total([pair[arm] for pair in pairs.values()]) for arm in ("O", "P")
        },
    }


def report(root, workers, scope):
    out = {}
    with ProcessPoolExecutor(max_workers=workers) as pool:

        def compute(folder, scores, keys):
            return dict(
                zip(
                    keys,
                    pool.map(collect, [(folder, k, scores[k]) for k in keys]),
                    strict=True,
                )
            )

        if scope != "blind":
            reg = c.audit.read(root / "regression.json")
            fixed = reg["inputs"]["roads"]
            assert reg["inputs"] == c.regression() and reg["sources"] == c.fingerprint()
            old = archived()
            new = compute(root, reg["results"], fixed)
            out["fixed"] = compare(fixed, old, new)
        if scope != "fixed":
            manifest = root / "manifest.json"
            blind = c.audit.read(manifest)
            assert (
                blind["sources"] == c.fingerprint()
                and c.draw(blind["token"]) == blind["inputs"]
            )
            paired = c.audit.read(root / "paired.json")
            assert paired["manifest"] == c.audit.sha(manifest)
            keys = blind["inputs"]["roads"]
            out["blind"] = compare(
                keys,
                compute(root / "reference", paired["O"], keys),
                compute(root, paired["P"], keys),
            )
    return out


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--scope", choices=["fixed", "blind", "both"], default="both")
    a = ap.parse_args()
    print(
        json.dumps(
            report(a.root, a.workers, a.scope),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
        )
    )
