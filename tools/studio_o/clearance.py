"""Rear clearance and closing-time diagnostics for recorded 10 Hz drives.

The standard score_f23 TTC covers leaders only. Here the complementary proxy
uses positive follower-minus-ego speed, not a projected collision trajectory.
The metrics are descriptive and never change a drive's acceptance status.
"""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from math import hypot, isclose
from pathlib import Path

CLOSING = 0.5
WINDOW = 3.0
DEFINITION = "score_f23-rear-v1"


def read(path):
    return json.loads(path.read_bytes())


def measure(rows):
    """Use score_f23's lateral filter, centre distance and nominal length."""
    gap = forward = closest = quickest = None
    low_frames = 0
    for tick, q in enumerate(rows):
        low = False
        for actor, (ds, off, speed, x, y, _) in enumerate(q[9]):
            if abs(off - q[3]) >= 2.2:
                continue
            g = hypot(x - q[10], y - q[11]) - 5
            if gap is None or g < gap:
                gap = g
            relative = speed - q[1]
            if ds >= 0:
                if relative < -CLOSING:
                    t = max(g, 0) / -relative
                    if forward is None or t < forward:
                        forward = t
                continue

            ttc = max(g, 0) / relative if relative > CLOSING else None
            low |= ttc is not None and ttc < WINDOW
            nearer = closest is None or g < closest["gap_m"]
            sooner = ttc is not None and (quickest is None or ttc < quickest["ttc_s"])
            if nearer or sooner:
                event = {
                    "frame": tick,
                    "actor": actor,
                    "phase": q[14],
                    "station_m": q[0],
                    "gap_m": g,
                    "ego_mps": q[1],
                    "follower_mps": speed,
                    "closing_mps": relative,
                    "ttc_s": ttc,
                }
                if nearer:
                    closest = event
                if sooner:
                    quickest = event
        low_frames += int(low)
    return {
        "frames": len(rows),
        "gap_m": gap,
        "ttc_s": forward,
        "rear_gap_m": closest["gap_m"] if closest else None,
        "rear_ttc_s": quickest["ttc_s"] if quickest else None,
        "rear_gap_event": closest,
        "rear_ttc_event": quickest,
        "ttc_under_3_frames": low_frames,
    }


def check(key, metrics, score):
    for field in ("seed", "trace_sha256", "frames", "gap_m", "rear_gap_m", "ttc_s"):
        expected = int(key) if field == "seed" else score[field]
        value = metrics[field]
        if (
            field in ("gap_m", "rear_gap_m", "ttc_s")
            and None not in (value, expected)
            and isclose(value, expected, rel_tol=0, abs_tol=1e-9)
        ):
            continue
        if value != expected:
            raise ValueError(f"{key}: inconsistent {field}")
    count = metrics["ttc_under_3_frames"]
    t = metrics["rear_ttc_s"]
    if (
        not isinstance(count, int)
        or not 0 <= count <= metrics["frames"]
        or bool(count) != (t is not None and t < WINDOW)
    ):
        raise ValueError(f"{key}: inconsistent rear TTC exposure")
    for field, metric in (("rear_gap", "gap_m"), ("rear_ttc", "ttc_s")):
        event = metrics[field + "_event"]
        if (event[metric] if event else None) != metrics["rear_" + metric]:
            raise ValueError(f"{key}: inconsistent {field} event")
        if event is not None:
            closing = event["follower_mps"] - event["ego_mps"]
            ttc = max(event["gap_m"], 0) / closing if closing > CLOSING else None
            if (
                event["closing_mps"] != closing
                or event["ttc_s"] != ttc
                or not 0 <= event["frame"] < metrics["frames"]
                or event["gap_m"] < metrics["rear_gap_m"]
                or (ttc is not None and (t is None or ttc < t))
            ):
                raise ValueError(f"{key}: inconsistent {field} values")


def inspect(job):
    path, key, score = job
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    if digest != score["trace_sha256"]:
        raise ValueError(f"{path}: trace SHA-256 mismatch")
    data = json.loads(gzip.decompress(raw))
    metrics = {"seed": data["seed"], "trace_sha256": digest, **measure(data["rows"])}
    check(key, metrics, score)
    return metrics


def totals(records):
    affected = [k for k, r in records.items() if r["ttc_under_3_frames"]]
    result = {
        "routes": len(records),
        "frames": sum(r["frames"] for r in records.values()),
        "ttc_under_3_frames": sum(r["ttc_under_3_frames"] for r in records.values()),
        "ttc_under_3_routes": len(affected),
        "affected": affected,
    }
    for field in ("rear_gap_m", "rear_ttc_s"):
        values = [(r[field], k) for k, r in records.items() if r[field] is not None]
        result[field], result[field + "_route"] = min(values, default=(None, None))
        result[field + "_routes"] = len(values)
    return result


def report(root, workers=2, scope="all", baseline=None):
    current, previous = root / "round_o23", root / "round_n23"
    result = {"definition": DEFINITION}
    groups = {}
    cached = {}
    if scope != "blind":
        old = read(previous / "summary.json")
        arms = {"n": (previous, old)}
        if scope != "baseline":
            reg = read(current / "regression.json")
            if old.keys() != reg["inputs"]["roads"].keys():
                raise ValueError("Different known cohorts")
            arms["o"] = (current, reg["results"])
            if baseline:
                cache = read(baseline)
                saved = cache["known"]["pairs"]
                if cache["definition"] != DEFINITION or saved.keys() != old.keys():
                    raise ValueError("Unmatched N baseline")
                for key, score in old.items():
                    check(key, saved[key]["n"], score)
                    cached[key, "n"] = saved[key]["n"]
        groups["known"] = (sorted(old), arms)
    if scope in ("all", "blind"):
        fresh = read(current / "manifest.json")["inputs"]["roads"]
        ref, control = current / "reference", current / "matched"
        arms = {
            "n": (ref, read(ref / "summary.json")),
            "matched": (control, read(control / "summary.json")),
            "o": (current, read(current / "summary.json")),
        }
        if any(arms[label][1].keys() != fresh.keys() for label in ("n", "matched")):
            raise ValueError("Different blind cohorts")
        if scope == "all" and fresh.keys() & old.keys():
            raise ValueError("Overlapping cohorts")
        groups["blind"] = (sorted(fresh), arms)

    with ProcessPoolExecutor(max_workers=workers) as executor:
        for name, (keys, arms) in groups.items():
            jobs = {}
            for key in keys:
                for label, (folder, scores) in arms.items():
                    if (key, label) in cached:
                        continue
                    path = folder / f"{key}.json.gz"
                    # Reuse archived O bytes only for identical N hashes.
                    if (
                        name == "known"
                        and label == "n"
                        and "o" in arms
                        and not path.exists()
                        and scores[key]["trace_sha256"]
                        == arms["o"][1][key]["trace_sha256"]
                    ):
                        path = current / path.name
                    jobs[key, label] = (path, key, scores[key])
            measured = dict(
                zip(jobs, executor.map(inspect, jobs.values()), strict=True)
            )
            measured.update(cached)
            result[name] = {
                "pairs": {k: {a: measured[k, a] for a in arms} for k in keys},
                "totals": {a: totals({k: measured[k, a] for k in keys}) for a in arms},
            }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument(
        "--scope", choices=["baseline", "known", "blind", "all"], default="all"
    )
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument(
        "--baseline",
        type=Path,
        help="Previously verified --scope baseline or full output for the known N arm",
    )
    args = parser.parse_args()
    print(
        json.dumps(
            report(args.root, args.workers, args.scope, args.baseline),
            indent=2,
            allow_nan=False,
        )
    )
