"""Post-regression paired check of final approach, separate from the L holdout."""

import argparse
import gzip
import json
import secrets
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from random import Random
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_l import campaign as c
from tools.studio_l import settle


def sample(token, initial):
    rng = Random(token)
    inputs = {}
    for j, index in enumerate((3, 9, 9, 3)):
        length = rng.uniform(5, 7.5) + 2.5 * (j % 2)
        inputs[str(95000 + j)] = c.audit.sample(rng, index, length)
    history = c.history()
    seen = history["roads"] | history["cutins"] | initial["roads"] | initial["cutins"]
    for group in ("blind", "regression", "stress", "navigation_trial"):
        seen.update(
            c.audit.read(c.DOCS.parent / "R23H" / group / "manifest.json")["cases"]
        )
    seen.update(c.audit.read(c.DOCS.parent / "R23I/manifest.json")["cases"])
    assert seen.keys().isdisjoint(inputs)
    for key in ("arcs", "traffic"):
        all_cases = seen | inputs
        assert len(
            {json.dumps(p[key], sort_keys=True) for p in all_cases.values()}
        ) == len(all_cases)
    return inputs


def run(job):
    path, mode, arm, key, params = job
    cls = settle.PredictivePlanner if arm == "L" else settle.FinalApproach
    with patch.object(c.simulation, "CooperativePlanner", cls):
        _, score = c.audit.job((path / arm, "roads", key, params, mode))
    with gzip.open(path / arm / (key + ".json.gz")) as f:
        rows = json.load(f)["rows"]
    # The queue generator specifies actor zero as the lead during each stop.
    pulses = [
        max([0] + [q[2] for q in rows[a:b] if q[9][0][2] < 0.4])
        for a, b in params["stops"]
    ]
    return {"metrics": score, "stationary_lead_throttle": pulses}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    folder = args.root / "queue_probe"
    prior = args.root / "round_l23/manifest.json"
    record = args.root / "settle_l23/summary.json"
    sources = c.fingerprint() | {
        "settle": c.audit.sha(Path(settle.__file__)),
        "study": c.audit.sha(Path(__file__)),
        "prior_manifest": c.audit.sha(prior),
        "known": c.audit.sha(record),
    }
    cases = c.audit.read(record)["results"]
    assert all(m["metrics"]["ok"] for m in cases.values())
    initial = c.audit.read(prior)["inputs"]
    if args.mode == "run":
        folder.mkdir()
        for name in ("L", "candidate"):
            (folder / name).mkdir()
        token = secrets.token_hex(32)
        c.audit.publish(
            folder / "manifest.json",
            {"sources": sources, "token": token, "inputs": sample(token, initial)},
        )
    sealed = c.audit.read(folder / "manifest.json")
    assert (
        sources == sealed["sources"]
        and sample(sealed["token"], initial) == sealed["inputs"]
    )
    jobs = [
        (folder, args.mode, name, k, p)
        for k, p in sealed["inputs"].items()
        for name in ("L", "candidate")
    ]
    with ProcessPoolExecutor(max_workers=args.workers, max_tasks_per_child=1) as pool:
        summary = {"L": {}, "candidate": {}}
        for (_, _, name, k, _), m in zip(jobs, pool.map(run, jobs), strict=True):
            summary[name][k] = m
            print(
                k, name, m["metrics"]["ok"], m["stationary_lead_throttle"], flush=True
            )
    assert c.audit.sha(Path(settle.__file__)) == sources["settle"]
    assert all(sources[k] == v for k, v in c.fingerprint().items())
    if args.mode == "run":
        c.audit.publish(folder / "summary.json", summary)
    assert c.audit.read(folder / "summary.json") == summary


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    main()
