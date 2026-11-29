"""Reserved, disjoint P3 development seed roster for R1 GPL v4.3."""
COHORT_ID = "R1-GPL-v43-P3-DEV-66000-66026"
CAPABILITY_SEEDS = tuple(range(66000, 66015))
INTERACTION_SEEDS = tuple(range(66015, 66027))
ALL_SEEDS = tuple(range(66000, 66027))

if len(CAPABILITY_SEEDS) != 15 or len(INTERACTION_SEEDS) != 12:
    raise RuntimeError("P3 development cohort allocation changed")
if set(CAPABILITY_SEEDS).intersection(INTERACTION_SEEDS):
    raise RuntimeError("P3 capability and interaction cohorts overlap")
if tuple(sorted(CAPABILITY_SEEDS + INTERACTION_SEEDS)) != ALL_SEEDS:
    raise RuntimeError("P3 development cohort is not the exact reserved 27-seed block")
