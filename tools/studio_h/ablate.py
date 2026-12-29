"""Cross the two planners and the two flows on the *disclosed* G queue case.

Run one mixed arm per process. There is no data reuse within a drive.
The two unmixed corners are the original and the paired regression traces.
"""

import argparse
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio/driving"))
import simulation
from campaign_h23 import cases, task
from runner import publish
from validate import policy


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("arm", choices=("flow_only", "planner_only"))
    ap.add_argument("root", type=Path)
    args = ap.parse_args()
    key = "82003"
    params = cases("regression", None)[key]
    path = args.root / "ablation" / args.arm
    path.mkdir(parents=True, exist_ok=False)
    publish(path / "input.json", {"arm": args.arm, "case": params, "sources": policy()})
    # Only select the component. No physics, pose, sensor or score is mocked.
    switch = (
        patch.object(simulation, "InteractionPlanner", simulation.IntentPlanner)
        if args.arm == "flow_only"
        else patch.object(simulation, "flow_h23", None)
    )
    with switch:
        result = task(path, key, params, "run")
    publish(path / "summary.json", {key: result})


if __name__ == "__main__":
    main()
