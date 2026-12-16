"""Offline-only Stage B cut-in shadow evaluator. Never emits vehicle actions.

The 2 s horizon is an exploratory candidate, not a safety threshold.
Input is the archived paired smoke JSON; output is an independent audit receipt.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

HORIZON_S = 2.0


def _valid_time(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def candidate_warning(record, horizon_s=HORIZON_S):
    """Fail closed for missing, negative, non-finite or malformed TTO."""
    if not _valid_time(horizon_s) or horizon_s == 0:
        raise ValueError("horizon must be positive and finite")
    return all(
        _valid_time(record.get(key)) and record[key] <= horizon_s
        for key in ("time_to_lateral_overlap_s", "time_to_longitudinal_overlap_s")
    )


def _audit_run(run, horizon_s):
    trace = run.get("adjacent_cut_in_shadow_trace")
    if not isinstance(trace, list):
        return {"status": "unavailable", "reason": "missing_shadow_trace"}
    by_actor = {}
    for row in trace:
        if not isinstance(row, dict) or not isinstance(row.get("vehicle_id"), str):
            continue
        if not isinstance(row.get("step"), int) or row["step"] < 0:
            continue
        actor = row["vehicle_id"]
        entry = by_actor.setdefault(actor, {"first_warning_step": None, "warning_frames": 0})
        if candidate_warning(row, horizon_s):
            entry["warning_frames"] += 1
            if entry["first_warning_step"] is None or row["step"] < entry["first_warning_step"]:
                entry["first_warning_step"] = row["step"]
    warnings = {actor: info for actor, info in by_actor.items() if info["warning_frames"]}
    first_steps = [info["first_warning_step"] for info in warnings.values()]
    ego_contact_steps = {
        event.get("event_step")
        for event in run.get("safety_event_trace") or []
        if isinstance(event, dict) and event.get("collision") is True
        and event.get("sample_step") == event.get("event_step")
        and isinstance(event.get("event_step"), int)
        and (event.get("native_collision_flags") or {}).get("crash_vehicle") is True
    }
    contact_matches = []
    for actor_trace in run.get("collision_actor_traces") or []:
        if not isinstance(actor_trace, dict):
            continue
        actor_id = actor_trace.get("vehicle_id")
        if not isinstance(actor_id, str) or not actor_id:
            continue
        contact_steps = [
            frame.get("step") for frame in actor_trace.get("frames", [])
            if isinstance(frame, dict) and frame.get("collision_flag") is True
            and isinstance(frame.get("step"), int)
            and frame.get("step") in ego_contact_steps
        ]
        if not contact_steps:
            continue
        contact_step = min(contact_steps)
        warning = warnings.get(actor_id)
        first_warning = warning["first_warning_step"] if warning else None
        contact_matches.append({
            "vehicle_id": actor_id,
            "native_contact_step": contact_step,
            "first_warning_step": first_warning,
            "warning_lead_steps": (
                contact_step - first_warning
                if first_warning is not None and first_warning <= contact_step else None
            ),
            "warning_before_contact": (
                first_warning is not None and first_warning < contact_step
            ),
        })
    return {
        "status": "evaluated", "observed_actor_count": len(by_actor),
        "warned_actor_count": len(warnings), "warnings_by_actor": warnings,
        "first_warning_step_any_actor": min(first_steps) if first_steps else None,
        "total_warning_actor_frames": sum(info["warning_frames"] for info in warnings.values()),
        "collision_frames": run.get("collisions"),
        "native_contact_actor_matches": contact_matches,
        "ego_vehicle_contact_steps": sorted(ego_contact_steps),
        "interpretation": "candidate warnings only; no contact-partner truth labels or precision claim",
    }


def _warning_delta(candidate, baseline):
    return (
        candidate["warned_actor_count"] - baseline["warned_actor_count"]
        if candidate.get("status") == baseline.get("status") == "evaluated" else None
    )


def audit_pair_receipt(receipt, horizon_s=HORIZON_S):
    if receipt.get("schema") != "r1_studio_lc3_pre_step_paired_smoke_v2":
        raise ValueError("unexpected paired smoke schema")
    scenes = []
    for pair in receipt.get("pairs", []):
        scene = {"seed": pair["request"]["profile"]["seeds"][0],
                 "scene": pair["request"].get("scene") or pair["request"]["profile"].get("scene"), "runs": {}}
        for label in ("baseline", "lc3_enabled", "hazard_response"):
            run = pair.get(label)
            scene["runs"][label] = (
                _audit_run(run, horizon_s) if isinstance(run, dict)
                else {"status": "unavailable", "reason": "missing_paired_arm"}
            )
        baseline = scene["runs"]["baseline"]
        enabled = scene["runs"]["lc3_enabled"]
        hazard = scene["runs"]["hazard_response"]
        scene["paired_warning_count_delta"] = _warning_delta(enabled, baseline)
        scene["hazard_warning_count_delta"] = _warning_delta(hazard, baseline)
        scenes.append(scene)
    return {
        "schema": "r1_studio_stage_b_cut_in_offline_audit_v1",
        "classification": "exploratory_shadow_only_not_safety_certification",
        "horizon_s": horizon_s, "scenes": scenes,
        "actuator_override": False,
        "limitations": [
            "actor identifiers may differ between paired simulations",
            "warning counts are not precision/recall without authoritative actor-event labels",
            "per-step duration and contact time require separate archived evidence",
            "hazard-arm warnings are diagnostics and do not independently prove intervention efficacy",
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    audit = audit_pair_receipt(json.loads(args.receipt.read_text(encoding="utf-8")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.output), "scenes": len(audit["scenes"]),
                      "paired_summaries": [
                          {"scene": scene["scene"],"seed": scene["seed"],
                           **{arm: {key: scene["runs"][arm].get(key) for key in (
                               "status", "warned_actor_count", "first_warning_step_any_actor",
                               "total_warning_actor_frames")}
                              for arm in ("baseline", "lc3_enabled", "hazard_response")},
                           "paired_warning_count_delta": scene["paired_warning_count_delta"],
                           "hazard_warning_count_delta": scene["hazard_warning_count_delta"],
                           "hazard_contact_matches": scene["runs"]["hazard_response"].get(
                               "native_contact_actor_matches", [])}
                          for scene in audit["scenes"]]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
