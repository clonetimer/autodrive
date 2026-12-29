"""Recompute commands and intervention counts from causal sensed state."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "studio/driving"))
from planner_k23 import CooperativePlanner
from planner_l23 import PredictivePlanner, closing_risk
from route_g23 import CorridorRoad
from sensing import Sensing

from tools.studio_k.diagnostics import read, scenario


class Trace:
    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        count = len(self.events)
        old = list(best)
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
        b = self.target
        if b != self.lane and best[b][1] < old[b][1]:
            self.stats["lower_transition_cap"] += 1
        if len(self.events) > count and self.events[-1][1] == "start":
            moves = [
                [j, round(x, 2), round(intent.evidence, 3)]
                for j, (intent, (x, *_)) in enumerate(zip(self.intents, self.tracks))
                if (
                    -20 < x < 0
                    and intent.lane == self.lane
                    and intent.destination == b
                    and intent.evidence >= 0.2
                    and abs(intent.lateral) > 0.1
                )
            ]
            self.entries.append(
                {
                    "frame": i,
                    "from": self.lane,
                    "to": b,
                    "approach": [
                        list(row) for row in self.slots(b) if closing_risk(*row, v)
                    ],
                    "shared_destination": moves,
                    "L_contested_at_start": PredictivePlanner.contested(
                        self, b, v, cars, s
                    ),
                }
            )

    def acceleration(self, goal, v):
        request = super().acceleration(goal, v)
        if request > CooperativePlanner.acceleration(self, goal, v):
            self.stats["feedforward"] += 1
        return request


class Base(Trace, CooperativePlanner):
    pass


class Candidate(Trace, PredictivePlanner):
    def contested(self, b, v, cars, s):
        veto = super().contested(b, v, cars, s)
        if veto:
            self.stats["contested_lane_ticks"] += 1
        return veto


def review(path, cls):
    d = read(path)
    r = d["rows"]
    p = cls.from_map(d["route"])
    p.road = CorridorRoad(d["route"])
    p.stats = Counter()
    p.entries = []
    observer = Sensing(d["seed"], d["params"]["lagged"])
    for i, q in enumerate(r):
        obs = observer.read([[x, y, u, h] for _, _, u, x, y, h in q[9]])
        out = p.frame(i, q[10], q[11], q[12], q[1], obs)
        if abs(q[2] - out[2]) > 1e-7 or abs(q[5] - out[5]) > 1e-7 or q[8] != out[8]:
            raise ValueError(f"Playback mismatch at {i} on {path.name}")
        if getattr(p, "stop_coast_until", -1) == i + 25:
            p.stats["stop_preview_release"] += 1
    assert p.events == d["events"]
    return {
        **scenario(d),
        "entries": p.entries,
        "interventions": p.stats,
        "follow_seconds": sum(q[14] == "follow" for q in r) / 10,
        "first_pass_s": {
            str(x): next(i for i, q in enumerate(r) if q[0] >= x) / 10
            for x in range(1000, int(d["route"]["finish"]), 1000)
        },
    }


def compare(root):
    return {
        code: {
            "k": review(root / "round_k23" / f"{code}.json.gz", Base),
            "l": review(root / "round_l23" / f"{code}.json.gz", Candidate),
        }
        for code in ("91003", "91000", "91006")
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    print(json.dumps(compare(ap.parse_args().root), allow_nan=False, indent=2))
