from scripts.sota_final_protocol import build_manifest


def test_final_manifest_covers_exactly_600_sealed_seeds():
    manifest = build_manifest()
    assert manifest["status"] == "planned_sealed_not_executed"
    assert manifest["seed_range"] == [65000, 65599]
    assert manifest["unique_scenarios"] == 600
    capability = manifest["capability"]["stages"]
    interaction = manifest["interaction"]["stages"]
    assert len(capability) == 5 and all(len(x["seeds"]) == 60 for x in capability)
    assert len(interaction) == 4 and all(len(x["seeds"]) == 75 for x in interaction)
    seeds = [s for row in capability + interaction for s in row["seeds"]]
    assert seeds == list(range(65000, 65600))
    assert len(set(seeds)) == 600


def test_final_manifest_is_plan_only_and_requires_freeze():
    manifest = build_manifest()
    guard = manifest["execution_guard"]
    assert guard == {
        "environment_created": False,
        "model_loaded": False,
        "episode_executed": False,
        "candidate_roster_frozen": False,
        "final_accessed": False,
        "requires_explicit_authorization": True,
    }
    analysis = manifest["analysis_plan"]
    assert analysis["same_600_scenarios_for_every_candidate"] is True
    assert analysis["paired_by_scenario_seed"] is True
    assert analysis["bootstrap_cluster"] == "scenario_seed"
    assert analysis["no_post_holdout_model_selection"] is True
