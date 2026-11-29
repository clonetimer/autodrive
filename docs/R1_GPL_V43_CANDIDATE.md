# R1 v4.3 candidate — direction-aware GPL gate

## Scope

This is a candidate-only artifact format. The PPO checkpoint and v3.2 curve adapter remain frozen. The v4.2 longitudinal residual remains the incumbent and is not overwritten.

## Candidate architecture

The v4.3 gate receives ten additional features derived only from the current 62-D policy-visible observation:
- front/rear presence and closing counts;
- minimum front/rear longitudinal gap;
- minimum front/rear time-to-contact proxy;
- maximum front/rear closing speed.

The proxy uses the ego-to-road heading error to rotate relative neighbour position/velocity into road-tangent coordinates, and a short lateral sweep to exclude clearly non-overlapping adjacent traffic. It is explicitly approximate; it is not the simulator's authoritative TrafficRisk and is not a rule-based controller.

The residual head and action mapping are unchanged. Steering remains an exact structural pass-through. The new gate weights are initialized so all ten new feature weights are zero and the original v4.2 gate weights/bias are copied. The brake-tail variant retains the v4.2 architecture and changes only the asymmetric loss. Therefore, all three variants begin from the exact frozen v4.2 checkpoint; the directional and combined variants are exact v4.2 no-ops before fine-tuning.

## Matched training — complete

Run [46258361492](https://github.com/clonetimer/autodrive/actions/runs/46258361492) completed all 11 jobs: contract tests, nine candidate trainings (three lineages x three variants) and strict aggregation. Summary artifact [15309197302](https://github.com/clonetimer/autodrive/actions/runs/46258361492/artifacts/15309197302), SHA-256 `1f2f3f5793049c6047369752e4adac04971f044ddecd1f89546da2c09391a24d`.

All variants use the same original mixed-300 DAgger collections and exact frozen PPO/curve anchors. Each variant uses:
- lineage 101: 13,920 optimizer updates / 7,090,000 sample exposures;
- lineage 202: 13,680 / 6,997,280;
- lineage 303: 13,520 / 6,890,920.

No new expert queries or environment interactions were used for training. The original training-seed diagnostic holdout was not used for gradients. No validation, release or final data was accessed.

### Original training-data diagnostic holdout

| Metric | Frozen v4.2 | Direction-only | Brake-tail-only | Combined |
|---|---:|---:|---:|---:|
| Rear-only low-severity gate false positives | 95/662 (14.35%) | 79/662 (11.93%) | 72/662 (10.88%) | 64/662 (9.67%) |
| Strong front-brake under-delivery | 132/210 (62.86%) | 132/210 (62.86%) | 127/210 (60.48%) | 126/210 (60.00%) |

These are exploratory diagnostics on the original training collection, not independent validation. The lineage-level effects are mixed: lineage 101 regresses on both diagnostics for all three variants; lineage 202 improves clearly; lineage 303 changes little. The pooled improvement does not establish stable cross-lineage gains.

## Paired raw MetaDrive P3 development evaluation

Compare four arms for all three lineages:
1. frozen v4.2 control;
2. direction-aware gate;
3. brake-tail loss;
4. combined.

The new development cohort is fixed at seeds 66000–66026: 15 capability scenarios and 12 interaction scenarios. The exact registered scenario maps, traffic densities, target speeds and horizons are retained. Every arm uses the same 27 seeds. Runtime SafetySupervisor and RouteAssist remain disabled.

Report all paired transitions, collisions, off-road, timeouts, route completion, speed, lane error, jerk, stall, two-way lineage/scenario bootstrap intervals and exact checkpoint hashes. The provisional gate requires fewer interaction catastrophic failures, no increase in capability catastrophic failures, and no more than 5% degradation in route completion or speed or 5% worsening in jerk/lane error. A passing development gate does not authorize promotion or final evaluation.

The previous failure seeds remain diagnostic traces only. Final reserve 65000–65599 remains sealed.

## Status

- Candidate architecture and loader: implemented.
- Frozen v4.2 no-op initialization: tested.
- Nine matched candidate training jobs: completed and aggregated.
- Paired raw MetaDrive evaluation: all 24 jobs succeeded in run 46259834794, 324 episodes, 149,993 world steps. The original aggregate failed because it incorrectly expected `promoted:false` at the top level of the training receipt (`promotion:"none"` is the actual immutable schema). Re-aggregate the original byte-pinned archives only; no rerun.
- Model promotion: none.

## Observed results and claim boundary (2026-11-29)

Exact source run [46259834794](https://github.com/clonetimer/autodrive/actions/runs/46259834794); training run 46258361492. All 24 original evaluation ZIP bytes, the suite manifests, stage requests, raw episode/step/trace rosters and matched frozen anchors were independently inspected. Raw results:

| Arm | Capability successes | Interaction successes | Interaction collision | Offroad | Timeout | Catastrophic |
|---|---:|---:|---:|---:|---:|---:|
| Frozen v4.2 | 45/45 | 30/36 | 2 | 1 | 3 | 3 |
| Direction only | 45/45 | 30/36 | 2 | 1 | 3 | 3 |
| Brake-tail | 45/45 | 31/36 | 1 | 1 | 3 | 2 |
| Combined | 45/45 | 31/36 | 1 | 1 | 3 | 2 |

Brake-tail resolves 101 / ramp_merge_stress / 66016; combined resolves 303 / the same seed. Neither introduces a new catastrophic outcome. All arms time out on intersection_stress 66021 in every lineage, and all leave the road in 303 / 66023. The 66021 terminal tails of 101 and 303 show negligible GPL correction with negative base throttle and no front/rear risk, consistent with an upstream progress/stall hypothesis rather than a proved GPL defect; 202 reaches 89.4% route completion before timeout. Do not relabel all timeouts as the same failure mechanism.

The point-estimate provisional gates favor the two brake-tail arms, but each adds only one success (+2.78 pp); the two-way paired bootstrap interval includes zero. The experiment is exploratory. In addition, all three variants were fine-tuned from the frozen v4.2 checkpoint, whereas the frozen control received no extra updates. The shared v4.3 fitting objective also uses a gated-imitation coefficient of 1.0 rather than the original v4.2 trainer's 0.25. Thus an equal-continuation control is necessary to isolate the treatment-specific effect. Do not claim the new loss or features caused the observed gain; do not promote a v4.3 arm. Next: train just three no-direction/no-brake-tail continuation controls using the exact shared v4.3 training schedule and data, then compare on the already consumed 27 P3 development seeds. No rerunning the nine candidates or opening a new cohort. Separately, inspect intersection progress and lateral-teacher disagreement before designing a further candidate.

Final reserve 65000–65599 remains sealed.
