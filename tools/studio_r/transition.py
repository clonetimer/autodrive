"""Test a common bound across the throttle-to-brake transition on known cases."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from unittest.mock import patch
import stop_probe
import ramp
from episodes import read, sha, put, conditions


def command(old, current, speed, gap, u, acceleration):
    if not (0 < gap < 20 and acceleration < -3.1 and 0 <= u < speed and speed > 2.5):
        return current
    clearance = (
        gap + u * u / (2 * max(6.0, -acceleration)) - ramp.stopping_distance(speed, old)
    )
    if clearance >= 3.0:
        return current
    # Limit only the additional service demand. Never weaken another brake.
    return min(current, max(-0.45, old - 0.105))


class Transition:
    def control(self, goal, v, cars, lanes, enter):
        old = self.pedal
        target, urgent = super().control(goal, v, cars, lanes, enter)
        if (
            not urgent
            and self.flags == "brake"
            and target < v
            and not self.recover
            and self.target == self.lane
        ):
            front = min(
                (
                    (x, u, a)
                    for x, d, u, _, a in self.tracks
                    if x > 0 and abs(d - self.centers[self.lane]) < 1.85
                ),
                default=None,
            )
            if front:
                x, u, a = front
                self.pedal = command(old, self.pedal, v, x - 5, u, a)
        return target, urgent


def worker(spec):
    with patch.object(stop_probe, "Reserve", Transition):
        return stop_probe.probe(spec)


def main(root, stress, previous, out, mode, n):
    ref = read(previous / "summary.json")
    assert ref["code"] == sha(Path(ramp.__file__)) and ref["driver"] == sha(
        Path(stop_probe.__file__)
    )
    assert ref["sources"] == conditions()
    arms = {
        "q": {},
        "rl": read(root / "policy.json")["policy"],
        "credit": read(root / "credit.json")["policy"],
    }
    assert sha(root / "policy.json") == read(root / "blind.json")["policy"]
    assert sha(root / "credit.json") == read(root / "credit-lock.json")["policy"]
    runs = []
    for folder, cohort in [
        (root / "blind", read(root / "blind.json")["input"]),
        (root / "credit-blind", read(root / "credit-lock.json")["inputs"]),
        (stress / "reference", read(stress / "manifest.json")["roads"]),
    ]:
        for k, p in cohort.items():
            if not k.endswith("-stop"):
                continue
            for arm, rec in ref["pairs"][k].items():
                runs.append(
                    (
                        folder,
                        out,
                        k,
                        arm,
                        p,
                        {"sha": rec["base"]},
                        arms[arm],
                        mode == "run",
                    )
                )
    assert len(runs) == 184
    if mode == "run":
        out.mkdir()
        for a in arms:
            (out / a).mkdir()
    pairs = {}
    with ProcessPoolExecutor(n, mp_context=get_context("spawn")) as pool:
        for k, arm, rec in pool.map(worker, runs):
            assert rec["before"] == ref["pairs"][k][arm]["before"]
            pairs.setdefault(k, {})[arm] = rec
    assert {out / a / (k + ".json.gz") for k, v in pairs.items() for a in v} == set(
        out.rglob("*.json.gz")
    )
    path = out / "summary.json"
    data = dict(
        code=sha(Path(__file__)), previous=sha(previous / "summary.json"), pairs=pairs
    )
    if mode == "run":
        put(path, data)
    assert read(path) == data
    fail = [
        (k, a, v["after"]["failed"])
        for k, p in pairs.items()
        for a, v in p.items()
        if v["after"]["failed"]
    ]
    print("Cases", len(pairs), "episodes", len(runs), "failed", fail)
    return int(bool(fail))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    for k in ("root", "stress", "previous", "output"):
        ap.add_argument(k, type=Path)
    ap.add_argument("mode", choices=["run", "verify"])
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()
    raise SystemExit(
        main(
            args.root, args.stress, args.previous, args.output, args.mode, args.workers
        )
    )
