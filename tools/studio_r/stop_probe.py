"""Post-disclosure ablation on short roads. Never loaded by Studio or training."""

import argparse
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from unittest.mock import patch
from episodes import read, put, sha, conditions
from rollout import ShortPlanner, Release, simulation, action, save, approach
from recover import Sensing
from inspect_rl import stats


def tighten(prev, applied, v, target, gap, lead, acc):
    """Remove residual throttle sooner on a measured front braking wave."""
    if not (
        prev > 0
        and applied > 0
        and target < v
        and lead < v
        and v > 2.5
        and acc < -3.1
        and 0 < gap < 20
    ):
        return applied
    # Estimate how much room remains once positive torque winds down.
    # Use the simulator's existing lead deceleration and pedal slew units.
    coast = 0.1 * prev / 0.082
    available = gap + lead * lead / 12 - coast * v - 3
    if available > v * v / 6:
        return applied
    return min(applied, max(0.0, prev - 0.105))


class Reserve:
    def control(self, goal, v, cars, lanes, enter):
        old = self.pedal
        speed, urgent = super().control(goal, v, cars, lanes, enter)
        if (
            not urgent
            and self.flags == "brake"
            and self.pedal > 0
            and not self.recover
            and self.target == self.lane
        ):
            lead = min(
                (
                    (x, u, acc)
                    for x, d, u, _, acc in self.tracks
                    if x > 0 and abs(d - self.centers[self.lane]) < 1.85
                ),
                default=None,
            )
            if lead:
                x, u, acc = lead
                self.pedal = tighten(old, self.pedal, v, speed, x - 5, u, acc)
        return speed, urgent


def trial(table):
    class Plan(Release, Reserve, ShortPlanner):
        def choose(self, state):
            return action(table, state)

    return Plan


def verify_trace(d, table):
    plan = trial(table).from_map(d["route"])
    sense = Sensing(d["seed"], d["params"]["lagged"])
    for i, r in enumerate(d["rows"]):
        sensed = sense.read([[x, y, u, h] for _, _, u, x, y, h in r[9]])
        values = plan.frame(i, *r[10:13], r[1], sensed)
        assert all(values[j] == r[j] for j in (2, 5, 7, 8))
    assert plan.events == d["events"] and simulation.evaluate(d) == d["metrics"]
    return plan.release_log


def metrics(d):
    start = d["params"]["traffic"][1]["moves"][0][0]
    s, ctrl = stats(d, start)
    s["max_step"] = d["metrics"]["max_brake_step"]
    s["bad"] = d["bad"]
    s["npc"] = d["npc"]
    if not approach.observe(d)["exercised"]:
        s["failed"].append("missing_interaction")
    return s, ctrl


def probe(spec):
    root, out, k, arm, params, record, table, run = spec
    ref = root / arm / (k + ".json.gz")
    assert sha(ref) == record["sha"]
    with gzip.open(ref) as f:
        base = json.load(f)
    assert base["params"] == params and base["seed"] == int(k.split("-")[0])
    path = out / arm / (k + ".json.gz")
    if run:
        with patch.object(simulation, "ShortPlanner", trial(table)):
            data = simulation.drive(base["seed"], params)
        save(path, data)
    with gzip.open(path) as f:
        d = json.load(f)
    assert d["seed"] == base["seed"] and d["params"] == params
    votes = verify_trace(d, table)
    before, left = metrics(base)
    after, right = metrics(d)
    first = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b), None)
    return (
        k,
        arm,
        dict(
            before=before,
            after=after,
            first=first,
            sha=sha(path),
            base=sha(ref),
            votes=votes,
        ),
    )


def main(root, out, stage, n, extra=False):
    table = read(root / "policy.json")["policy"]
    lock = read(root / "blind.json")
    assert sha(root / "policy.json") == lock["policy"]
    cohort = "credit-blind" if extra else "blind"
    manifest = root / ("credit-lock.json" if extra else "blind.json")
    inputs = lock["input"]
    arms = {"q": {}, "rl": table}
    if extra:
        seal = read(manifest)
        assert sha(root / "credit.json") == seal["policy"]
        arms["credit"] = read(root / "credit.json")["policy"]
        inputs = seal["inputs"]
    result = read(root / cohort / "results.json")
    assert (
        sha(root / cohort / "results.json")
        == read(root / (cohort + "-audit.json"))["result_sha"]
    )
    assert inputs == read(root / cohort / "inputs.json")
    jobs = [
        (root / cohort, out, k, a, p, result[k][a], m, stage != "verify")
        for k, p in inputs.items()
        if k.endswith("-stop")
        for a, m in arms.items()
    ]
    assert len(jobs) == (72 if extra else 64)
    if stage == "focus":
        assert not extra
        jobs = [j for j in jobs if j[2] == "112029-stop"]
    if stage != "verify":
        out.mkdir()
        for a in arms:
            (out / a).mkdir()
    pairs = {}
    with ProcessPoolExecutor(n, mp_context=get_context("spawn")) as pool:
        for k, a, v in pool.map(probe, jobs):
            pairs.setdefault(k, {})[a] = v
    assert set(out.rglob("*.json.gz")) == {
        out / a / (k + ".json.gz") for k in pairs for a in arms
    }
    data = dict(
        code=sha(Path(__file__)),
        conditions=conditions(),
        input=sha(manifest),
        pairs=pairs,
    )
    path = out / "probe.json"
    if stage != "verify":
        put(path, data)
    assert read(path) == data
    for a in arms:
        print(
            a,
            [
                (k, p[a]["first"], p[a]["after"]["gap"], p[a]["after"]["failed"])
                for k, p in pairs.items()
                if p[a]["first"] is not None or p[a]["after"]["failed"]
            ],
        )
    return int(
        any(v["after"]["failed"] for pair in pairs.values() for v in pair.values())
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("stage", choices=["focus", "run", "verify"])
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--extra", action="store_true")
    a = ap.parse_args()
    raise SystemExit(main(a.root, a.out, a.stage, a.workers, a.extra))
