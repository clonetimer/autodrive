"""Include all paired routes, even when a coverage check fails."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_k.paired import aggregate, compact, read

DOCS = ROOT / "docs/development/R23M"


def report(root):
    known = read(root / "regression.json")["inputs"]["roads"]
    blind = read(root / "manifest.json")["inputs"]["roads"]
    old = read(DOCS / "summary.json")
    new = read(root / "reference/summary.json")
    current = read(root / "summary.json")
    assert set(old).isdisjoint(blind) and set(new) == set(blind)
    assert set(current) == set(known) | set(blind)
    result = {}
    for name, inputs, ref in [("known", known, old), ("blind", blind, new)]:
        pairs = {}
        for key in sorted(inputs):
            base = compact(ref[key])
            actual = compact(current[key])
            assert abs(base["length_m"] - actual["length_m"]) < 0.02
            pairs[key] = {
                "m": base,
                "n": actual,
                "delta_s": round(actual["time_s"] - base["time_s"], 1),
            }
        totals = None
        if pairs and all(
            p[v]["route_complete"] for p in pairs.values() for v in ["m", "n"]
        ):
            totals = {v: aggregate([p[v] for p in pairs.values()]) for v in ["m", "n"]}
            totals["delta_s"] = round(totals["n"]["time_s"] - totals["m"]["time_s"], 1)
        result[name] = {"pairs": pairs, "totals": totals}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    print(json.dumps(report(parser.parse_args().folder), indent=2, allow_nan=False))
