from scripts.evaluate_r1_gpl_v43_dev import (
    CAPABILITY_SEEDS, INTERACTION_SEEDS, make_suite_specs,
)


def test_reserved_p3_development_cohort_is_exact_and_disjoint():
    capability = make_suite_specs("capability")
    interaction = make_suite_specs("interaction")
    cap = tuple(seed for spec in capability for seed in spec.seeds)
    inter = tuple(seed for spec in interaction for seed in spec.seeds)
    assert cap == CAPABILITY_SEEDS == tuple(range(66000, 66015))
    assert inter == INTERACTION_SEEDS == tuple(range(66015, 66027))
    assert set(cap).isdisjoint(inter)
    assert len(set(cap + inter)) == 27
