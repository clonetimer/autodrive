"""Disclosed-case follow-up. Unchanged primary outcomes remain authoritative."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from unittest.mock import patch
import stop_probe
from episodes import read, put, sha, conditions


def stopping_distance(v, pedal):
    """Simulate the pedal ramp to moderate braking in 0.1 s increments.

    Nominal conservative simulation coefficients. Integrate the constant
    deceleration tail exactly. No change to the simulator dynamics.
    """
    distance = 0.0
    while pedal > -0.45 and v > 0:
        pedal = max(-0.45, pedal - 0.082)
        a = pedal * (3.0 if pedal > 0 else 6.0)
        dt = min(0.1, -v / a) if a < 0 else 0.1
        distance += v * dt + 0.5 * a * dt * dt
        v = max(0, v + dt * a)
    return distance + v * v / (2 * 0.45 * 6)


def tighten(prev, applied, v, target, gap, lead, acc):
    if not (
        prev > 0
        and applied > 0
        and target < v
        and 0 <= lead < v
        and v > 2.5
        and acc < -3.1
        and 0 < gap < 20
    ):
        return applied
    projected = gap + lead * lead / (2 * max(6.0, -acc)) - stopping_distance(v, prev)
    if projected >= 3:
        return applied
    # No additional brake or increase in applied throttle.
    return min(applied, max(0.0, prev - 0.105))


def worker(spec):
    with patch.object(stop_probe, "tighten", tighten):
        return stop_probe.probe(spec)


def main(rl, stress, dest, mode, n):
    arms = {
        "q": {},
        "rl": read(rl / "policy.json")["policy"],
        "credit": read(rl / "credit.json")["policy"],
    }
    assert sha(rl / "policy.json") == read(rl / "blind.json")["policy"]
    assert sha(rl / "credit.json") == read(rl / "credit-lock.json")["policy"]
    run = mode != "verify"
    if run:
        dest.mkdir()
        for a in arms:
            (dest / a).mkdir()
    tasks = []
    for subset, labels in [
        ("blind", ("q", "rl")),
        ("credit-blind", ("q", "rl", "credit")),
    ]:
        d = rl / subset
        data = read(d / "results.json")
        assert (
            sha(d / "results.json") == read(rl / (subset + "-audit.json"))["result_sha"]
        )
        for k, p in read(d / "inputs.json").items():
            if k.endswith("-stop"):
                for a in labels:
                    tasks.append((d, dest, k, a, p, data[k][a], arms[a], run))
    old = read(stress / "probe.json")
    assert sha(stress / "manifest.json") == old["manifest"]
    for k, p in read(stress / "manifest.json")["roads"].items():
        for a in ("q", "credit"):
            tasks.append(
                (
                    stress / "reference",
                    dest,
                    k,
                    a,
                    p,
                    {"sha": old["pairs"][k][a]["base"]},
                    arms[a],
                    run,
                )
            )
    assert len(tasks) == 184
    if mode == "focus":
        tasks = [t for t in tasks if t[2] in ("118005-stop", "112029-stop")]
    pairs = {}
    with ProcessPoolExecutor(n, mp_context=get_context("spawn")) as pool:
        for k, a, rec in pool.map(worker, tasks):
            pairs.setdefault(k, {})[a] = rec
    assert {dest / a / (k + ".json.gz") for k, p in pairs.items() for a in p} == set(
        dest.rglob("*.json.gz")
    )
    output = dict(
        pairs=pairs,
        code=sha(Path(__file__)),
        driver=sha(Path(stop_probe.__file__)),
        sources=conditions(),
    )
    path = dest / "summary.json"
    if run:
        put(path, output)
    assert read(path) == output
    for k, rows in pairs.items():
        for a, item in rows.items():
            if item["first"] is not None or item["after"]["failed"]:
                print(
                    k,
                    a,
                    item["first"],
                    item["before"]["gap"],
                    item["after"]["gap"],
                    item["after"]["failed"],
                )
    return int(any(v["after"]["failed"] for p in pairs.values() for v in p.values()))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    for k in ["learning", "stress", "out"]:
        ap.add_argument(k, type=Path)
    ap.add_argument("mode", choices=["focus", "run", "verify"])
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    raise SystemExit(main(a.learning, a.stress, a.out, a.mode, a.workers))
