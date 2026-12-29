"""Repeat a disclosed 103003 physical experiment on top of P."""

import argparse
import sys
from pathlib import Path
from unittest.mock import patch
from importlib import import_module

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from tools.studio_p import campaign as c


def run(folder, version, key):
    if not __debug__:
        raise RuntimeError("Require assertions")
    mixin = import_module("nav_" + version).NavigationMixin

    class Experimental(mixin, c.CorridorPlanner):
        pass

    params = c.audit.read(c.DOC.parent / "R23P/manifest.json")["inputs"]["roads"][key]
    output = folder / version
    output.mkdir(parents=True)
    with patch.object(c.simulation, "CooperativePlanner", Experimental):
        _, score = c.audit.job((output, "roads", key, params, "run"))
    c.audit.publish(output / (key + ".json"), score)
    return score["ok"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("version", choices=("v1", "v2", "v3", "v4"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    raise SystemExit(int(not run(args.output, args.version, "103003")))
