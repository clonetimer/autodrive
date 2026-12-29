"""Re-score both versions using the same definitions and recorded states."""

import argparse
import gzip
import json
from collections import Counter
from pathlib import Path

from campaign import read, score, sha


def metrics(root, short, key, params, current):
    result = {}
    for version in ("i", "j"):
        folder = root / f"round_{version}23"
        path = (folder / "cutins" if short else folder) / f"{key}.json.gz"
        with gzip.open(path) as f:
            data = json.load(f)
        assert data["seed"] == int(key) and data["params"] == params
        if version == "i":
            geometry = data["route"]["geometry"]
        assert geometry == data["route"]["geometry"]
        m = score(data, short)
        assert version == "i" or {**m, "trace_sha256": sha(path)} == current
        counts = Counter(e[1] for e in data["events"])
        result[version] = {
            "sha256": sha(path),
            "failed_checks": [k for k, v in m["checks"].items() if not v],
            "time_s": len(data["rows"]) / 10,
            "prepare_s": sum(r[14] == "prepare" for r in data["rows"]) / 10,
            "completions": counts["complete"],
            "aborts": counts["abort"],
            "gap_m": m["gap_m"],
            "margin_m": m["margin_m"],
            "ttc_s": m["ttc_s"],
            "max_brake_step": m["max_brake_step"],
            **m["quality"],
        }
        del data
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    folder = args.root / "round_j23"
    result = {}
    for group, inputs in read(folder / "manifest.json")["inputs"].items():
        short = group == "cutins"
        summary = read((folder / group if short else folder) / "summary.json")
        result[group] = {
            k: metrics(args.root, short, k, p, summary[k])
            for k, p in inputs.items()
            if not k.startswith(("88", "89"))
        }
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    main()
