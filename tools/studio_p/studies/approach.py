"""Reproduce rejected speed-shaping candidates in isolated O worlds."""

import argparse
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from tools.studio_o.bursts import count, read
from tools.studio_p import campaign as c
from tools.studio_p.studies import approach_a, approach_b


def trial(label, key, out):
    if not __debug__:
        raise RuntimeError("Enable assertions")
    if label == "pilot2" and key != "98010":
        raise ValueError("Not a disclosed pilot")
    report = c.audit.read(ROOT / "docs/development/R23P/approach-trials.json")[label]
    module = {"pilot1": approach_a, "pilot2": approach_b}[label]
    assert c.audit.sha(Path(module.__file__)) == report["mixin_sha256"]

    class Trial(module.SmoothApproachMixin, c.old.IntegratedPlanner):
        pass

    out.mkdir(exist_ok=True)
    with patch.object(c.simulation, "CooperativePlanner", Trial):
        score = c.audit.job((out, "roads", key, c.regression()["roads"][key], "run"))[1]
    print(score["trace_sha256"], score["quality"])
    print(count(read(out / (key + ".json.gz"))["rows"]))
    return score


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("pilot", choices=["pilot1", "pilot2"])
    ap.add_argument("key", choices=["98003", "98010"])
    ap.add_argument("folder", type=Path)
    a = ap.parse_args()
    trial(a.pilot, a.key, a.folder)
