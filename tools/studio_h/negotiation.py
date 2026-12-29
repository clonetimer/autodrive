"""Check yield outcomes from driver commands and measured movement.

A close-in-time match is descriptive only. No decision or pass/fail rule
depends on these statistics. The first 85 seconds are excluded.
"""

import argparse
import gzip
import json
import sys
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
from interaction_metrics import summarize


def audit(trace, record):
    assert sha256(trace.read_bytes()).hexdigest() == record["trace_sha256"]
    with gzip.open(trace) as f:
        data = json.load(f)
    measured = summarize(data)
    assert measured == record["interaction_metrics"]
    requests = {}
    pairs = []
    total = 0
    for tick, action, driver, target in data["flow_events"]:
        if action == "yield":
            total += 1
            # Track the most recent yield per requester. A later request in
            # another lane must not be credited for an unrelated manoeuvre.
            offset = data["rows"][tick][9][driver][1]
            requests[target] = tick, driver, round(-offset / 3.5)
            continue
        if action != "start" or driver not in requests:
            continue
        when, follower, lane = requests.pop(driver)
        if lane != target or not 0 < tick - when <= 50:
            continue
        path = data["rows"][tick : tick + 61]
        positions = [r[9][driver][1] for r in path]
        settled = any(
            all(abs(x + lane * 3.5) < 0.35 for x in positions[i - 5 : i + 1])
            for i in range(5, len(positions))
        )
        if settled:
            pairs.append([when, tick, driver, follower, lane])
    entries = [
        e
        for e in measured["events"]
        if e["third"] and e["into_ego"] and e["ds"] > 0 and e["frame"] >= 850
    ]
    return {
        "yield_events": total,
        "settled_after_yield": pairs,
        "front_entries": len(entries),
        "front_20m": sum(e["ds"] < 20 for e in entries),
        "closest_entry_m": min((e["ds"] for e in entries), default=None),
        "brake_transitions": sum(e["brake_frame"] is not None for e in entries),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    results = json.loads((args.group / "summary.json").read_bytes())
    trace = {
        key: audit(args.group / f"{key}.json.gz", row) for key, row in results.items()
    }
    args.out.write_text(json.dumps(trace, separators=(",", ":")), encoding="utf-8")
    print(
        args.group.name,
        "yields",
        sum(x["yield_events"] for x in trace.values()),
        "followed by a settled move",
        sum(len(x["settled_after_yield"]) for x in trace.values()),
        "front entries within 20m",
        sum(x["front_20m"] for x in trace.values()),
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions are required")
    main()
