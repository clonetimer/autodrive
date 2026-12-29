"""Reconstruct the planner's vetoes from recorded 10 Hz state and noisy sensing."""

import argparse
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
from planner_k23 import CooperativePlanner
from route_g23 import CorridorRoad
from sensing import Sensing


class Tracer(CooperativePlanner):
    def decide(self, i, s, d, yaw, v, cars, best, value, rear, block, enter):
        old = len(self.events)
        a = self.lane
        super().decide(i, s, d, yaw, v, cars, best, value, rear, block, enter)
        if len(self.events) > old and self.events[-1][1] in ("abort", "start"):
            b = self.events[-1][3]
            seen = [
                (round(dx, 2), j, round(u, 2), round(acc, 2))
                for j, (dx, y, u, lat, acc) in enumerate(self.tracks)
                if -75 < dx < 0 and abs(y - self.centers[b]) < 1.85
            ]
            self.records.append(
                {
                    "frame": i,
                    "event": self.events[-1][1],
                    "source": a,
                    "target": b,
                    "station": round(s, 2),
                    "speed": round(v, 2),
                    "rear": b in rear,
                    "block": b in block,
                    "enter": b in enter,
                    "nearest_rear": max(seen, default=None),
                    "projected_clearance": round(best[b][2], 2),
                    "relative_score": round(best[b][0] - best[a][0], 2),
                }
            )


def review(path):
    with gzip.open(path) as f:
        d = json.load(f)
    p = Tracer.from_map(d["route"])
    p.road = CorridorRoad(d["route"])
    p.records = []
    observer = Sensing(d["seed"], d["params"]["lagged"])
    for i, q in enumerate(d["rows"]):
        obs = observer.read([[x, y, u, h] for _, _, u, x, y, h in q[9]])
        out = p.frame(i, q[10], q[11], q[12], q[1], obs)
        if abs(q[2] - out[2]) > 1e-7 or abs(q[5] - out[5]) > 1e-7 or q[8] != out[8]:
            raise ValueError(f"Playback mismatch at {i}")
    if p.events != d["events"]:
        raise ValueError("Maneuver events differ")
    return {"frames": len(d["rows"]), "events": p.records}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("paths", type=Path, nargs="+")
    print(json.dumps({p.name: review(p) for p in parser.parse_args().paths}, indent=2))
