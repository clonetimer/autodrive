"""Local open-loop regression on an audited phase 7 or 8 ZIP. No simulator needed."""
import json
import math
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "studio"))
from collections import Counter
from hashlib import sha256
from zipfile import ZipFile
from lane_change_action_adapter import LC3PreStepGate
from lane_change_controller import LC3Config
from r2_reachability import entry_report


def verify(path):
    root = "studio_runs/directional-paired/"
    totals = Counter()
    with ZipFile(path) as z:
        report, = [root+n for n in ("r2_conditional.json", "r2_replication.json")
                   if root+n in z.namelist()]
        for pair in json.loads(z.read(report))["pairs"]:
            arm = pair["shadow"]
            raw = z.read(root+arm["label"]+"/scene_record.json")
            if sha256(raw).hexdigest() != arm["scene_sha256"]:
                raise ValueError("scene digest mismatch")
            frames = json.loads(raw)["episodes"][0]["frames"]
            gates = [LC3PreStepGate(enabled=True,steering_sign=1,steering_blend=.45,
                                    longitudinal_assist=True,reference_probe=True) for _ in range(2)]
            gates[1].pursuit = True
            totals["episodes"] += 1
            for item in arm["by_attempt"]:
                totals[entry_report(frames,item,LC3Config(max_duration_s=10.),.1)["outcome"]] += 1
            for frame in frames:
                p = frame["lc3_pre_step"]["provenance"]
                actions = [g.prepare(frame["model_action"],hazard_clear=p.get("hazard_clear",False))
                           for g in gates]
                (base,_),(candidate,info) = actions
                if abs(base[0]-frame["action"][0])>1e-6 or abs(base[1]-frame["hazard_response_pre_step"]["original_longitudinal"])>1e-6:
                    raise ValueError(("baseline mismatch",pair["seed"],frame["step"]))
                if candidate[1]!=base[1] or not all(map(math.isfinite,candidate)):
                    raise ValueError("longitudinal or finite-value invariant failed")
                if info.get("steering_owner")=="pure_pursuit":
                    if abs(candidate[0])>.35 or info["receipt_state"] not in ("change_left","change_right"):
                        raise ValueError("unbounded or non-outbound pursuit")
                    totals["pursuit_actions"] += 1
                elif candidate!=base:
                    raise ValueError("fallback changed")
                for g in gates:
                    g.observe(frame["lane_change_lc3_candidate"])
                totals["frames"] += 1
    if not totals["pursuit_actions"]:
        raise ValueError("candidate never exercised")
    return totals


if __name__=="__main__":
    for path in sys.argv[1:]:
        print(path,verify(path))
