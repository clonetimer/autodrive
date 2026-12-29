"""Generate the self-contained Studio O replay and arm-by-arm results table."""

import argparse
import gzip
import json
import sys
from collections import Counter
from hashlib import sha256
from itertools import groupby
from math import hypot, isclose
from pathlib import Path
from statistics import mean

BASE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "studio/driving"))
from interaction_metrics import RANGE, summarize

from tools.studio_m.compare import PHASES, jerk, outcomes, summary
from tools.studio_n.traffic_review import crossings

ROUTES = ("98008", "84010", "93001", "91000")


def compact(value, digits=4):
    return None if value is None else round(value, digits)


def traffic(row, depth):
    neighbours = []
    count = 0
    gap = rear = None
    winner = follower = -1
    for j, (ds, offset, _, x, y, _) in enumerate(row[9]):
        count += abs(ds) < RANGE
        if abs(ds) <= depth:
            neighbours.extend([j, round(ds * 100), round(-offset * 100)])
        # The native score uses planar distance for clearance, and
        # signed station difference only for the front/rear classification.
        if abs(row[3] - offset) >= 2.2:
            continue
        clearance = hypot(x - row[10], y - row[11]) - 5
        if gap is None or clearance < gap:
            gap, winner = clearance, j
        if ds < 0 and (rear is None or clearance < rear):
            rear, follower = clearance, j
    return count, gap, winner, rear, follower, neighbours


def segments(rows):
    out = []
    for preparing, group in groupby(
        enumerate(rows), key=lambda x: x[1][14] == "prepare"
    ):
        if preparing:
            ticks = [i for i, _ in group]
            out.append([ticks[0], ticks[-1]])
    return out


def nearest(values, ticks):
    return min(
        (i for i in ticks if values[i] is not None),
        key=values.__getitem__,
        default=None,
    )


def verify(label, measured, expected):
    if measured is None or expected is None:
        if measured is expected:
            return
    elif isclose(measured, expected, abs_tol=1e-6):
        return
    raise ValueError(f"Native score mismatch on {label}: {measured} vs {expected}")


def extract(key, trace, score):
    rows = trace["rows"]
    counts = Counter(e[1] for e in trace["events"])
    if (
        str(trace["seed"]) != key
        or len(rows) != score["frames"]
        or counts != score["ego_counts"]
    ):
        raise ValueError(f"Unexpected frame or event record for {key}")
    if trace["route"]["n"] != 3:
        raise ValueError("Replay layout expects three lanes")
    frames = []
    gaps, rears = [], []
    values = jerk(rows)
    for i, row in enumerate(rows):
        n, gap, actor, rear, follower, neighbours = traffic(
            row, 155 if key == "98008" else 70
        )
        gaps.append(gap)
        rears.append(rear)
        frames.append(
            [
                round(row[0], 5),
                round(row[1] * 3.6, 2),
                round(-row[3] * 100),
                row[8] + 1,
                round(row[2], 5),
                PHASES.index(row[14]) if row[14] in PHASES else -1,
                n,
                compact(gap),
                actor,
                compact(rear),
                follower,
                compact(values[i], 5),
                neighbours,
            ]
        )
    ticks = range(len(rows))
    closest = nearest(gaps, ticks)
    rear_at = nearest(rears, ticks)
    braking = [i for i in ticks if values[i] is not None]
    peak = max(braking, key=values.__getitem__, default=None)
    quality = score["quality"]
    verify(key, gaps[closest] if closest is not None else None, score["gap_m"])
    verify(key, rears[rear_at] if rear_at is not None else None, score["rear_gap_m"])
    verify(key, values[peak] if peak is not None else 0, quality["brake_jerk_peak"])
    verify(
        key,
        mean(values[i] for i in braking) if braking else 0,
        quality["brake_jerk_mean"],
    )
    verify(key, len(braking), quality["brake_frames"])
    result = {
        "frames": frames,
        "finish": trace["route"]["finish"],
        "lagged": trace["params"]["lagged"],
        "closest": closest,
        "rearAt": rear_at,
        "peak": peak,
        "mean": quality["brake_jerk_mean"],
        "ok": score["ok"],
        "changes": counts["complete"],
        "aborts": counts["abort"],
        "turns": outcomes(trace),
        "recoveries": [e[0] for e in trace["events"] if e[1] == "recovered"],
        "launch": score["launch_s"],
        "stops": score["stops"],
    }
    if key == "98008":
        inter = summarize(trace)
        if inter != score["interaction_metrics"]:
            raise ValueError("Nearby traffic events differ from recorded metrics")
        result["thirds"] = inter["thirds"]
        result["moves"] = inter["events"]
        result["outside"] = [
            item
            for item in crossings(rows, result["finish"], 2)["observations"]
            if abs(item["ds_m"]) > RANGE
        ]
        result["bounds"] = [
            next(
                (i for i, q in enumerate(rows) if q[0] >= j * result["finish"] / 3),
                None,
            )
            for j in range(3)
        ]
    if key == "84010":
        spans = segments(rows)
        result["prepare"] = [[a, b, nearest(rears, range(a, b + 1))] for a, b in spans]
        result["waiting"] = sum(b - a + 1 for a, b in spans) / 10
        result["slow"] = sum(q[14] == "prepare" and q[1] < 4.5 for q in rows) / 10
        result["prepAt"] = nearest(
            rears, (i for a, b in spans for i in range(a, b + 1))
        )
    return result


def pair(root, key, old, new):
    records = []
    reference = None
    for version, scores in [("n", old), ("o", new)]:
        path = root / f"round_{version}23" / f"{key}.json.gz"
        if sha256(path.read_bytes()).hexdigest() != scores[key]["trace_sha256"]:
            raise ValueError(f"Digest differs from the manifest: {path.name}")
        with gzip.open(path) as stream:
            raw = json.load(stream)
        signature = raw["params"], raw["route"]["geometry"], raw["route"]["finish"]
        if records and reference != signature:
            raise ValueError(f"Unpaired geometry or traffic for {key}")
        reference = signature
        records.append(extract(key, raw, scores[key]))
        del raw
    return records


def metrics(score):
    if score is None:
        return None
    counts = score.get("ego_counts", {})
    quality = score["quality"]
    return {
        "ok": score["ok"],
        "issues": [k for k, passed in score["checks"].items() if not passed],
        "time": score["frames"] / 10,
        "distance": score["distance_m"] / 1000,
        "gap": score["gap_m"],
        "rear": score["rear_gap_m"],
        "peak": quality["brake_jerk_peak"],
        "mean": quality["brake_jerk_mean"],
        "changes": counts.get("complete", 0),
        "aborts": counts.get("abort", 0),
    }


def batch(previous, current, old, new):
    reference = summary(current / "reference")
    control = summary(current / "matched")
    fixed_short = summary(previous / "cutins")
    if not fixed_short:
        fixed_short = json.loads(
            (BASE / "docs/development/R23N/cutins.json").read_bytes()
        )
    if (
        set(reference) != set(control)
        or set(reference) & set(old)
        or not reference.keys() <= new.keys()
    ):
        raise ValueError("Invalid arms in the blind long-road comparison")
    result = []
    for short, prior, scores in (
        (False, old, new),
        (True, fixed_short, summary(current / "cutins")),
    ):
        if prior.keys() - scores.keys():
            raise ValueError("Candidate does not cover all prior scenarios")
        for key in sorted(scores, key=int):
            if not key.isdecimal():
                raise ValueError("Expected a numeric scenario ID")
            blind = key not in prior
            if not short and blind and key not in reference:
                raise ValueError("Missing reference drive")
            result.append(
                {
                    "id": key,
                    "short": short,
                    "blind": blind,
                    "n": metrics(prior.get(key) or reference.get(key)),
                    "matched": metrics(control.get(key)),
                    "o": metrics(scores[key]),
                }
            )
    return result


def build(root, out):
    previous, current = root / "round_n23", root / "round_o23"
    old = summary(previous)
    new = summary(current)
    payload = {
        "cases": {key: pair(root, key, old, new) for key in ROUTES},
        "results": batch(previous, current, old, new),
        "phases": PHASES,
    }
    packed = json.dumps(payload, separators=(",", ":"), allow_nan=False).replace(
        "<", r"\u003c"
    )
    template = Path(__file__).with_name("viewer.html").read_text(encoding="utf-8")
    if template.count("__STUDIO_PAYLOAD__") != 1:
        raise ValueError("Missing replay payload slot")
    out.write_text(template.replace("__STUDIO_PAYLOAD__", packed), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    build(args.root.resolve(), args.out.resolve())
