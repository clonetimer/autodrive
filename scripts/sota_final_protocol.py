"""Build the sealed SOTA-R1 final scenario manifest without running environments.

This script enumerates the predeclared split only. It never constructs MetaDrive,
loads a model, or executes an episode. The actual holdout run is a separate,
explicitly authorized phase after candidate and analysis freeze.
"""
from __future__ import annotations
import argparse
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.scenarios.generator import SPLITS, split_seeds, split_seed_block


def build_manifest() -> dict:
    lo, hi = SPLITS["sota_final"]
    capability = [
        ("curve_tracking", "SCS", .10, 10.0, 650),
        ("ramp_merge", "SrS", .08, 9.0, 750),
        ("bottleneck_yield", "SyS", .10, 9.0, 700),
        ("intersection_yield", "SXT", .04, 8.0, 700),
        ("dense_progress", "SSS", .20, 10.0, 700),
    ]
    interaction = [
        ("ramp_merge_stress", "SrS", .14, 9.0, 800),
        ("bottleneck_stress", "SyS", .17, 9.0, 800),
        ("intersection_stress", "SXT", .08, 8.5, 800),
        ("dense_progress_stress", "SSS", .28, 10.0, 800),
    ]
    cap_seeds = split_seeds("sota_final", 300)
    int_seeds = split_seed_block("sota_final", 300, 300)
    cap_chunks = [cap_seeds[i*60:(i+1)*60] for i in range(5)]
    int_chunks = [int_seeds[i*75:(i+1)*75] for i in range(4)]

    def rows(defs, chunks):
        return [
            dict(name=name, metadrive_map=road, traffic_density=density,
                 target_speed=speed, max_steps=horizon, seeds=seeds)
            for (name, road, density, speed, horizon), seeds in zip(defs, chunks)
        ]

    capability_rows = rows(capability, cap_chunks)
    interaction_rows = rows(interaction, int_chunks)
    all_seeds = [seed for row in capability_rows + interaction_rows for seed in row["seeds"]]
    expected = list(range(lo, hi + 1))
    if all_seeds != expected or len(set(all_seeds)) != 600:
        raise ValueError("SOTA final manifest must cover each sealed seed 65000..65599 exactly once")
    return dict(
        schema="sota_r1_final_manifest_v1",
        status="planned_sealed_not_executed",
        split="sota_final",
        seed_range=[lo, hi],
        unique_scenarios=600,
        capability=dict(stage_count=5, scenarios=300, stages=capability_rows),
        interaction=dict(stage_count=4, scenarios=300, stages=interaction_rows),
        execution_guard=dict(
            environment_created=False,
            model_loaded=False,
            episode_executed=False,
            candidate_roster_frozen=False,
            final_accessed=False,
            requires_explicit_authorization=True,
        ),
        analysis_plan=dict(
            same_600_scenarios_for_every_candidate=True,
            retain_all_three_training_lineages=True,
            report_each_stage_and_aggregate=True,
            paired_by_scenario_seed=True,
            bootstrap_cluster="scenario_seed",
            confidence_interval="95%",
            no_post_holdout_model_selection=True,
        ),
        metrics=[
            "success", "collision", "out_of_road", "catastrophic",
            "route_completion", "average_speed_mps", "stall_time_fraction",
            "jerk_rms_mps3", "inference_p95_ms",
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan-only", action="store_true", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    manifest = build_manifest()
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": manifest["status"],
        "unique_scenarios": manifest["unique_scenarios"],
        "seed_range": manifest["seed_range"],
        "environment_created": manifest["execution_guard"]["environment_created"],
        "episode_executed": manifest["execution_guard"]["episode_executed"],
    }, indent=2))


if __name__ == "__main__":
    main()
