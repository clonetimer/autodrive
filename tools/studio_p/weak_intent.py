"""Disclosed-only experiment. Not imported by Studio or used for holdout scores."""

import argparse
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_p import campaign as c
from tools.studio_o.bursts import read, count


class WeakIntentTrial(c.CorridorPlanner):
    """Shape only the first speculative request from a centred neighbour.

    Retain sustained intent, physical lateral motion, strong signals, and any
    warning from a car already near the path. Never modify the independent
    emergency, queue, speed or overlap commands.
    """

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.last_signals = set()
        self.eased = 0

    def assess(self, v, y, yaw, cars, tracks):
        result = super().assess(v, y, yaw, cars, tracks)
        signals = set()
        uncertain = True
        for i, (intent, (x, _, u, _, _)) in enumerate(zip(self.intents, tracks)):
            if not (
                0 < x < 45
                and intent.destination == self.lane
                and intent.evidence >= 0.2
            ):
                continue
            signal = (i, intent.lane, intent.destination)
            signals.add(signal)
            offset = abs(self.previous_offsets[i][1] - self.centers[intent.lane])
            if (
                signal in self.last_signals
                or intent.evidence >= 0.35
                or abs(intent.lateral) >= 0.3
                or offset >= 0.15
                or intent.clearance < 3 + 0.5 * v
            ):
                uncertain = False
        if (
            signals
            and uncertain
            and self.prebrake
            and not self.preview
            and not self.switches
            and not result[-1]
            and self.pedal >= -0.04
        ):
            # Still start coasting or braking on this tick. A second signal
            # immediately restores the standard request.
            limit = max(0.0, 0.04 - self.pedal)
            if self.prebrake > limit:
                self.prebrake = limit
                self.eased += 1
        self.last_signals = signals
        return result


def main(folder, key):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    params = c.regression()["roads"][key]
    folder.mkdir(exist_ok=True)
    with patch.object(c.simulation, "CooperativePlanner", WeakIntentTrial):
        _, score = c.audit.job((folder, "roads", key, params, "run"))
    data = read(folder / (key + ".json.gz"))
    stats = dict(
        score=score,
        bursts=count(data["rows"]),
        events=data["events"],
        source=c.audit.sha(Path(__file__)),
        policy=c.audit.policy(),
    )
    c.audit.publish(folder / (key + ".json"), stats)
    print(json.dumps(stats["bursts"]))
    print(score["quality"], score["rear_gap_m"])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("directory", type=Path)
    ap.add_argument("key", choices=("100003", "98003", "98010"))
    args = ap.parse_args()
    main(args.directory, args.key)
