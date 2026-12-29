"""Paired disclosed probes. Vary slow-leader onset independently of road length."""

import argparse
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_p import campaign as c


def inputs():
    # Reuse a disclosed geometry and sensing stream. These interventions
    # intentionally share a seed, so none is a fresh holdout.
    for onset in (350, 420, 470):
        params = c.regression()["cutins"]["101007"]
        params["traffic"][1]["speeds"].append([onset, 6.5])
        yield onset, params


def trial(root, mode):
    if mode == "run":
        root.mkdir()
    out = {}
    for onset, p in inputs():
        pair = {}
        for ref in (True, False):
            label = "O" if ref else "P"
            folder = root / f"{onset}-{label}"
            if mode == "run":
                c.directory(folder)
            score = c.worker((folder, "cutins", "101007", p, mode, ref))
            with gzip.open(folder / "cutins/101007.json.gz") as f:
                d = json.load(f)
            pair[label] = {
                "sha256": score["trace_sha256"],
                "ok": score["ok"],
                "gap_m": score["gap_m"],
                "failed": [k for k, v in score["checks"].items() if not v],
                "events": d["events"],
                "frames": score["frames"],
                "start_remaining_m": [
                    d["route"]["finish"] - d["rows"][i][0]
                    for i, kind, *_ in d["events"]
                    if kind == "start"
                ],
            }
        out[str(onset)] = pair
    path = root / "terminal-probes.json"
    if mode == "run":
        c.audit.publish(path, out)
    assert c.audit.read(path) == out
    return out


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["run", "verify"])
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    print(json.dumps(trial(args.root, args.mode), indent=2))
