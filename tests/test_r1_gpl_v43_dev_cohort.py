from src.evaluation.r1_gpl_v43_cohort import CAPABILITY_SEEDS, INTERACTION_SEEDS, ALL_SEEDS


def test_reserved_p3_development_cohort_is_exact_and_disjoint():
    assert CAPABILITY_SEEDS == tuple(range(66000, 66015))
    assert INTERACTION_SEEDS == tuple(range(66015, 66027))
    assert set(CAPABILITY_SEEDS).isdisjoint(INTERACTION_SEEDS)
    assert tuple(sorted(CAPABILITY_SEEDS + INTERACTION_SEEDS)) == ALL_SEEDS
    assert len(ALL_SEEDS) == 27
