import numpy as np

from scripts.aggregate_r1_gpl_v43_dev import two_way_bootstrap_ci, value


def test_catastrophic_is_collision_or_offroad():
    assert value({"collision": True, "out_of_road": False}, "catastrophic") == 1.0
    assert value({"collision": False, "out_of_road": True}, "catastrophic") == 1.0
    assert value({"collision": False, "out_of_road": False}, "catastrophic") == 0.0


def test_two_way_paired_bootstrap_is_deterministic_and_preserves_zero_delta():
    matrix = np.zeros((3, 12), dtype=np.float64)
    first = two_way_bootstrap_ci(matrix, seed=123, samples=500)
    second = two_way_bootstrap_ci(matrix, seed=123, samples=500)
    assert first == second == [0.0, 0.0]


import json
import pytest
from scripts.aggregate_r1_gpl_v43_dev import load_training_summary, LINEAGES, ARMS


def training_summary_fixture():
    ledger = {str(s): dict(source_dataset_sha256="b"*64, optimizer_updates_per_variant=10,
                           sample_exposures_per_variant=100, teacher_calls_per_variant=0,
                           new_environment_interactions_per_variant=0) for s in LINEAGES}
    rows = [dict(lineage=s, variant=a, model_sha256="a"*64, dataset_sha256="b"*64,
                 optimizer_updates=10, sample_exposures=100, promoted=False)
            for s in LINEAGES for a in ARMS if a != "v42"]
    return dict(schema="r1_gpl_v43_matched_training_aggregate_v1",
                status="all_candidates_trained_not_promoted", promotion="none",
                candidate_count=9, candidate_roster=rows, lineages=ledger,
                new_development_cohort_accessed=False, validation_accessed=False,
                release_accessed=False, final_accessed=False)


def test_accept_exact_legacy_training_promotion_field(tmp_path):
    path = tmp_path / "summary.json"
    path.write_text(json.dumps(training_summary_fixture()))
    summary, hashes = load_training_summary(path)
    assert summary["promotion"] == "none" and len(hashes) == 9


@pytest.mark.parametrize("mutation", ["promoted", "missing_promotion", "final_accessed",
                                      "duplicate", "row_promoted", "unmatched_resource"])
def test_training_summary_stays_fail_closed(tmp_path, mutation):
    obj = training_summary_fixture()
    if mutation == "promoted":
        obj["promotion"] = "approved"
    elif mutation == "missing_promotion":
        del obj["promotion"]
    elif mutation == "final_accessed":
        obj["final_accessed"] = True
    elif mutation == "duplicate":
        obj["candidate_roster"][-1] = obj["candidate_roster"][0]
    elif mutation == "row_promoted":
        obj["candidate_roster"][0]["promoted"] = True
    elif mutation == "unmatched_resource":
        obj["candidate_roster"][0]["sample_exposures"] += 1
    path = tmp_path / "summary.json"
    path.write_text(json.dumps(obj))
    with pytest.raises(ValueError):
        load_training_summary(path)
