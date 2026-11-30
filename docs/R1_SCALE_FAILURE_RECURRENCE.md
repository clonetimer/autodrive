# R1 P2: recurrence audit across mixed-60 and mixed-300

## Question
Are the failures in the first frozen-R1 SOTA development atlas isolated to that cohort, or do the independently registered R1 scale-development episodes show the same stage/seed patterns? Does increasing GPL collection from 60 to 300 episodes per lineage remove them?

## Frozen sources
- Mixed-60: run 46131274369, three lineages, 27 registered development scenarios per lineage.
- Mixed-300: run 46142768852, same 27 development scenario IDs per lineage.
- Both budgets use the same per-lineage PPO base and curve/lateral checkpoint hashes; the GPL longitudinal adapter is different. The audit verifies all stage requests, raw MetaDrive environment identities, episode/trace rosters and the frozen 300 adapter hashes.
- GitHub Actions artifact downloads verify the outer archive digests. Expected source artifact IDs and SHA-256 values are embedded in the audit manifest.

## Current manual inspection finding (to be reproduced by the CI artifact)
The mixed-300 interaction suite has 31/36 successes versus 28/36 for mixed-60 (+3 aggregate successes), but the gain is not monotonic per lineage or scenario. The exact intersection_stress seed 57057 is off-road in lineages 202 and 303 under both budgets; seed 57058 is also off-road in lineage 202 under both budgets. This is persistent despite increasing GPL collection from 60 to 300.

The archived terminal tails show a consistent lateral-control signal in those intersection failures: navigation command is left, the curve adapter's signed steering correction is negative, and applied steering is materially below the base steering. For example, lineage 202 / seed 57057 ends with base steering about 0.091 versus applied about 0.018; lineage 303 / seed 57057 has about 0.202 versus 0.044. In those same terminal windows, the GPL longitudinal gate/correction is near zero in the 300-episode candidate. This is a strong hypothesis that the frozen base+curve stack is implicated, not proof of causality: the traces are terminal windows, and longitudinal actions earlier in the episode can alter later vehicle state.

The independent SOTA development atlas in PR #28 also shows intersection_stress seed 64021 failing in lineages 202 and 303, but by timeout/stall rather than off-road. The recurrence is therefore stage-level across two separate development cohorts, not a single repeated seed across cohorts.

## Decision
Do not add another GPL architecture or increase the collection budget again. The next experiment should be a paired raw-MetaDrive ablation on only already-consumed development seeds: (1) base PPO, (2) base PPO + frozen curve adapter, (3) full frozen R1 (base + curve + GPL). This isolates whether the failure first appears at the base policy, lateral adapter, or longitudinal residual. Include the 12 interaction seeds 57050–57061 and the already-consumed SOTA failure seeds 64019 (bottleneck_stress) and 64021 (intersection_stress), with same per-lineage checkpoints and no runtime RouteAssist/SafetySupervisor. No training, validation/release access, final-holdout access or model promotion.
