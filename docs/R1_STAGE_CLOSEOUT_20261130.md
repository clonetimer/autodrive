# AutoDrive R1 — exploratory-stage closeout (2026-11-30 JST)

**Decision: close the current exploratory candidate-improvement stage; retain the frozen mixed300 R1 v4.2 incumbent.** Engineering evidence for the bounded experiments is complete, but the absolute performance acceptance gate is not passed. This is not a release, a road-safety claim, a final SOTA result or an authorization to run the final reserve.

## 1. What is frozen

AutoDrive R1 remains the project's algorithm: PPO capability base → full-action BC/DAgger → learned curve/route steering adapter → authority-gated longitudinal (GPL) mixed DAgger. External methods are controls. Keep all three original lineages (101/202/303), all three component hashes per lineage and the hash-bound lateral/GPL dependency. No diagnostic steering head or experimental GPL weights replace the incumbent. Main at closeout is `e748d0ec1622905d765404a30bbb39a9f171cb61`, tree `f8c7b543b7d69004f1122320e7aa7524387814ae`; do not merge even this documentation PR while the exact SOTA execution tree must remain sealed.

## 2. Evidence and remaining performance gap

The consumed original frozen validation ([46147803653](https://github.com/clonetimer/autodrive/actions/runs/46147803653)) completed 9/9 jobs, 180 unique scenarios and 1,080 paired rollouts. The candidate and C0 each contribute 540 rollouts across three lineages. Repeated scenarios across lineages are not independent scenarios.

| Metric | R1 | C0 | Absolute gate | Result |
|---|---:|---:|---:|---|
| Standard success | 287/300 (95.67%) | 274/300 (91.33%) | ≥98% | FAIL |
| Interaction success | 200/240 (83.33%) | 179/240 (74.58%) | ≥85% | FAIL |
| Interaction catastrophic | 36/240 (15.00%) | 50/240 (20.83%) | ≤5% | FAIL |

R1 improves over C0, but 16 collision and 20 offroad interaction outcomes remain. Other original route, lane, speed and curve gates remain in force; this table is not a replacement protocol. No candidate promotion or release-domain access. On the already-consumed 36 interaction development episodes, base/curve/full R1 successes were 2/17/31 (offroad 21/7/3); mixed scale 60/150/300 successes 28/30/31 (catastrophic 8/6/5). These motivate retaining the staged architecture, not a new independent generalization claim. The 200k SOTA development matrix had frozen R1 33/36, DAgger 25/36, BC 19/36, SAC 11/36, PPO 9/36, SAC-PID 8/36, SAC-Lag 5/36, TD3 3/36, EGPO-adapted 0/36. These are development comparisons with a historical R1 reference, not equal-compute SOTA superiority. Original resource totals: 535,098 environment steps and 436,794 teacher queries; legacy optimizer exposures are not fully available.

## 3. Research disposition

| Line of investigation | Evidence | Disposition |
|---|---|---|
| Original failure atlas, scaling, component attribution | #28–30 | Preserve; no repeated collection |
| Instrumented full-pipeline study | #31 | Deferred draft; no additional rebuild authorized, no claim of completed new pipeline |
| Directional/brake-tail GPL and matched continuation | #33/#34/#38 | Frozen/control/directional 30/36 interaction; brake-tail and combined 31/36, catastrophes 3/3/3/2/2. Only one additional success, no robust cross-lineage proof; reserve brake-tail and combined as experimental, retain v4.2 |
| Shadow teacher and raw reproducibility | #40/#41 | Strict replay remains blocked: 5/18 numerical matches despite 18/18 binary matches; raw repeats 10/18 numerical. Keep evidence and do not relax gates |
| Original training support and IDM labels | #43–46/#50 | Stop. Original BC no post-wait support, GPL 8,668 post-wait nonpositive base instances with no +0.2 safety-teacher targets; training pilot 2,482 held positives, zero negative; dense original 2,925 positives, zero negative. Preserve original aggregate failure, repaired read-only acceptance and unintended duplicate separately |
| Intervention and synthetic crossing | #51/#52 | Mechanism diagnostics only. 20 short branches show displacement, not durable recovery. 60 synthetic branches: collisions 2/1/1/6/1 (frozen/wait/moderate/maximum/delayed); maximum throttle unsafe in this controlled setting, no real-world inference. |
| Historical outcome preferences | #53 | Stop. 6/18 contexts match, 17 sustained-progress preferences, 19 abstentions, zero catastrophic/route-success preferences; fitting gate failed |
| Live randomized recovery | #54 | Stop. 84 assigned trials, 34,261 steps, 66 complete windows, durable recovery 16 vs 20, all three learning gates failed, zero fitted models. No expansion or reinterpretation as causal safety gain |
| Intersection steering head-only | #55 | Reserve as offline research. All three MAEs improve but only 2/3 lineages pass; no closed-loop evidence, no GPL rebinding |

### Last experiment: matched offline steering (#55)

| Lineage | Frozen MAE | Control MAE | Treatment MAE | Gate |
|---|---:|---:|---:|---|
| 101 | 0.170413 | 0.170368 | 0.162845 | FAIL |
| 202 | 0.184276 | 0.184227 | 0.172128 | PASS |
| 303 | 0.178547 | 0.178839 | 0.168340 | PASS |

Prespecified minimum gain 5% vs both original and matched continuation, with per-seed improvement and preservation criteria. 101 misses the gain threshold. Same two internal-check seed IDs are shared across lineages; original base saw these BC data. This is teacher-fidelity evidence, not independent validation. Do not lower thresholds or choose only successful lineages. Both arms used 1,272 optimizer updates and 322,548 sample exposures across three lineages. No new simulator steps or teacher queries. The exact #55 ZIP SHA-256 was checked locally at closeout, and its summary explicitly records no promotion, no GPL rebind and no candidate rollouts.

## 4. Administrative closeout and custody

The companion [machine-readable ledger](r1_stage_closeout_20261130.json) pins the original candidate component hashes, 19 research draft PR heads and 21 evidence artifact references, including negative and failed results. Historical artifact integrity is based on CI archive checks and metadata; the latest #55 ZIP was locally downloaded and byte-verified. Preserve research branches as archives, not as merge-ready product code. Do not close/delete their refs before the maintainer secures their evidence. Artifacts have finite retention: an index and digest do not replace permanent artifact storage. Export the original archives to the authorized evidence store before expiry. This proposed documentation-only PR is not merged.

The current experimental phase can stop without another simulation or training run. Administrative actions remain: maintainer review of this closeout, archival handling of the 19 drafts, and permanent evidence retention. #31 remains deferred; legacy optimizer accounting limitations are recorded, not backfilled with assumptions.

## 5. Boundary to the next stage

- R1 validation 53000–53179 is consumed; never use it for fitting or selection. Release reserve 54000–54314 (315) remains sealed; absolute gates failed.
- SOTA final reserve 65000–65599 (600) remains sealed. #49 prepared an exact-tree plan for 225 jobs / 45,000 planned rollouts. PR plan and development smoke passed; neither is final execution nor independent authorization. The custodian must independently authorize the matching main plan and configure the protected environment, prevent self-review, and manually dispatch the existing workflow after approval. Do not execute or alter main in this closeout. No final accuracy or safety claim.
- No new algorithm exploration unless a separately approved phase specifies a new evidence basis, explicit resource ceiling, and preregistered gates. A new candidate must preserve the original anchors, validate any changed hash bindings and undergo independent evaluation; do not reuse consumed development or validation as confirmation.

**Stage status:** exploratory study concluded; incumbent retained; performance breakthrough not achieved to acceptance standard. Administrative review and independently authorized final comparison remain pending.
