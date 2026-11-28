# SOTA-R1/04 — EGPO-style risk-triggered takeover adaptation

## Official-source compatibility audit
Official project: https://github.com/decisionforce/EGPO (MIT),
Peng et al., CoRL 2021, Safe Driving via Expert Guided Policy Optimization.
The repository's setup.py pins Python 3.7-era TensorFlow 2.3.1 / TFP
0.11.1, MetaDrive 0.2.3, Gym 0.19.0 and Ray/RLlib 1.0.0. Its ExpertGuidedEnv
subclasses the old SafeMetaDriveEnv. expert.npz is a TensorFlow Gaussian
policy over the old ExpertObservation contract (vehicle state + LiDAR rays
and surrounding-object features), not our 62D state-v4. Direct installation,
checkpoint loading and claiming an exact reproduction on MetaDrive 0.4.3
would be invalid.

Verified original core mechanisms in egpo_utils/egpo/egpo.py,
egpo_utils/expert_guided_env.py and egpo_utils/sac_pid/sac_pid_policy.py:
- Gaussian expert action likelihood and free_level trigger expert takeover.
- EGPO charges one unit at each contiguous takeover start; the reference training configuration uses an episode takeover-cost limit of 2.
- Log takeover flag, takeover cost and native driving cost separately.
- By default retain takeover transitions (takeover_data_discard=False).
- Conservative reward-Q regularizer on takeover states:
  -alpha * takeover * (Q(s, expert_action) - Q(s, learner_proposal)).
- Twin reward Q, twin cost Q and SAC-PID actor objective.
- train_egpo.py uses alpha=3, recent_episode_num=5, twin_cost_q=True,
  k_i=.01, k_p=5, k_d=.1, cost_limit=2, 200k training steps.
Original evaluation script disables expert takeover.

## Explicit adaptation (not exact EGPO)
Substitute the incompatible old expert.npz with frozen R1 C0 (base+curve+
longitudinal) and use the existing SafetySupervisor (TTC 1.8s, risk .68)
as a training-only risk-triggered expert. On each actual MetaDrive step:
1. Student proposes full 2D action.
2. A shadow SafetySupervisor evaluates the learner proposal on the current
   simulator snapshot; a separate supervisor filters the frozen teacher action.
3. If the learner proposal would be modified, execute the filtered C0 expert
   action; otherwise execute the learner proposal. Takeover therefore depends
   on learner risk, not on whether the expert itself needs filtering.
4. Store both proposal and executed action, takeover flag, three driving
   costs and a fourth takeover-start cost. Charge one unit when a contiguous
   takeover begins; use the original EGPO episode limit of 2. Retain takeover
   transitions in replay.
5. Add the original EGPO conservative reward-Q term with alpha=3 on takeover
   transitions. Use a four-cost extension of the SOTA-R1/03 SAC-PID learner.
   Neither teacher nor supervisor runs at inference.

This replaces the original probabilistic expert-likelihood trigger with
risk-triggered intervention on the learner's action and extends the original
takeover cost with three driving-safety costs. It remains an adaptation. Therefore report it only as
"EGPO-style adapted", never as exact EGPO reproduction. Teacher and
supervisor are privileged training resources and are counted explicitly.

## Matched comparison
Three independent lineages, 32k actual MetaDrive 0.4.3 world steps each,
same ten profiles, state-v4, 2D actions, reward/cost budgets, SB3 SAC-PID
backbone and 27 already consumed SOTA development scenarios. 32k teacher calls per arm; record takeover steps, takeover starts/cost, expert-filter
interventions, conservative batches and samples, four PID multipliers, critic/actor
updates, replay/checkpoint hashes.
No teacher, supervisor or takeover at evaluation. Compare with SOTA-R1/03
SAC-PID and SOTA-R1/01 SAC/R1; no final domain or R1 holdout access.
No performance claim until complete.

## Execution repair — 2026-11-29
Run 46164412914 passed the two OS unit jobs and all three simulator doctor
smokes (40 steps each), but each EGPO smoke failed during teacher loading:
the workflow staged mixed300 (v4.2 gated adapter), while the predeclared
C0 teacher requires the R1 temporal-authority format. The earlier shared
verify_r1 helper validated mixed300 rather than C0. Correct the artifact
selector and use an explicit lineage-specific C0 triple-hash check in both
smoke and formal training; aggregate checks the teacher hash again. Do not
change the checkpoint format, loader checks, or experiment budgets. The
failed run is retained; no EGPO formal training or development results
were produced. Only archived model files are used, not validation episodes.
Note that BC/DAgger use the base+curve teacher plus supervisor, whereas this
EGPO adaptation uses C0 (including its longitudinal adapter) plus supervisor;
these expert resources are not identical despite matched call counts.


## Trigger and takeover-cost correction — 2026-11-29
The first formal run 46166842436 was started with an incorrect trigger: it
applied the supervisor to the expert action and used that decision to
determine takeover. This can miss unsafe learner proposals whenever the
expert action is already safe. Preserve its artifacts as an invalid
trigger-logic pilot; do not use it as an EGPO performance result. The corrected
implementation uses a shadow supervisor on the learner proposal, a separate
supervisor to filter the C0 expert action, and a fourth cost channel charging
one unit per contiguous takeover start (original EGPO episode cost_limit=2).
A new three-seed run is required after corrected Windows/Ubuntu tests pass.
The earlier run is not pooled.


## SOTA split manifest correction
The repository source of truth in `src/scenarios/generator.py` defines
`sota_dev=(64000,64399)` and `sota_final=(65000,65599)`. This PR's
27 development scenarios are only the consumed pilot subset
`64000..64026`; they are not the full development reserve. The final
holdout is the full 600-seed range `65000..65599`, still sealed and
never used for training, tuning, checkpoint selection, or smoke tests.
