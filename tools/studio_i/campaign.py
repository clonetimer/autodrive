"""Reproduce sealed H-to-I comparisons and audit native close entries."""

import argparse
import gzip
import json
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
from cutins import scenario

from campaign_h23 import task
from cases_h23 import sample
from runner import publish
from simulation import evaluate
from validate import policy


def read(p):
    return json.loads(p.read_bytes())


def execute(arguments):
    root, key, p, method = arguments
    m = task(root, key, p, method)
    path = root / (key + ".json")
    if method == "run":
        publish(path, m)
    assert read(path) == m
    return m


def audit_short(folder):
    cases = read(folder / "manifest.json")
    assert cases["sources"] == policy()
    results = read(folder / "summary.json")
    assert set(cases["cases"]) == set(results) == {str(87000 + k) for k in range(12)}
    for k, r in results.items():
        with gzip.open(folder / (k + ".json.gz")) as stream:
            raw = json.load(stream)
        assert raw["params"] == scenario(int(k) - 87000) == cases["cases"][k]
        assert raw["seed"] == int(k)
        m = evaluate(raw)
        assert m == r["metrics"] == raw["metrics"]
        entry = next((x for x in m["cutins"] if x[1] == 1), None)
        assert entry == r["entry"]
        assert r["passed"] == (m["ok"] and entry is not None and 0 < entry[2] < 20)
    return sum(v["passed"] for v in results.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    root = args.root
    manifest = read(root / "manifest.json")
    assert manifest["sources"] == policy()
    cases = manifest["cases"]
    rng = random.Random(manifest["token"])
    known = {}
    previous = Path(__file__).resolve().parents[2] / "docs/development/R23H"
    for g in ("regression", "stress", "blind", "navigation_trial"):
        known.update(read(previous / g / "manifest.json")["cases"])
    for k in ("82003", "82004", "82005", "84010", "85002"):
        assert cases[k] == known[k]
    for j, index in enumerate((4, 10, 5, 11, 4, 10)):
        km = rng.uniform(5, 7.5) if j % 2 == 0 else rng.uniform(7.5, 10)
        assert cases[str(86000 + j)] == sample(rng, index, km)
    assert len(cases) == 11
    union = {**known, **cases}
    for key in ("arcs", "traffic"):
        assert len({json.dumps(v[key], sort_keys=True) for v in union.values()}) == len(
            union
        )
    with ProcessPoolExecutor(max_workers=3, max_tasks_per_child=1) as pool:
        verified = dict(
            zip(
                cases,
                pool.map(execute, [(root, k, v, args.mode) for k, v in cases.items()]),
                strict=True,
            )
        )
    assert policy() == manifest["sources"]
    cut = audit_short(root / "cutins")
    total = sum(v["ok"] for v in verified.values())
    print(
        "long",
        total,
        "of 11, including fresh",
        sum(v["ok"] for k, v in verified.items() if k.startswith("86")),
        "of 6, close entries",
        cut,
        "of 12",
    )
    return int(total != 11 or cut != 12)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    raise SystemExit(main())
