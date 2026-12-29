"""Disclosed late interactions. Never include these interventions in a blind score."""

import argparse
import gzip
import json
import sys
from math import hypot
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.studio_p import campaign as c
from interaction_metrics import summarize

KEY, ACTOR = "101007", 9


def variants():
    for onset in (360, 408):
        for action in ("merge", "slow", "withdraw"):
            p = c.regression()["cutins"][KEY]
            car = p["traffic"][ACTOR]
            assert car["lane"] == 0 and not car["moves"] and not car["speeds"]
            if action == "withdraw":
                # route_f23.reference interpolates lane units. This steering
                # target moves 1.12 m, stays on the source side and returns.
                car["moves"] = [[onset, 0.32, 23], [onset + 23, 0, 23]]
            else:
                car["moves"] = [[onset, 1, 34]]
                if action == "slow":
                    car["speeds"] = [[onset + 17, 6.5], [onset + 42, 9.0]]
            yield f"{onset}-{action}", onset, p


def measure(data, start):
    rows = data["rows"]
    after = rows[start : start + 80]
    actor = [r[9][ACTOR] for r in after]
    crossed = next((i for i, a in enumerate(actor, start) if a[1] < -1.75), None)
    entries = [
        e
        for e in summarize(data)["events"]
        if e["actor"] == ACTOR and e["frame"] >= start
    ]
    nearby = [
        hypot(a[3] - r[10], a[4] - r[11]) - 5
        for r, a in zip(after, actor, strict=True)
        if abs(a[1] - r[3]) < 2.2
    ]
    brake = next(
        (
            i
            for i in range(start, min(len(rows) - 2, start + 78))
            if all(r[2] < -0.04 for r in rows[i : i + 3])
        ),
        None,
    )
    return dict(
        station_delta_m=actor[0][0] if actor else None,
        actor_excursion_m=max((-a[1] for a in actor), default=None),
        crossed_frame=crossed,
        settled=entries,
        returned=bool(len(actor) >= 60 and all(abs(a[1]) < 0.35 for a in actor[-6:])),
        first_sustained_brake_frame=brake,
        relative_brake_s=(brake - crossed) / 10
        if brake is not None and crossed is not None
        else None,
        actor_gap_m=min(nearby, default=None),
        min_pedal=min((r[2] for r in after), default=None),
    )


def trial(root, mode):
    if mode == "run":
        root.mkdir()
    out = {}
    for name, onset, params in variants():
        pair = out[name] = {}
        for label in ("O", "P"):
            folder = root / f"{name}-{label}"
            if mode == "run":
                c.directory(folder)
            m = c.worker((folder, "cutins", KEY, params, mode, label == "O"))
            with gzip.open(folder / "cutins" / (KEY + ".json.gz")) as stream:
                d = json.load(stream)
            pair[label] = dict(
                sha256=m["trace_sha256"],
                ok=m["ok"],
                gap_m=m["gap_m"],
                failed=[key for key, passed in m["checks"].items() if not passed],
                frames=m["frames"],
                **measure(d, onset),
            )
    path = root / "encounters.json"
    if mode == "run":
        c.audit.publish(path, out)
    assert c.audit.read(path) == out
    return out


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    print(json.dumps(trial(args.root, args.mode), indent=2))
