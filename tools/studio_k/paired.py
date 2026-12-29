"""Compare all paired runs including coverage or driving failures."""

import argparse
import json
from pathlib import Path

DOCS = Path(__file__).resolve().parents[2] / "docs/development/R23J"


def read(path):
    return json.loads(path.read_bytes())


def compact(m):
    q = m["quality"]
    counts = m["ego_counts"]
    last = m["interaction_metrics"]["thirds"][2]
    return dict(
        ok=m["ok"],
        failed=[k for k, v in m["checks"].items() if not v],
        collision_or_exit=bool(m["bad"] or m["npc"]),
        route_complete=m["checks"]["route"],
        time_s=m["frames"] / 10,
        length_m=m["length"],
        margin_m=m["margin_m"],
        gap_m=m["gap_m"],
        max_brake_step=m["max_brake_step"],
        **q,
        completed=counts.get("complete", 0),
        aborted=counts.get("abort", 0),
        final_near=last["near_mean"],
        final_moves=last["moves"],
        stops=len(m["stops"]),
        launch_s=m["launch_s"],
        sha256=m["trace_sha256"],
    )


def aggregate(runs):
    seconds = sum(r["time_s"] for r in runs)
    km = sum(r["length_m"] for r in runs) / 1000
    brakes = sum(r["brake_frames"] for r in runs)
    return {
        "routes": len(runs),
        "passed": sum(r["ok"] for r in runs),
        "finished": sum(r["route_complete"] for r in runs),
        "collision_or_exit": sum(r["collision_or_exit"] for r in runs),
        "km": km,
        "time_s": round(seconds, 1),
        "kph": km * 3600 / seconds,
        "completed": sum(r["completed"] for r in runs),
        "aborted": sum(r["aborted"] for r in runs),
        "min_gap_m": min(r["gap_m"] for r in runs),
        "max_brake_step": max(r["max_brake_step"] for r in runs),
        "hard_brake_frames": sum(r["hard_brake_frames"] for r in runs),
        "peak_jerk": max(r["brake_jerk_peak"] for r in runs),
        "mean_jerk": sum(r["brake_jerk_mean"] * r["brake_frames"] for r in runs)
        / brakes
        if brakes
        else None,
    }


def report(root):
    old = read(DOCS / "summary.json") | read(DOCS / "supplement-j.json")
    new = read(root / "reference/summary.json")
    current = read(root / "summary.json")
    result = {}
    matched = read(root / "matched/summary.json")["results"]
    assert set(new) == set(matched)
    assert set(current) == (
        set(read(root / "regression.json")["inputs"]["roads"]) | set(new)
    )
    for name, inputs in [("known", old), ("blind", new), ("matched_traffic", matched)]:
        keys = sorted(current.keys() & inputs.keys())
        pairs = {}
        for key in keys:
            j, k = compact(inputs[key]), compact(current[key])
            assert abs(j["length_m"] - k["length_m"]) < 0.02
            pairs[key] = {
                "j": j,
                "k": k,
                "delta_s": round(k["time_s"] - j["time_s"], 1),
            }
        if not pairs or not all(
            p[v]["route_complete"] for p in pairs.values() for v in ["j", "k"]
        ):
            totals = None
        else:
            totals = {v: aggregate([p[v] for p in pairs.values()]) for v in ["j", "k"]}
            totals["delta_s"] = round(totals["k"]["time_s"] - totals["j"]["time_s"], 1)
        result[name] = {"pairs": pairs, "totals": totals}
    assert set(old).isdisjoint(new)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    print(
        json.dumps(
            report(parser.parse_args().folder),
            ensure_ascii=False,
            indent=2,
            allow_nan=False,
        )
    )
