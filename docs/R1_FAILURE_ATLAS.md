# AutoDrive R1 failure atlas — mixed300 paired development evidence

**Source candidate run:** 46142768852  
**Matched raw-curve baseline run:** 46129461060  
**Domain:** r1_rebuild_dev, 27 unique scenario seeds (15 capability + 12 interaction)  
**Training lineages:** 101, 202, 303; 81 evaluated episodes per policy across three lineages

## 1. Paired component contribution: raw curve baseline → full R1 mixed300

The baseline and candidate use the same PPO base and lateral curve-adapter hashes within each lineage. The only added learned component is the GPL longitudinal adapter. Both policies are evaluated raw, with runtime RouteAssist and SafetySupervisor disabled.

| Suite | Raw curve success | Full R1 success | Failure → success | Success → failure | Catastrophic resolved | Catastrophic introduced |
|---|---:|---:|---:|---:|---:|---:|
| Capability | 41/45 | 44/45 | 3 | 0 | 3 | 0 |
| Interaction | 17/36 | 31/36 | 14 | 0 | 14 | 0 |
| **Total** | **58/81** | **75/81** | **17** | **0** | **17** | **0** |

Per-lineage interaction success:

| Lineage | Raw curve | Full R1 mixed300 |
|---|---:|---:|
| 101 | 4/12 | 11/12 |
| 202 | 7/12 | 9/12 |
| 303 | 6/12 | 11/12 |

The GPL stage is making a substantial positive contribution on this development matrix: all three lineages improve interaction success, 17 catastrophic episodes are resolved, and no new catastrophic episode is introduced in the 81 paired episodes.

Mean paired deltas:
- Capability: route completion +1.56 percentage points; speed −0.08 m/s; lane absolute error −0.002 m.
- Interaction: route completion +12.91 percentage points; speed −0.65 m/s; lane absolute error approximately unchanged (+0.0002 m).

These are paired development results on 27 unique scenarios, not 81 independent scenario samples and not final generalization evidence.

## 2. Six remaining failed R1 episodes

All six candidate failure episodes were already failures under the raw-curve baseline. They are inherited failure modes, not regressions introduced by GPL.

| Lineage | Suite / stage | Seed | Failure | Tail signature |
|---|---|---:|---|---|
| 101 | Interaction / bottleneck_stress | 57055 | Collision | Rear-risk reaches 1.0; TTC unavailable; lane offset about −1.19 m; GPL authority near zero |
| 202 | Capability / intersection_yield | 57010 | Offroad | Lane offset about −0.65 m; no visible neighbor; presence gate is zero |
| 202 | Interaction / ramp_merge_stress | 57052 | Collision | Front risk about 0.99; TTC about 0.025 s; safe target 0 m/s; GPL reduces base throttle about 0.223 to 0.024 but still leaves positive throttle |
| 202 | Interaction / intersection_stress | 57057 | Offroad | Lane offset about −0.65 m; visible neighbors; steering/lateral tracking error dominates tail |
| 202 | Interaction / intersection_stress | 57058 | Offroad | Lane offset about −0.67 m; visible neighbors; persistent lateral error |
| 303 | Interaction / intersection_stress | 57057 | Offroad | Same scenario seed 57057 also fails in lineage 202; lane offset about −0.66 m |

There are six failed episodes but only five distinct failing scenario-stage keys because intersection_stress seed 57057 repeats across two training lineages.

## 3. Research interpretation

### Finding A — GPL is contributing; do not replace it with SAC/DAgger

The matched raw-curve comparison shows that adding GPL resolves 17 catastrophic episodes and introduces none on this small development matrix. The next R1 increment should preserve the current GPL learner as the longitudinal component while testing improvements elsewhere.

### Finding B — the remaining offroad failures point to lateral / route-intent investigation

Four of the six remaining failures are offroad at intersection stages. GPL is a longitudinal-only residual adapter and the steering channel is passed through unchanged. The immediate failure tails show persistent lane offset; they do not establish that the longitudinal learner caused these failures.

The next hypothesis should therefore be intersection-aware route intent and lateral steering support, not another generic GPL DAgger schedule. This remains a hypothesis: the 27-scene matrix is too small for causal attribution.

### Finding C — preserve two separate collision hypotheses

- Ramp merge: the residual brakes substantially but still leaves positive throttle at very low TTC and zero safe target. Investigate braking-margin calibration and action saturation; one event is not enough to justify a new architecture.
- Bottleneck: rear-risk is high and TTC is unavailable. Preserve the trace; do not infer a rear-end cause without checking the crash object and temporal onset.

## 4. Next experiments

1. Rebuild GPL on the new instrumented baseline from run 46238700012; do not combine historical GPL weights with new base/lateral weights.
2. Compare the new full R1 policy against its own raw-curve baseline on identical r1_rebuild_dev episodes.
3. Freeze the complete resource vector: actual world steps by stage, teacher-label steps, supervisor decision steps, optimizer updates, optimizer sample exposures, wall time and checkpoint hashes.
4. If intersection lateral failures repeat, use an additional disjoint R1 development block for diagnostic evaluation before changing the lateral adapter. Keep R1 validation/release and the SOTA final reserve sealed.

**Claim boundary:** diagnostic failure atlas and paired component contribution only; no model promotion, safety certification or final generalization claim.
