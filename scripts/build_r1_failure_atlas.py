#!/usr/bin/env python3
"""Build a provenance-checked failure atlas from the frozen R1 mixed300 run.

The script is read-only: it parses archived baseline/candidate ZIPs, validates
the three lineages and paired 27-scene development roster, and extracts the
recorded 4-second failure tails. It never creates a simulator or loads a model.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import zipfile
from collections import defaultdict
from pathlib import Path

LINEAGES = (101, 202, 303)
CAPABILITY = ("curve_tracking", "ramp_merge", "bottleneck_yield",
              "intersection_yield", "dense_progress")
INTERACTION = ("ramp_merge_stress", "bottleneck_stress",
               "intersection_stress", "dense_progress_stress")
OFFSETS = {"capability": 57000, "interaction": 57050}
SOURCE_RUN = 46142768852
CANDIDATE_SHA256 = {
    101: "4ed698ccd290fcf8b767a082ad317a5a767e01d28ac4786fbc417ad6b021894b",
    202: "e396b262c8a61eca68f6b01540613dfe4f9f7fe609eb8a07284b82db12ce09b6",
    303: "892f830aa9fd16a265104cc7c3e3a46b12a1e92e1fdb1ce4b215127b062b927b",
}
BASELINE_SHA256 = {
    101: "36aee692a886fd2eec7d97d2470c802a61ab3cca8d0be8a6e0a2850c26625462",
    202: "9e4b27cb26ead028822b0289b1f2d3f5f35a0a5d409813e908702d61ca467372",
    303: "0862376b537f500526d04104b04e49bdc9f8cbf409d2ede0dec19274f339692f",
}
NUMERIC = (
    "speed", "route_completion", "lane_offset",
    "learned_adapter_longitudinal_authority",
    "learned_adapter_gate_probability",
    "learned_adapter_neighbor_presence",
    "learned_adapter_visible_neighbors",
    "learned_adapter_raw_longitudinal_correction",
    "learned_adapter_longitudinal_correction",
    "learned_adapter_base_longitudinal",
    "learned_adapter_applied_longitudinal",
    "learned_adapter_base_steering",
    "learned_adapter_applied_steering",
    "learned_adapter_steering_correction",
    "learned_adapter_raw_correction",
    "learned_adapter_neighbor_attention_mass",
)


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


class _ArtifactReader:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.archive = None

    def __enter__(self):
        if not self.path.is_dir():
            self.archive = zipfile.ZipFile(self.path)
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.archive is not None:
            self.archive.close()

    def read(self, member: str) -> bytes:
        if self.path.is_dir():
            target = self.path.joinpath(*member.split("/"))
            try:
                return target.read_bytes()
            except OSError as exc:
                raise ValueError(f"extracted artifact is missing {member}") from exc
        try:
            return self.archive.read(member)
        except KeyError as exc:
            raise ValueError(f"archive is missing {member}") from exc


def _json(z: _ArtifactReader, path: str) -> dict | list:
    return json.loads(z.read(path))


def _archive_sha(path: Path):
    return _sha(path) if path.is_file() else None


def _mean(rows: list[dict], key: str):
    values = [float(r[key]) for r in rows
              if isinstance(r.get(key), (int, float)) and math.isfinite(float(r[key]))]
    return float(sum(values) / len(values)) if values else None


def _risk_values(trace: list[dict], key: str) -> list[float]:
    out = []
    for frame in trace:
        risk = frame.get("risk")
        if isinstance(risk, dict) and isinstance(risk.get(key), (int, float)):
            value = float(risk[key])
            if math.isfinite(value):
                out.append(value)
    return out


def _classify(stage: str, collision: bool, offroad: bool, event: dict) -> str:
    if offroad:
        lane = event.get("lane_offset")
        if (stage.startswith("intersection") or
                (isinstance(lane, (int, float)) and abs(float(lane)) >= .5)):
            return "lateral_route_tracking_candidate"
        return "offroad_unclassified"
    if collision:
        risk = event.get("risk") if isinstance(event.get("risk"), dict) else {}
        front = risk.get("front_risk")
        rear = risk.get("rear_risk")
        ttc = risk.get("ttc_s")
        safe_target = risk.get("safe_target_mps")
        applied = event.get("learned_adapter_applied_longitudinal")
        if (isinstance(front, (int, float)) and float(front) >= .9
                and isinstance(ttc, (int, float)) and float(ttc) <= .1
                and isinstance(safe_target, (int, float)) and float(safe_target) <= 0
                and isinstance(applied, (int, float)) and float(applied) > 0):
            return "front_threat_braking_margin_candidate"
        if (isinstance(rear, (int, float)) and float(rear) >= .9
                and (not isinstance(front, (int, float)) or float(front) < .5)):
            return "rear_threat_or_overlap_candidate"
        return "collision_unclassified"
    return "noncatastrophic_failure_unclassified"


def _compact_frame(frame: dict) -> dict:
    keys = (
        "step", "time", "speed", "route_completion", "lane_offset",
        "collision", "out_of_road", "navigation_command",
        "learned_adapter_base_steering", "learned_adapter_applied_steering",
        "learned_adapter_raw_correction", "learned_adapter_steering_correction",
        "learned_adapter_base_longitudinal", "learned_adapter_applied_longitudinal",
        "learned_adapter_raw_longitudinal_correction",
        "learned_adapter_longitudinal_correction",
        "learned_adapter_longitudinal_authority",
        "learned_adapter_gate_probability", "learned_adapter_neighbor_presence",
        "learned_adapter_visible_neighbors", "learned_adapter_neighbor_attention_mass",
        "risk", "crash_vehicle", "crash_object", "crash_building",
    )
    return {k: frame[k] for k in keys if k in frame}


def _failure_record(lineage: int, suite: str, stage: str, row: dict,
                    baseline_episode: dict) -> dict:
    trace = row.get("trace", [])
    if not isinstance(trace, list) or not trace:
        raise ValueError("failure trace is empty")
    collision = bool(row.get("collision"))
    offroad = bool(row.get("out_of_road"))
    onset = next((i for i, f in enumerate(trace)
                  if bool(f.get("collision")) or bool(f.get("out_of_road"))), len(trace) - 1)
    event = trace[onset]
    tail = trace[-10:]
    front = _risk_values(trace, "front_risk")
    rear = _risk_values(trace, "rear_risk")
    ttc = _risk_values(trace, "ttc_s")
    baseline_bad = bool(baseline_episode["collision"] or baseline_episode["out_of_road"])
    candidate_bad = bool(collision or offroad)
    return {
        "lineage": lineage, "suite": suite, "stage": stage, "seed": int(row["seed"]),
        "failure_type": "collision_and_offroad" if collision and offroad else
                        "collision" if collision else "offroad" if offroad else "noncatastrophic",
        "baseline_outcome": {
            "success": bool(baseline_episode["success"]),
            "collision": bool(baseline_episode["collision"]),
            "out_of_road": bool(baseline_episode["out_of_road"]),
            "route_completion": baseline_episode.get("route_completion"),
            "avg_speed_mps": baseline_episode.get("avg_speed_mps"),
        },
        "inherited_from_curve_baseline": bool(baseline_bad and candidate_bad),
        "introduced_vs_curve_baseline": bool(not baseline_bad and candidate_bad),
        "trace_steps": len(trace),
        "event_onset_step": event.get("step"),
        "event_onset_time_s": event.get("time"),
        "diagnostic_class": _classify(stage, collision, offroad, event),
        "tail_mean": {k: _mean(tail, k) for k in NUMERIC},
        "risk_tail": {
            "max_front_risk": max(front) if front else None,
            "max_rear_risk": max(rear) if rear else None,
            "min_ttc_s": min(ttc) if ttc else None,
        },
        "event_frame": _compact_frame(event),
        "last_5_frames": [_compact_frame(f) for f in trace[-5:]],
        "model_fingerprint_sha256": row.get("model_sha256"),
    }


def _read_suite(z: zipfile.ZipFile, prefix: str, suite: str,
                stage_names: tuple[str, ...], directory_suite: str | None = None) -> tuple[dict, dict, dict]:
    episodes, traces, requests = {}, {}, {}
    directory_suite = directory_suite or suite
    for index, stage in enumerate(stage_names):
        directory = f"{prefix}/{directory_suite}/{stage}"
        report = _json(z, f"{directory}/evaluation.json")
        rows = report.get("episodes", [])
        expected = list(range(OFFSETS[suite] + index * 3,
                              OFFSETS[suite] + (index + 1) * 3))
        if sorted(int(r["seed"]) for r in rows) != expected:
            raise ValueError(f"{prefix}/{suite}/{stage}: wrong registered development seeds")
        for row in rows:
            key = (stage, int(row["seed"]))
            if key in episodes:
                raise ValueError("duplicate stage/seed evaluation")
            episodes[key] = row
        trace_rows = _json(z, f"{directory}/failure_traces.json")
        for row in trace_rows:
            key = (stage, int(row["seed"]))
            if key in traces:
                raise ValueError("duplicate failure trace")
            traces[key] = row
        request = _json(z, f"{directory}/stage_request.json")
        requests[stage] = request
    return episodes, traces, requests


def build_failure_atlas(candidate_artifacts: dict[int, str | Path],
                        baseline_artifacts: dict[int, str | Path],
                        expected_candidate_sha256: dict[int, str] | None = None,
                        expected_baseline_sha256: dict[int, str] | None = None) -> dict:
    if set(candidate_artifacts) != set(LINEAGES) or set(baseline_artifacts) != set(LINEAGES):
        raise ValueError("candidate and baseline artifacts must cover lineages 101, 202, 303")
    expected_candidate_sha256 = expected_candidate_sha256 or {}
    expected_baseline_sha256 = expected_baseline_sha256 or {}
    all_failures, lineage_rows = [], []
    paired_by_suite = defaultdict(lambda: {
        "episodes": 0, "baseline_success": 0, "candidate_success": 0,
        "failure_to_success": 0, "success_to_failure": 0,
        "baseline_catastrophic": 0, "candidate_catastrophic": 0,
        "catastrophic_resolved": 0, "catastrophic_introduced": 0,
    })

    for lineage in LINEAGES:
        candidate_path = Path(candidate_artifacts[lineage])
        baseline_path = Path(baseline_artifacts[lineage])
        candidate_sha, baseline_sha = _archive_sha(candidate_path), _archive_sha(baseline_path)
        if lineage in expected_candidate_sha256 and candidate_path.is_file() and candidate_sha != expected_candidate_sha256[lineage]:
            raise ValueError(f"lineage {lineage}: candidate artifact SHA-256 mismatch")
        if lineage in expected_baseline_sha256 and baseline_path.is_file() and baseline_sha != expected_baseline_sha256[lineage]:
            raise ValueError(f"lineage {lineage}: baseline artifact SHA-256 mismatch")

        with _ArtifactReader(candidate_path) as cz, _ArtifactReader(baseline_path) as bz:
            comparison = _json(cz, "experiments/r1_scale/comparison.json")
            rebuild = _json(bz, "experiments/r1_rebuild/rebuild.json")
            pair = _json(bz, "experiments/r1_rebuild/baseline_pair.json")
            if (int(comparison.get("lineage", comparison.get("seed", -1))) != lineage
                    or comparison.get("mode") != "mixed" or int(comparison.get("budget", -1)) != 300
                    or comparison.get("status") != "development_evaluated_not_promoted"):
                raise ValueError(f"lineage {lineage}: candidate is not the frozen mixed300 development arm")
            if any(comparison.get(k) is not False for k in ("validation_accessed", "release_accessed")):
                raise ValueError(f"lineage {lineage}: candidate holdout flag is not false")
            if (pair.get("seed") != lineage or rebuild.get("status") != "development_evaluated_not_promoted"
                    or rebuild.get("r1_validation_accessed") is not False
                    or rebuild.get("r1_release_accessed") is not False
                    or rebuild.get("runtime_rule_assist") is not False):
                raise ValueError(f"lineage {lineage}: baseline provenance or holdout guard failed")
            for name, member in (
                ("base", "experiments/r1_rebuild/capability/model.pt"),
                ("lateral", "experiments/r1_rebuild/curve/curve_route_adapter.pt"),
            ):
                if hashlib.sha256(bz.read(member)).hexdigest() != pair["artifacts"][name]["sha256"]:
                    raise ValueError(f"lineage {lineage}: baseline {name} checkpoint hash mismatch")
            if comparison.get("hashes", {}).get("base") != pair["artifacts"]["base"]["sha256"] or                comparison.get("hashes", {}).get("lateral") != pair["artifacts"]["lateral"]["sha256"]:
                raise ValueError(f"lineage {lineage}: candidate/base checkpoint lineage mismatch")
            longitudinal_member = "experiments/r1_scale/train/iteration_2/adapter.pt"
            longitudinal_sha = hashlib.sha256(cz.read(longitudinal_member)).hexdigest()
            if comparison.get("adapter_sha256") != longitudinal_sha:
                raise ValueError(f"lineage {lineage}: candidate GPL checkpoint hash mismatch")

            candidate_suites, baseline_suites = {}, {}
            for suite, stages in (("capability", CAPABILITY), ("interaction", INTERACTION)):
                ce, ct, cr = _read_suite(cz, "experiments/r1_scale", suite, stages)
                be, _, br = _read_suite(bz, "experiments/r1_rebuild", suite, stages, directory_suite=f"raw_curve_{suite}")
                if set(ce) != set(be):
                    raise ValueError(f"lineage {lineage}/{suite}: candidate and curve baseline scenarios differ")
                for stage, request in cr.items():
                    if request.get("supervised") is not False or request.get("route_assist") is not False:
                        raise ValueError("candidate evaluation must be raw with runtime assists disabled")
                    if request.get("model_sha256") != pair["artifacts"]["base"]["sha256"] or                        request.get("lateral_adapter_sha256") != pair["artifacts"]["lateral"]["sha256"] or                        request.get("longitudinal_adapter_sha256") != longitudinal_sha:
                        raise ValueError("candidate evaluation request/checkpoint mismatch")
                for stage, request in br.items():
                    if request.get("supervised") is not False or request.get("route_assist") is not False:
                        raise ValueError("curve baseline evaluation must be raw")
                    if request.get("longitudinal_adapter_sha256") is not None:
                        raise ValueError("curve baseline unexpectedly has a GPL adapter")
                candidate_suites[suite], baseline_suites[suite] = ce, be

                stat = paired_by_suite[suite]
                for key, candidate in ce.items():
                    baseline = be[key]
                    old_success, new_success = bool(baseline["success"]), bool(candidate["success"])
                    old_bad = bool(baseline["collision"] or baseline["out_of_road"])
                    new_bad = bool(candidate["collision"] or candidate["out_of_road"])
                    stat["episodes"] += 1
                    stat["baseline_success"] += int(old_success)
                    stat["candidate_success"] += int(new_success)
                    stat["failure_to_success"] += int(not old_success and new_success)
                    stat["success_to_failure"] += int(old_success and not new_success)
                    stat["baseline_catastrophic"] += int(old_bad)
                    stat["candidate_catastrophic"] += int(new_bad)
                    stat["catastrophic_resolved"] += int(old_bad and not new_bad)
                    stat["catastrophic_introduced"] += int(not old_bad and new_bad)
                    trace = ct.get(key)
                    if not new_success:
                        if trace is None:
                            raise ValueError(f"lineage {lineage}/{suite}/{key}: failed episode has no trace")
                        all_failures.append(_failure_record(lineage, suite, key[0], trace, baseline))
                    elif trace is not None:
                        raise ValueError(f"lineage {lineage}/{suite}/{key}: successful episode has failure trace")
                if set(ct) != {k for k, v in ce.items() if not v["success"]}:
                    raise ValueError(f"lineage {lineage}/{suite}: failure trace roster mismatch")

            lineage_rows.append({
                "lineage": lineage, "candidate_artifact_sha256": candidate_sha,
                "baseline_artifact_sha256": baseline_sha,
                "base_sha256": pair["artifacts"]["base"]["sha256"],
                "lateral_sha256": pair["artifacts"]["lateral"]["sha256"],
                "longitudinal_sha256": longitudinal_sha,
                "capability_success": sum(bool(x["success"]) for x in candidate_suites["capability"].values()),
                "interaction_success": sum(bool(x["success"]) for x in candidate_suites["interaction"].values()),
            })

    repeats = defaultdict(list)
    for row in all_failures:
        repeats[(row["suite"], row["stage"], row["seed"])].append(row["lineage"])
    repeated = [
        {"suite": k[0], "stage": k[1], "seed": k[2], "lineages": sorted(set(v))}
        for k, v in repeats.items() if len(set(v)) > 1
    ]
    return {
        "schema": "r1_failure_atlas_v1",
        "status": "development_failure_atlas_complete",
        "source_run": SOURCE_RUN,
        "source_candidate_artifact_sha256": {str(k): _archive_sha(Path(v)) for k, v in candidate_artifacts.items()},
        "source_baseline_artifact_sha256": {str(k): _archive_sha(Path(v)) for k, v in baseline_artifacts.items()},
        "source_artifact_receipts": {
            str(k): {
                "candidate_run_id": SOURCE_RUN,
                "candidate_artifact_sha256_expected": expected_candidate_sha256.get(k, CANDIDATE_SHA256[k]),
                "candidate_archive_sha256_recomputed": _archive_sha(Path(candidate_artifacts[k])),
                "candidate_archive_digest_verified": _archive_sha(Path(candidate_artifacts[k])) == CANDIDATE_SHA256[k],
                "baseline_run_id": 46129461060,
                "baseline_artifact_sha256_expected": expected_baseline_sha256.get(k, BASELINE_SHA256[k]),
                "baseline_archive_sha256_recomputed": _archive_sha(Path(baseline_artifacts[k])),
                "baseline_archive_digest_verified": _archive_sha(Path(baseline_artifacts[k])) == BASELINE_SHA256[k],
                "transport": "zip-file" if Path(candidate_artifacts[k]).is_file() else "actions-extracted-directory",
            } for k in LINEAGES
        },
        "development_split": "r1_rebuild_dev",
        "unique_scenarios": 27,
        "training_lineages": list(LINEAGES),
        "evaluated_episodes": 81,
        "candidate_failure_episodes": len(all_failures),
        "failures": sorted(all_failures, key=lambda x: (x["suite"], x["stage"], x["seed"], x["lineage"])),
        "paired_vs_raw_curve": dict(paired_by_suite),
        "repeated_failure_scenarios": repeated,
        "holdout_accessed": False,
        "r1_validation_accessed": False,
        "r1_release_accessed": False,
        "sota_final_accessed": False,
        "model_promoted": False,
        "lineages": lineage_rows,
        "claim_boundary": "diagnostic analysis of 27 development scenarios across three trained lineages; signatures are hypotheses, not causal attribution or final generalization",
    }


def _parse_mapping(values: list[str]) -> dict[int, Path]:
    result = {}
    for value in values:
        key, sep, path = value.partition("=")
        if not sep:
            raise ValueError("artifact mapping must be LINEAGE=PATH")
        lineage = int(key)
        if lineage in result:
            raise ValueError("duplicate artifact lineage")
        result[lineage] = Path(path)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", action="append", required=True, help="LINEAGE=ZIP from mixed300 run")
    parser.add_argument("--baseline", action="append", required=True, help="LINEAGE=ZIP from matching rebuild")
    parser.add_argument("--output", required=True)
    parser.add_argument("--skip-source-hash-check", action="store_true",
                        help="for synthetic tests only; provenance hashes are still reported")
    args = parser.parse_args()
    candidate = _parse_mapping(args.candidate)
    baseline = _parse_mapping(args.baseline)
    result = build_failure_atlas(
        candidate, baseline,
        expected_candidate_sha256=None if args.skip_source_hash_check else CANDIDATE_SHA256,
        expected_baseline_sha256=None if args.skip_source_hash_check else BASELINE_SHA256,
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": result["status"],
        "evaluated_episodes": result["evaluated_episodes"],
        "candidate_failure_episodes": result["candidate_failure_episodes"],
        "paired_vs_raw_curve": result["paired_vs_raw_curve"],
        "repeated_failure_scenarios": result["repeated_failure_scenarios"],
    }, indent=2))


if __name__ == "__main__":
    main()
