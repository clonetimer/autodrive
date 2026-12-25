# AutoDrive R1 — core research and performance roadmap

**Status:** R1 remains the primary in-house algorithm candidate. External methods are controls, not the project destination.  
**Evidence snapshot:** 2026-11-29. All results below are simulation-development evidence; no model is promoted and no real-vehicle claim is made.

## 1. Research identity and system boundary

AutoDrive R1 is the complete staged driving-policy pipeline:

1. **PPO capability base** — learns the initial state-based driving policy.
2. **Full-action capability BC / DAgger** — distils privileged IDM actions into the deployable state policy.
3. **Curve / route DAgger adapter** — learns steering corrections while retaining the base policy.
4. **GPL mixed DAgger adapter** — learns a bounded longitudinal residual and a learned intervention-authority gate, conditioned on scene history and neighbour presence.

The deployed R1 candidate is the composed policy, not the isolated PPO, BC, SAC, or DAgger component. Runtime RouteAssist and SafetySupervisor are disabled in raw evaluation; expert controllers are training-only.

External PPO/SAC/TD3, BC/DAgger, SAC-Lag/SAC-PID and EGPO-adapted runs remain useful baselines and ablations. They do not replace R1 as the core development objective.

## 2. Verified R1 evidence

### 2.1 R1's own data/compute scale ladder

Run [46142768852](https://github.com/clonetimer/autodrive/actions/runs/46142768852) completed all 15 new arms, six archived controls, Windows/Ubuntu unit checks and aggregation. Matrix artifact [15263812327](https://github.com/clonetimer/autodrive/actions/runs/46142768852/artifacts/15263812327), SHA-256 `b374dbdb89e1d967446fb108e549f29bba3f14ef61788ae92acfb614e05a54c4`.

| R1 GPL collection mode | Episodes per lineage | Capability success | Interaction success | Collision | Offroad | Catastrophic | Collected transitions, 3 lineages |
|---|---:|---:|---:|---:|---:|---:|---:|
| Standard | 15 | 42/45 | 19/36 | 11 | 6 | 17 | 18,615 |
| Standard | 60 | 43/45 | 24/36 | 7 | 5 | 12 | 74,613 |
| Standard | 150 | 42/45 | 24/36 | 6 | 5 | 11 | 189,873 |
| Standard | 300 | 43/45 | 27/36 | 5 | 4 | 9 | 378,362 |
| Mixed | 60 | 43/45 | 28/36 | 5 | 3 | 8 | 78,555 |
| Mixed | 150 | 44/45 | 30/36 | 3 | 3 | 6 | 198,873 |
| **Mixed** | **300** | **44/45** | **31/36** | **2** | **3** | **5** | **396,106** |

Interpretation:
- Mixed curriculum is consistently stronger than standard-only collection in the higher-budget rungs.
- Mixed-60 to mixed-300 improves interaction success by 3/36, removes 3 collisions and 3 catastrophic failures.
- Mixed-150 to mixed-300 adds only one interaction success and removes one collision and one catastrophic failure: the marginal gain is smaller.
- These are data-plus-compute scaling results, not fixed-compute sample-efficiency results. The same 27 development scenarios were reused; this is not final generalization.

### 2.2 R1 versus external 200k controls

The 200k SAC-Lag/SAC-PID run [46232604353](https://github.com/clonetimer/autodrive/actions/runs/46232604353) completed all nine jobs. Its aggregate also reused the frozen R1 reference:

| Candidate | Capability | Interaction | Interaction collision | Offroad | Catastrophic |
|---|---:|---:|---:|---:|---:|
| **Frozen R1 mixed300** | **45/45** | **33/36** | **1** | **0** | **1** |
| SAC-Lag 200k | 10/45 | 5/36 | 6 | 1 | 7 |
| SAC-PID 200k | 12/45 | 8/36 | 12 | 3 | 15 |

This is a strong reason to keep R1 as the incumbent. However, the SOTA runner explicitly records R1 as a historical frozen reference with `budget_matched=false`. Do not describe this as a fair equal-compute victory.

### 2.3 R1's own architecture experiments that did not win

Keep these negative results; do not repeat the same experiment without new evidence:

- Temporal-neighbour / separate-empty-gate T/E/TE: C0 29/36 interaction, T 28/36, E 25/36, TE 27/36. No promotion.
- Future-risk F/FC: F 28/36, FC 28/36, matched C0 29/36. The held-aside collection had no positive collision windows, so the collision predictor lacked positive training coverage.
- Residual PPO P/L/JL: C0 29/36, P 28/36, L 27/36, JL 26/36. No promotion.
- ScenarioNet/recorded-scene transfer remains a narrow three-example diagnostic, not a generalization result.

## 3. Full-pipeline resource accounting

The current SOTA reference script records historical per-lineage exposure as PPO / capability BC / curve collection / mixed300 GPL collection:

| Lineage | PPO world steps | BC collection | Curve collection | Mixed300 GPL collection | Total world interactions |
|---|---:|---:|---:|---:|---:|
| 101 | 32,768 | 8,577 | 4,962 | 133,501 | **179,808** |
| 202 | 32,768 | 8,577 | 4,971 | 131,361 | **177,677** |
| 303 | 32,768 | 8,577 | 5,024 | 131,244 | **177,613** |
| **Total** | **98,304** | **25,731** | **14,957** | **396,106** | **535,098** |

The three supervised/teacher-guided collection stages account for 436,794 expert/supervisor action queries across the three lineages. They are distinct teachers (IDM, RouteAssist, SafetySupervisor), not a single interchangeable oracle.

This resource vector is more informative than a single “training step” number:
- real environment interactions per stage;
- expert/supervisor action queries by stage;
- unique stored transitions;
- optimizer updates;
- optimizer sample exposures (epochs × actual minibatch samples);
- wall-clock time and runtime/dependency identity;
- final checkpoint hashes and stage-to-stage hash links.

The old frozen artifacts contain exact stage interaction counts, but do not consistently persist optimizer-update/sample-exposure counters. The accompanying code change instruments PPO, BC, curve DAgger and GPL so future R1 runs can report those values. The ledger tool marks missing legacy counters as unavailable; it does not infer or fabricate them.

**No scalar equal-budget claim is permitted** until all these resource dimensions are reported. R1's roughly 178k environment interactions per lineage are near the external 200k RL rung, but the expert calls and supervised optimizer work are additional resource dimensions.

## 4. Immediate execution plan

### P0 — freeze the R1 incumbent and evidence
- Preserve the three frozen mixed300 checkpoint lineages and their existing SHA-256 identities.
- Do not replace them with the latest SAC or DAgger baseline.
- Keep all negative architecture experiments in the evidence ledger.

### P1 — complete resource instrumentation
- Record exact PPO optimizer updates and sample exposures, including across segmented resume.
- Record BC distillation batches/sample exposures.
- Record curve and GPL optimizer updates/sample exposures per iteration.
- Generate one hash-linked full-pipeline resource ledger per lineage.
- Reconcile the historical static exposure receipt with the actual archived stage artifacts.

### P2 — failure attribution (first evidence slice complete)

PR #28 failure atlas, PR #29 mixed60/mixed300 recurrence audit and PR #30 paired base/curve/full-R1 replay are complete. The 126-episode replay found 2/36 interaction successes for PPO base, 17/36 for PPO+curve and 31/36 for full R1. GPL resolves 14 scale-development failures with no scale success-to-failure transitions, but introduces one focused bottleneck collision regression in the SOTA failure cohort. Preserve GPL as the incumbent contribution while investigating its remaining failure modes; do not interpret this replay as causal proof or final generalization.

For new or re-examined failures, retain scenario seed, lineage, profile, event type, onset time, route completion, speed, stall, lane error, jerk, neighbour context, gate authority, base action, raw/effective residual, final action and teacher disagreement. Keep the intersection lateral-control recurrence separate from longitudinal GPL hypotheses.

### P3 — directional GPL calibration: matched training complete; new-cohort evaluation pending

PR #33 / CI run [46257941330](https://github.com/clonetimer/autodrive/actions/runs/46257941330) reproduced the frozen v4.2 directional-calibration audit. PR #34 corrected v4.3 initialization to load each exact frozen v4.2 GPL state dict before fine-tuning; no-op initialization tests check all three variants against v4.2 outputs.

Matched training run [46258361492](https://github.com/clonetimer/autodrive/actions/runs/46258361492) completed 11/11 jobs: contract tests, nine candidate trainings (3 lineages x 3 variants), and strict aggregation. Training summary artifact [15309197302](https://github.com/clonetimer/autodrive/actions/runs/46258361492/artifacts/15309197302), SHA-256 `1f2f3f5793049c6047369752e4adac04971f044ddecd1f89546da2c09391a24d`.

Per variant, optimizer resources were matched across the three treatments within each lineage:
- lineage 101: 13,920 updates / 7,090,000 sample exposures;
- lineage 202: 13,680 / 6,997,280;
- lineage 303: 13,520 / 6,890,920.
Each treatment used 41,120 updates and 20,978,200 sample exposures across all three lineages. All nine receipts report zero new environment interactions, zero teacher calls, no validation/release/final access and no promotion.

Original training-data diagnostic holdout (not independent validation):
- Rear-closing-only / low-severity / teacher-negative gate false positives: v4.2 95/662 (14.35%); direction-only 79/662 (11.93%); brake-tail 72/662 (10.88%); combined 64/662 (9.67%).
- Strong front-braking under-delivery: v4.2 132/210 (62.86%); direction-only 132/210 (62.86%); brake-tail 127/210 (60.48%); combined 126/210 (60.00%).
- Lineage 101 regresses on both diagnostics for all three variants; lineage 202 improves clearly; lineage 303 changes little. The pooled improvements do not establish stable cross-lineage gains.

Next: run paired raw MetaDrive evaluation of frozen v4.2 and all three v4.3 variants across all three lineages on the reserved 27-scenario P3 cohort 66000–66026 (15 capability + 12 interaction). Runtime SafetySupervisor and RouteAssist remain disabled. Report every paired transition, two-way lineage/scenario bootstrap intervals, collisions, offroad, timeouts, completion, speed, lane error, jerk, stall and exact resources. Keep v4.2 as incumbent unless a candidate passes the predeclared non-regression gate. The 65000–65599 final reserve remains sealed.

### P4 — paired development evaluation
- Use only the new reserved cohort 66000–66026: 15 capability and 12 interaction scenarios.
- Compare frozen v4.2, direction-only, brake-tail-only and combined candidates for all three lineages.
- Verify all 24 lineage/arm/suite receipts and checkpoint hashes; report every episode and paired transition.
- Use two-way paired bootstrap over training lineages and scenario seeds; no best-seed selection.
- Provisional gate: reduce interaction catastrophic failures, do not increase capability catastrophic failures, and preserve route completion/speed within 5% and jerk/lane error within 5%.
- No final holdout tuning; no model promotion from this development evaluation.

### P5 — final evaluation gate
The final reserve 65000–65599 (600 seeds) remains sealed. First freeze candidate roster, all checkpoint hashes, code/dependency manifests and the analysis script; final execution requires explicit authorization.

## 5. Current external experiment status

- Classic PPO/SAC/TD3 200k and BC/DAgger 200k are complete.
- SAC-Lag/SAC-PID 200k run 46232604353 is complete; R1 remains far ahead on the shared development matrix, but the R1 reference is not budget matched.
- EGPO-adapted 200k run 46232610688 completed all seven jobs but achieved 0/45 capability and 0/36 interaction successes, with 44/45 and 33/36 offroad failures respectively. Retain as a negative result; stop EGPO budget scaling.
- CAT remains asset/provenance blocked; SAFER remains paper-only pending official code.

## 6. Decision

AutoDrive R1 remains the primary in-house algorithm and the incumbent to improve. External SOTA comparisons continue as controls. The next engineering work is full-pipeline resource accounting and failure-driven diagnosis; no new architecture or large training sweep should start before those two deliverables are complete.
