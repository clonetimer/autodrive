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
