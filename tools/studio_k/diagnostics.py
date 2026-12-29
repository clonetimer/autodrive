"""Audit local stopping comfort and the downstream stream on recorded states."""

import argparse
import gzip
import json
from itertools import pairwise
from pathlib import Path
from statistics import mean


def read(path):
    with gzip.open(path) as handle:
        return json.load(handle)


def stop_metrics(q, start, end):
    # Frame-aligned differences, same definition as campaign.quality.
    speed = [r[1] for r in q]
    acc = [10 * (v1 - v0) for v0, v1 in pairwise(speed)]
    jerk = [
        (10 * abs(acc[i] - acc[i - 1]), i)
        for i in range(max(1, start), min(len(acc), end + 1))
        if min(q[i - 1][2], q[i][2]) < -0.04
    ]
    val, pos = max(jerk, default=(0, None))
    return {
        "peak_jerk": val,
        "peak_frame": pos,
        "mean_jerk": mean(x for x, _ in jerk) if jerk else 0,
        "braking_samples": len(jerk),
    }


def scenario(d):
    rows = d["rows"]
    holds = []
    for r in d["metrics"].get("retention", []):
        at = r["first"]
        if at is not None:
            holds.append(
                {
                    **r,
                    **stop_metrics(rows, r["begin"], r["end"]),
                    "settling": stop_metrics(rows, at - 8, at + 2),
                }
            )
    final = [r for r in rows if r[0] >= d["route"]["finish"] * 2 / 3]
    farthest = [max(a[0] for a in q[9]) for q in final]
    # Neither indicator is part of the acceptance logic.
    counts = [sum(abs(a[0]) < 60 for a in q[9]) for q in final]
    empty = longest = 0
    for n in counts:
        empty = 0 if n else empty + 1
        longest = max(longest, empty)
    return {
        "holds": holds,
        "empty_s": counts.count(0) / 10,
        "longest_empty_s": longest / 10,
        "final_mean_cars": mean(counts),
        "max_lead_over_group_m": max(0, -min(farthest)),
        "frames": len(rows),
        "events": d["events"],
    }


def compare(root):
    output = {}
    for code in ("82003", "88005", "88007", "90001", "90003"):
        baseline = "paired_trial/j" if code.startswith("90") else "round_j23"
        a = read(root / baseline / (code + ".json.gz"))
        b = read(root / "round_k23" / (code + ".json.gz"))
        assert (
            a["params"] == b["params"]
            and a["route"]["geometry"] == b["route"]["geometry"]
        )
        output[code] = {"j": scenario(a), "k": scenario(b)}
        if code == "90001":
            for key, original in (("J-ego_K-traffic", b), ("K-ego_J-traffic", a)):
                mixed = read(root / "ablation_k23" / key / (code + ".json.gz"))
                assert original["params"] == mixed["params"]
                output[code][key] = {
                    "same_rows": mixed["rows"] == original["rows"],
                    "same_events": mixed["events"] == original["events"],
                    **scenario(mixed),
                }
                del mixed
        del a, b
    return output


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    print(
        json.dumps(
            compare(ap.parse_args().root), ensure_ascii=False, allow_nan=False, indent=2
        )
    )
