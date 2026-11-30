# AutoDrive R1 — core research and performance roadmap

> **2026-11-30 stage closeout (proposed documentation update):** See [R1 stage closeout](R1_STAGE_CLOSEOUT_20261130.md) for the current decision and [evidence ledger](r1_stage_closeout_20261130.json). Retain frozen v4.2; stop the completed exploratory lines. The earlier roadmap below is historical planning, not authorization to restart deferred experiments. Do not merge this documentation change while the final execution tree is frozen.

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

### P2 — build an R1 failure atlas before designing another architecture
For every failed R1 development episode, retain:
- scenario seed, lineage, stage/profile and exact event type;
- collision/offroad onset time and time-to-event;
- route completion, speed, stall fraction, lane error and jerk;
- visible-neighbour count, attention/presence state, learned gate authority;
- base longitudinal action, raw residual, effective residual and final action;
- whether the teacher/supervisor disagreed and what correction it requested.

Group failures by causal pattern (collision, offroad, missed braking, excessive braking/stall, curve/route tracking). Do not assume a failure is a perception problem or a gate problem without trajectory evidence.

### P3 — one failure-driven R1 improvement, not another generic module
Only after P2 identifies a repeated failure mechanism, design one controlled treatment. The leading hypothesis is event-window DAgger: collect and label short pre-failure windows from raw R1 rollouts, then train the same GPL architecture with a predeclared failure-window weighting/sampling rule. Keep the current mixed300 arm as the control, preserve the same PPO/BC/curve anchors, use three lineages and a fixed environment-interaction/teacher-query budget, and report both standard capability and interaction suites.

This is a hypothesis, not an approved performance claim. If the failure atlas does not show a repeated, learnable action-correction pattern, do not run this treatment; choose the intervention from the observed failure mechanism instead.

### P4 — paired development evaluation
- Use the same 27 already-consumed SOTA development scenarios for all lineages and candidates.
- Report every lineage, all failed episodes and paired transitions.
- No best-seed selection, no tuning against the final holdout.
- A candidate must improve interaction safety without trading away standard capability, speed or comfort.

### P5 — final evaluation gate
The final reserve 65000–65599 (600 seeds) remains sealed. First freeze candidate roster, all checkpoint hashes, code/dependency manifests and the analysis script; final execution requires explicit authorization.

## 5. Current external experiment status

- Classic PPO/SAC/TD3 200k and BC/DAgger 200k are complete.
- SAC-Lag/SAC-PID 200k run 46232604353 is complete; R1 remains far ahead on the shared development matrix, but the R1 reference is not budget matched.
- EGPO-adapted 200k run 46232610688 was still running at the last verified status; do not report a result until its aggregate and artifacts finish.
- CAT remains asset/provenance blocked; SAFER remains paper-only pending official code.

## 6. Decision

AutoDrive R1 remains the primary in-house algorithm and the incumbent to improve. External SOTA comparisons continue as controls. The next engineering work is full-pipeline resource accounting and failure-driven diagnosis; no new architecture or large training sweep should start before those two deliverables are complete.
