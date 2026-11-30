# R1 P3 — GPL directional calibration: evidence and controlled treatment

## P2 attribution result

PR #30 / run 46246984416 completed all nine raw MetaDrive replay jobs and the aggregate. The aggregate artifact is run artifact 15304004751. Three arms were paired on the same 14 consumed development cases per lineage:

| Arm | R1 scale interaction | SOTA focused failures |
|---|---:|---:|
| PPO base | 2/36 | 2/6 |
| PPO + frozen curve adapter | 17/36 | 4/6 |
| Full frozen R1 v4.2 | 31/36 | 3/6 |

The GPL layer changes 14 scale-development failures into successes and causes no scale-development success-to-failure transitions. On the six focused SOTA episodes it produces no failure-to-success transitions and one success-to-collision regression (lineage 101, bottleneck_stress/64019). It is therefore valuable overall, but its authority/residual calibration is not uniformly safe.

## Training diagnostic holdout audit

This audit re-runs the exact frozen v4.2 checkpoints on the same seed-based diagnostic holdout used by the original trainer (one third of the 300 training seeds). It verifies all three GPL SHA-256 values and the cumulative training dataset fingerprints. It does not open validation result files, release files or final holdout files.

Preliminary local reproduction across the three lineages:

- 131,974 diagnostic-holdout samples.
- An observation-derived rear-closing-only / low-severity / teacher-negative proxy subset contains 662 samples. The GPL gate exceeds 0.5 on 95 (14.4%); false-positive rates vary by lineage.
- Among 210 front-closing-only high-severity samples where the teacher requests longitudinal action below -0.5, 132 (62.9%) have a predicted action more than 0.25 less negative than the teacher target.
- Overall, the gate is below 0.5 on 1,960 of 19,875 teacher-positive samples (9.9%).

These are diagnostic signals, not causal proof. Front/rear categories use a policy-visible state proxy with approximate lateral overlap, not the simulator's authoritative TrafficRisk. The diagnostic holdout is part of the original training collection, not independent external validation. The strong-brake subset is small. The exact metrics must be reproduced by the CI audit artifact before they are treated as accepted results.

## P3 hypothesis

Do not remove GPL and do not increase DAgger collection budget again. Test two specific failure mechanisms:

1. **Directional authority confusion:** the current gate can assign substantial authority in a rear-closing-only context where the front-risk teacher has no intervention target. Add explicit front/rear closing context derived only from the 62-D policy-visible state to the gate input.
2. **Strong-brake under-delivery:** when the teacher requests a strong negative longitudinal command, the residual head often predicts a less negative command. Add an asymmetric brake-tail loss that penalizes under-delivery more than over-delivery, only on registered teacher-positive strong-brake samples.

## Controlled v4.3 experiment

Four arms, all three lineages:
- frozen v4.2 (control);
- direction-aware gate only;
- brake-tail loss only;
- combined direction-aware gate + brake-tail loss.

Freeze the PPO and curve anchors. Use the exact same 300-episode mixed training collections and the same 3-round/40-epoch-per-round optimizer schedule. Do not add teacher queries or increase environment-interaction budget. Keep the original v4.2 checkpoint unchanged.

Reserve the new P3 development cohort 66000–66026: 15 capability seeds and 12 interaction seeds, with the same maps, traffic densities, target speeds and horizons as the registered capability/interaction suites. The domain is new and does not overlap the existing 50000–52999 training, 57000–57061 scale development, 61000–63999 SOTA training, 64000–64026 SOTA development or 65000–65599 final reserve. Include prior failure cases only as diagnostic traces; do not mix them into the new-cohort primary metric.

Report all lineages, all 27 seeds, paired transitions, collisions, off-road, timeout, route completion, speed, lane error, jerk, gate calibration, teacher-query count (must remain zero during replay), optimizer updates and sample exposures. No best-lineage selection.

Promotion gate: combined candidate must reduce interaction catastrophic failures on the new development cohort, must not increase standard-capability catastrophic failures, and must not trade away more than 5% of mean route completion or speed. Report uncertainty and every regression. If the direction-only or brake-only arm performs better, retain the simpler arm. If none improves, keep v4.2 as incumbent and stop this treatment.

The 65000–65599 final reserve remains sealed. No candidate is promoted by this experiment.
