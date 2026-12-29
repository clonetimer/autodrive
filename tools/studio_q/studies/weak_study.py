"""Reproduce first-tick controls in isolation, on disclosed routes only."""

import argparse
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.studio_q import campaign as c
from tools.studio_p import quality
from precaution_q23 import Precaution
import weak_a
import weak_b


def run(folder, arm, key, mode):
    policy = {"a": weak_a.Precaution, "b": weak_b.Precaution, "c": Precaution}[arm]

    class Study(policy, c.p.CorridorPlanner):
        pass

    folder.mkdir(exist_ok=True)
    with patch.object(c.p.simulation, "CooperativePlanner", Study):
        _, score = c.audit.job((folder, "roads", key, c.fixed()["roads"][key], mode))
    old = c.audit.read(c.DOC / "quality.json")["fixed"]["pairs"][key]["P"]
    assert old["sha256"] == c.reference()[key]["trace_sha256"]
    new = quality.collect((folder, key, score))
    out = folder / (key + ".json")
    data = {"P": old, "Q_trial": new}
    if mode == "run":
        c.audit.publish(out, data)
    assert data == c.audit.read(out)
    print(key, arm, new["bursts"], new["high_frames"], new["integral"])
    return score["ok"]


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["run", "verify"])
    ap.add_argument("arm", choices=["a", "b", "c"])
    ap.add_argument("key", choices=["100003", "100000"])
    ap.add_argument("folder", type=Path)
    args = ap.parse_args()
    raise SystemExit(int(not run(**vars(args))))
