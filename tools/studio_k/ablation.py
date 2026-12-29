"""Cross the planner and flow versions on the prior 90001 coverage failure."""

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.studio_k import campaign as c


def worker(args):
    path, version, mode = args
    with (
        patch.object(c.simulation, "CooperativePlanner", c.RiskPlanner)
        if version == "J-ego_K-traffic"
        else patch.object(c.simulation, "flow_k23", c.flow_h23)
    ):
        _, score = c.audit.job(
            (path / version, "roads", "90001", c.history()["roads"]["90001"], mode)
        )
    return version, score


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("run", "verify"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    path = args.folder
    variants = ["J-ego_K-traffic", "K-ego_J-traffic"]
    source = c.fingerprint()
    if args.mode == "run":
        path.mkdir()
        for v in variants:
            (path / v).mkdir()
    jobs = [(path, v, args.mode) for v in variants]
    with ProcessPoolExecutor(max_workers=2, max_tasks_per_child=1) as pool:
        results = dict(pool.map(worker, jobs))
    assert source == c.fingerprint()
    summary = {"sources": source, "results": results}
    if args.mode == "run":
        c.audit.publish(path / "summary.json", summary)
    assert summary == c.audit.read(path / "summary.json")
    for version, m in results.items():
        final = m["interaction_metrics"]["thirds"][2]
        print(version, m["ok"], final["near_mean"], final["moves"], m["frames"] / 10)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    main()
