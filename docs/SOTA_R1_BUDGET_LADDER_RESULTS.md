# SOTA-R1 budget ladder evidence audit

**Evidence snapshot:** 2026-11-29 JST  
**Scope:** development-domain budget ladder only. No final holdout access and no model promotion.

## 1. Artifact and execution receipts

| Family | Budget | Actions run | Arms | Actual new world steps | Teacher calls |
|---|---:|---|---:|---:|---:|
| PPO/SAC/TD3 | 32k | [46155325256](https://github.com/clonetimer/autodrive/actions/runs/46155325256) | 9 new + 3 R1 historical references | 288k new | 0 |
| PPO/SAC/TD3 | 100k | [46181655002](https://github.com/clonetimer/autodrive/actions/runs/46181655002) | 9 | 900k | 0 |
| PPO/SAC/TD3 | 200k | [46219885441](https://github.com/clonetimer/autodrive/actions/runs/46219885441) | 9 | 1.8M | 0 |
| BC/DAgger | 32k | [46158599460](https://github.com/clonetimer/autodrive/actions/runs/46158599460) | 6 online + archive control | 192k | 192k |
| BC/DAgger | 100k | [46198137956](https://github.com/clonetimer/autodrive/actions/runs/46198137956) | 6 | 600k | 600k |
| BC/DAgger | 200k | [46219905613](https://github.com/clonetimer/autodrive/actions/runs/46219905613) | 6 | 1.2M | 1.2M |
| SAC-Lag/SAC-PID | 32k | [46160947976](https://github.com/clonetimer/autodrive/actions/runs/46160947976) | 6 | 192k | 0 |
| SAC-Lag/SAC-PID | 100k | [46214852560](https://github.com/clonetimer/autodrive/actions/runs/46214852560) | 6 | 600k | 0 |
| SAC-Lag/SAC-PID | 200k | [46232604353](https://github.com/clonetimer/autodrive/actions/runs/46232604353) | 6 | 1.2M | 0 |
| EGPO-adapted (corrected v2) | 32k | [46170840580](https://github.com/clonetimer/autodrive/actions/runs/46170840580) | 3 | 96k | 96k |
| EGPO-adapted | 100k | [46214852672](https://github.com/clonetimer/autodrive/actions/runs/46214852672) | 3 | 300k | 300k |
| EGPO-adapted | 200k | [46232610688](https://github.com/clonetimer/autodrive/actions/runs/46232610688) | 3 | 600k | 600k |

The 200k classic RL and imitation runs were manually dispatched and completed all 12 and 9 jobs respectively, including Windows/Ubuntu unit jobs and aggregate. Each run used three independent training lineages and the same 27 development scenarios. All final-access flags are false.

## 2. Matched interaction results

Success counts below are aggregated across three training lineages × 12 interaction scenarios (36 evaluated episodes); they are not 36 independent scenario clusters.

| Method | 32k | 100k | 200k |
|---|---:|---:|---:|
| PPO | 4/36 | 2/36 | 9/36 |
| SAC | 0/36 | 1/36 | 11/36 |
| TD3 | 1/36 | 6/36 | 3/36 |
| BC | 19/36 | 19/36 | 19/36 |
| DAgger | 21/36 | 21/36 | 25/36 |

### 200k interaction diagnostics

| Method | Success | Collision | Offroad | Catastrophic | Route completion | Mean speed | Stall fraction |
|---|---:|---:|---:|---:|---:|---:|---:|
| PPO | 9/36 | 15 | 11 | 26 | 62.3% | 6.42 m/s | 0.7% |
| SAC | 11/36 | 6 | 8 | 14 | 57.9% | 4.91 m/s | 28.2% |
| TD3 | 3/36 | 4 | 5 | 9 | 29.5% | 1.85 m/s | 59.9% |
| BC | 19/36 | 14 | 1 | 15 | 78.1% | 5.29 m/s | 11.1% |
| DAgger | 25/36 | 9 | 0 | 9 | 86.8% | 5.02 m/s | 9.9% |

### Interpretation
- SAC shows the clearest 100k→200k improvement: interaction success 1/36→11/36, collisions 13→6 and catastrophic failures 19→14. It still has 8 offroad episodes and a 28.2% mean stall fraction; this is not a safety pass.
- PPO improves 2/36→9/36 and catastrophic failures 34→26, but interaction speed falls 9.30→6.42 m/s. It remains collision/offroad limited.
- TD3 regresses 6/36→3/36; mean speed falls 3.48→1.85 m/s and stall fraction rises 41.1%→59.9%.
- BC is flat at 19/36 across all three budgets. Its 200k capability result rises to 39/45, but interaction generalization remains unchanged.
- DAgger rises 21/36→25/36 from 100k to 200k, with collision 13→9 and offroad 0 at both rungs. However, per-lineage interaction successes are 12/12, 8/12 and 5/12; the third lineage regresses. This is a positive but not yet stable signal.

The analysis runner reports paired changes and two-way pigeonhole bootstrap intervals by resampling the three training lineages and the 12/15 scenario seeds independently. With only three lineages and 27 development scenarios, intervals remain exploratory; the final 600-seed holdout is the only planned confirmatory evaluation.

## 3. Safe-RL and EGPO-adapted results

### SAC-Lag / SAC-PID
At 32k both variants had 0/36 interaction successes and near-zero speed. At 100k:
- SAC-Lag: 4/36 interaction successes, 11 collisions, 7 offroad, 18 catastrophic, 4.44 m/s.
- SAC-PID: 1/36, 14 collisions, 5 offroad, 19 catastrophic, 4.00 m/s.

The 100k result improves driving capability versus the 32k stall baseline, but neither method establishes a safety advantage. The 200k tier has completed; see the receipt below.

### EGPO-style adaptation
The corrected 32k run 46170840580 is included in the audit input roster (matrix 15274610881, SHA-256 `c6407b2a8bdeeac212c44259c3b08069670eff0cd3fed6ad419e54615dcade95`); the invalid trigger-logic pilot 46166842436 remains excluded. The read-only audit must validate the corrected matrix before any paired 32k-to-100k conclusions.

At 100k, EGPO-adapted obtains 0/45 capability and 0/36 interaction successes, with 38 capability and 31 interaction offroad episodes. Mean speed is 2.67/2.72 m/s and route completion 6.7%/6.9%. It is a negative result. The method is explicitly an adaptation with learner-triggered C0 takeover and four cost channels, not exact reproduction of the original EGPO code. The 200k tier has completed; see the receipt below.

### Paired two-way cluster-bootstrap deltas (100k → 200k, interaction)
The read-only audit resamples the three training lineages and the 12 scenario seeds independently (two-way pigeonhole bootstrap, 5,000 replicates). Deltas are new minus old; rates are percentage points.

| Method | Success-rate delta | 95% CI | Per-lineage success delta |
|---|---:|---:|---|
| PPO | +19.4 pp | [0.0, 47.2] pp | 0.0, +25.0, +33.3 pp |
| SAC | +27.8 pp | [+2.8, +58.3] pp | +33.3, +33.3, +16.7 pp |
| TD3 | −8.3 pp | [−33.3, +11.1] pp | +8.3, −16.7, −16.7 pp |
| BC | 0.0 pp | [−16.7, +13.9] pp | −8.3, 0.0, +8.3 pp |
| DAgger | +11.1 pp | [−16.7, +38.9] pp | +25.0, +16.7, −8.3 pp |

The SAC success-rate interval is positive in this development-only paired analysis, and all three SAC lineages improve. PPO's interval touches zero and its speed drops in every lineage. DAgger's interval includes zero and its third lineage regresses. These intervals are exploratory with only three training lineages and 12 interaction scenario clusters; they do not establish final-domain generalization.

## 4. Statistical and experimental boundaries
- All methods use the same 27 development scenarios (15 capability + 12 interaction) and three training lineages. Repeated lineages are not additional independent scenarios.
- No post-hoc tuning or checkpoint selection is performed from these results.
- R1 historical reference is not treated as a matched-budget training arm.
- CAT remains asset/provenance blocked; SAFER remains paper-only pending official code.
- The source-defined final reserve 65000–65599 (600 unique seeds) remains sealed. The plan-only final manifest is merged and passed Windows/Ubuntu checks; no final episodes have been run.
- No model is promoted and no deployment-safety claim is made.

## 5. Next execution
1. Both explicit 200k dispatches have completed; do not repeat training.
2. Run the expanded 12-matrix read-only audit and require all 24 method-budget combinations, exact registered development seeds and all three lineages.
3. Freeze candidate roster, checkpoint hashes and analysis contrasts before any authorized final 600-scene evaluation.


## 200k safe-RL result — run 46232604353
The explicit 200k SAC-Lag/SAC-PID matrix completed all nine jobs, including
Windows and Ubuntu unit tests and aggregate validation. Matrix artifact
15299668132, SHA-256
`2f92f2c60e49c8a2aacba0cb2ea5036a9f592f8b936e71f737ce083c1f195551`.

| Method | Capability success | Interaction success | Interaction collision | Interaction offroad | Interaction catastrophic | Interaction completion | Interaction speed | Interaction stall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Frozen R1 reference | 45/45 | 33/36 | 1 | 0 | 1 | 94.9% | 4.76 m/s | 10.8% |
| SAC-Lag 200k | 10/45 | 5/36 | 6 | 1 | 7 | 25.8% | 2.02 m/s | not recorded in aggregate excerpt |
| SAC-PID 200k | 12/45 | 8/36 | 12 | 3 | 15 | 40.9% | 3.53 m/s | not recorded in aggregate excerpt |

The R1 row is the previously frozen mixed300 reference, reused without retraining
or duplicate evaluation. It is explicitly `budget_matched=false`; this is
strong development-domain evidence for the current R1 candidate, not a
resource-matched superiority claim. SAC-Lag/PID 200k do not displace R1.

## 200k EGPO-adapted result — run 46232610688
All seven jobs succeeded (two OS unit tests, separate 400-step smoke, three formal arms and aggregate). Matrix artifact 15300484322, SHA-256 `581d891cfcb3b098777f210fd335da29bfdf50bad47526f42ed254facc6a4a1b`. Three input ZIP download digests and matrix upload digest match Actions artifact metadata; the corresponding six PID input digests and PID matrix digest also match. These are archive-level log/metadata checks, not a new independent checkpoint rehash.

| Suite | Success | Collision | Offroad | Catastrophic | Mean completion | Mean speed |
|---|---:|---:|---:|---:|---:|---:|
| Capability | 0/45 | 0 | 44 | 44 | 3.37% | 1.76 m/s |
| Interaction | 0/36 | 0 | 33 | 33 | 3.28% | 1.92 m/s |

This is a driving failure, not a safety advantage. Preserve the failed adaptation at all budgets; do not scale it further or omit it from the candidate roster solely because of this result. The full 12-matrix audit is required before reporting complete paired statistics. No final-domain evaluation has been executed by this change.
