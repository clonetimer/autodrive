# SOTA-R1/02 — isolate expert resources and imitation design

SOTA-R1/01 run 46155325256 passed all twelve arms, 288000 actual new
training steps and 324 evaluation rollouts. Artifact 15267707815:
ZIP SHA-256 4c900ed03fb05ef65b15bb02bdbf747a4148a22a649f5a6b239b26e31f8bd5de;
matrix JSON ce9d1689636d45c6c2fd7f7193a938a60a5094279289152d0a6bb25b0f5285c6.
CRC and digest checked. PR #14 merged main 211e3fd16c2e01e880d018147b208533df7e7a8c.
Raw development standard/interaction successes: PPO 10/45 and 4/36;
SAC 1/45 and 0/36; TD3 1/45 and 1/36; frozen R1 45/45 and 33/36.
SAC's interaction stall fraction .986 and .14m/s speed invalidate a
collision-only safety ranking. R1 had more prior training/expert data.

New arms x lineages 101/202/303:
- BC: 32000 world steps/teacher queries, teacher action executed throughout.
- DAgger: same 32000/32000, aggregate labels at all visited states,
  stochastic teacher/learner action selection (beta 1,.5,.2), inspired by
  Ross et al., AISTATS 2011, https://proceedings.mlr.press/v15/ross11a.html .
  This differs from R1's continuous longitudinal mixing and protected first round.
- archive300: refit a full-action MLP on the exact archived cumulative
  mixed300 trajectory labels, fingerprints and seed-disjoint fit partition
  as the GPL run. 396106 historical collection labels across three lineages;
  no new teacher queries or simulator training. This matches longitudinal
  data exposure, not R1's entire original training history or architecture.

All students use 62D state, full 2D normalized action, 128x128 MLP,
same per-lineage initialization, 40 epochs per cumulative round and fixed
AdamW. The original teacher is the frozen rebuilt base/curve plus stateful
SafetySupervisor on pre-step snapshot, TTC 1.8/risk .68. Privilege is used
only to generate expert labels; no teacher/rule at student inference.
Both online arms use the same 10 interleaved profiles and step counts
(1000,1000,1200 per profile across rounds), disjoint round-specific subsets
of the existing SOTA training pools. Actual visited trajectories may differ.
Archive refit uses only the exact lateral steering and counterfactual
teacher longitudinal labels, not applied/environment action labels.
Historical GPL has temporal scene encoding and a frozen lateral stack;
do not claim isolated proof of gate or residual alone from this refit.

Total planned 192000 new world steps, 192000 new expert queries,
243 additional raw rollouts on the same 27 development scenarios.
Compare to the hash-pinned original matrix; no re-running frozen R1.
Report true training and teacher resources, all failure/success metrics,
stalls, comfort, inference and all three lineages. No formal holdout,
no training on R1 validation/release. Model promotion prohibited.
100k/200k classic extension, PID-Lagrangian, EGPO and CAT remain separate
tasks. No claim of superiority over current SOTA.
