# R1 P2: controlled failure attribution replay

## Purpose
The archived mixed-60/mixed-300 audit (PR #29, run 46246188786) found repeated intersection off-road failures. The lateral adapter's signed correction is strongly negative in the terminal window while the requested navigation command is left; the GPL longitudinal gate/correction is often near zero. This is a hypothesis, not a causal conclusion.

## Prespecified paired diagnostic
Three frozen policy stacks are evaluated on the same already-consumed seeds:
1. `base_only`: PPO base policy.
2. `base_curve`: the same PPO base plus the frozen curve/lateral adapter.
3. `r1_full`: the same base and curve adapter plus the frozen GPL longitudinal residual.

Three lineages (101/202/303). The three model stacks are loaded from the frozen mixed300 model archives in run 46147803653 (only the three checkpoint files are used; validation outcomes are not read). Each arm/lineage receives the 12 already-consumed R1 scale interaction seeds 57050–57061 plus the two previously consumed SOTA R1 failures: bottleneck_stress 64019 and intersection_stress 64021. Total 14 episodes per lineage/arm, 42 episodes per arm across all lineages, 126 episodes across all nine lineage/arm jobs. No new seed is generated. The 64019/64021 scenarios are registered SOTA development cases; they are not final holdout cases.

All evaluations use real MetaDrive 0.4.3, state-v4 62D observations, the same stage map/density/speed/horizon, no dataset replay, no runtime RouteAssist, and no SafetySupervisor. No model is trained or updated. The script verifies the exact frozen checkpoint hashes and records per-stage evaluation/failure-trace hashes.

## Interpretation
- If base-only already fails, the PPO base is insufficient on that case.
- If base-only succeeds but base+curve fails, the curve adapter is implicated.
- If base+curve succeeds but full R1 fails, the GPL longitudinal adapter is implicated.
- Mixed outcomes require inspection of paired traces and state divergence; they do not establish a single causal mechanism.

The model source is the frozen mixed300 archive from run 46147803653; only base.pt, curve.pt and longitudinal.pt are loaded. The evaluation result files in that archive are not read. The experiment is a development-only ablation, not a final performance claim. It does not access R1 validation/release, the reserved 600-scene final set, or perform training/model promotion. The result decides whether the next R1 improvement should target the lateral curve adapter, the base policy, or GPL longitudinal residual. Do not add another generic architecture before this attribution evidence is available.
