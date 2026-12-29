"""Post-hoc ablation of brake fade while approaching a stationary leader."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from unittest.mock import patch
import stop_probe
import transition
from episodes import read, put, sha, conditions


def prevent_fade(old, applied, v, gap, u):
    """Sustain service braking until kinetic stopping distance fits the gap."""
    if not (
        0.2 < v < 2.5 and 0 <= u < 0.25 and 0 < gap < 4 and old < 0 and applied < 0
    ):
        return applied
    # Stop behind a stationary target, using the same nominal service
    # gain as transition. Leave a half-metre reserve over the 2 m check.
    distance = max(0.10, gap - 2.5)
    request = min(0.45, v * v / (12 * distance))
    return min(applied, max(old - 0.065, -request))


class FinalApproach(transition.Transition):
    def control(self, goal, v, cars, lanes, enter):
        old = self.pedal
        target, urgent = super().control(goal, v, cars, lanes, enter)
        if (
            not (urgent or self.held or self.recover or self.target != self.lane)
            and target < v
        ):
            lead = min(
                (
                    (x, u)
                    for x, d, u, _, _ in self.tracks
                    if x > 0 and abs(d - self.centers[self.lane]) < 1.85
                ),
                default=None,
            )
            if lead:
                x, u = lead
                self.pedal = prevent_fade(old, self.pedal, v, x - 5, u)
        return target, urgent


def worker(spec):
    with patch.object(stop_probe, "Reserve", FinalApproach):
        return stop_probe.probe(spec)


def main(root, stress, previous, out, mode, n):
    ref = read(previous / "summary.json")
    assert ref["code"] == sha(Path(transition.__file__))
    assert sha(root / "policy.json") == read(root / "blind.json")["policy"]
    assert sha(root / "credit.json") == read(root / "credit-lock.json")["policy"]
    arms = {
        "q": {},
        "rl": read(root / "policy.json")["policy"],
        "credit": read(root / "credit.json")["policy"],
    }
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
    src = conditions() | {
        k: sha(Path(__file__).with_name(k + ".py"))
        for k in ("standstill", "transition", "ramp", "stop_probe")
    }
    data = dict(sources=src, previous=sha(previous / "summary.json"), pairs=pairs)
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
