"""Read-only Stage B reset fixtures and braking evidence from a P2 artifact."""
import argparse
import hashlib
import itertools
import json
import math
import zipfile
from pathlib import Path

from contract import require
from lane_change_action_adapter import assist_front_screen

ROOT = "studio_runs/directional-paired/"


def reset_fixture(episode):
    """Preserve observed slot order, including ties. No sorting or re-encoding."""
    state = episode["reset_order"]["input"]
    first = episode["frames"][0]
    require(len(state) == 62 and all(type(x) in (int, float) and math.isfinite(x)
                                     for x in state), "invalid reset state")
    require(first["step"] == 1 and first["model_action"] == first["action"]
            and not first["lc3_pre_step"]["applied_before_world_step"],
            "first action already modified")
    return {"input": state, "action": first["model_action"],
            "pose": [first["ego"][k] for k in ("x", "y", "yaw", "speed")]}


def brake_source(previous):
    """Report every closing source, even when a nearer lead is receding."""
    target = previous["lane_change_lc3_candidate"]["target_lane_id"]
    screen = assist_front_screen(previous, target)
    require(screen.get("clear") and screen.get("closing_current"), "unverified brake veto")
    lane = previous["lane_change_observation_v5"]["current_lane"]
    front = previous["lane_change_candidates"]["current"]["front"]
    exact = [front["net_gap_m"], front["closing_speed_mps"]] if front else None
    successors = []
    if not previous["lane_change_observation_v5"].get("route_end"):
        key = list(map(str, lane["connected_next_lane_ids"][0]))
        for actor in previous["dynamic_cut_in_shadow"]["actors"]:
            closing = actor["longitudinal_closing_speed_mps"]
            if list(map(str, actor["lane_id"])) == key and closing > 1e-6:
                successors.append([actor["longitudinal_clearance_m"], closing])
    sources = []
    if exact and exact[1] > 1e-6:
        sources.append("occupied")
    if successors:
        sources.append("successor")
    require(sources, "unexplained closing signal")
    return {"source": "+".join(sources), "occupied_gap_closing": exact,
            "successor_gap_closing": successors}


def attempts(frames):
    groups = []
    for right, pairs in itertools.groupby(zip(frames, frames[1:]), key=lambda pair:
            pair[0]["lane_change_lc3_candidate"]["state"] == "change_right"):
        if not right:
            continue
        rows = list(pairs)
        entry = None
        distance = 0.
        brakes = []
        for prev, now in rows:
            require(now["step"] == prev["step"] + 1, "missing observation")
            candidate = prev["lane_change_lc3_candidate"]
            meta = now["lc3_pre_step"]["provenance"]
            if entry is not None:
                distance += math.hypot(*(now["ego"][k] - prev["ego"][k] for k in ("x", "y")))
            elif (candidate["target_lane_id"] is not None and
                  now["lane_change_observation_v5"]["ego"]["lane_id"] == candidate["target_lane_id"]):
                entry = now
            if meta.get("longitudinal_assist_reason") == "closing_current_preserve_braking":
                require(meta["pre_hazard_longitudinal"] == now["model_action"][1] < 0,
                        "braking was not preserved")
                brakes.append({"step": now["step"], "speed_before": prev["speed"],
                               "speed_after": now["speed"], "pedal": now["action"][1],
                               **brake_source(prev)})
        end = rows[-1][1]
        events = end["lane_change_lc3_candidate"]["transitions"]
        groups.append({"first": rows[0][1]["step"], "last": end["step"],
                       "exit": [e["reason"] for e in events],
                       "entry": entry["step"] if entry else None,
                       "entry_speed": entry["speed"] if entry else None,
                       "settling_distance": distance if entry else None, "brakes": brakes})
    return groups


def audit(path):
    with zipfile.ZipFile(path) as z:
        survey = json.loads(z.read(ROOT + "left_return_survey.json"))
        right = json.loads(z.read(ROOT + "approach_opposition.json"))["directions"]["right"]
        result = {"pairs": [], "right": {}}

        def episode(row, baseline=False):
            label = row["baseline_label" if baseline else "candidate_label"]
            data = z.read(ROOT + label + "/scene_record.json")
            key = "baseline" if baseline else "hazard_response"
            require(hashlib.sha256(data).hexdigest() == row["arm_scene_sha256"][key],
                    "scene digest mismatch")
            scene = json.loads(data)
            require(scene["request"] == row["provenance"]["request"]
                    and len(scene["episodes"]) == 1
                    and scene["episodes"][0]["seed"] == row["seed"], "request mismatch")
            return scene["episodes"][0]

        for row in survey["pairs"]:
            base = reset_fixture(episode(row, True))
            candidate = reset_fixture(episode(row))
            result["pairs"].append({"scene": row["scene"], "seed": row["seed"],
                                    "provenance": row["provenance"], "baseline": base,
                                    "candidate": candidate, "matched": base == candidate,
                                    "reported_match": row["paired_initial_state"]})
        for arm in ("control", "limited"):
            row = right[arm]
            result["right"][arm] = {"provenance": row["provenance"],
                                    "attempts": attempts(episode(row)["frames"])}
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.archive), allow_nan=False, indent=2))
