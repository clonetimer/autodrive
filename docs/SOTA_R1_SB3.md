# SOTA-R1/01 — reproducible continuous-control baselines

Issue #13; R1 research closed (see R1_CLOSEOUT_RECEIPT.md).
PPO, SAC, TD3 are classical reference algorithms, not a claim of current
world-leading methods. Use upstream stable-baselines3==2.7.1 (CPU),
documented at https://stable-baselines3.readthedocs.io/en/v2.7.1/.
No R1 residual policy is substituted for full PPO. Nine scratch-training
arms: 3 algorithms x independent initialization seeds 101/202/303.
Same state-v4 62D, [-1,1]^2, MetaDrive 0.4.3, dt=.1/substeps=5,
10 interleaved standard/stress profiles, 3,200 world steps/profile.
Exact budget 32,000 steps/model, 288,000 total new training steps.
Shared fixed reward/cost and 128x128 MLP; algorithm-specific settings
are frozen in protocol(). No hyperparameter search on development results.

Each profile is isolated in a new process. Checkpoint model/optimizer and
SB3 cumulative timesteps; restore verified replay buffer for SAC/TD3.
Reseed per segment; simulator episodes and RNG do not resume bit-for-bit.
Budget-boundary partial episodes are explicitly truncated, never fabricated
successes. SB3 may reset once after the final step; only actual steps count.
Cycle within the same 100 permitted scenario seeds/profile if needed; actual
visited episodes differ across learning policies and are logged, not equal
scene coverage. No teachers or rule interventions. Earlier replay buffers
are retired after the next hash-verified buffer is saved; final buffer kept.
Audit every segment and actual actor parameter changes. Report SB3 _n_updates
as implementation-specific optimizer update counter, not equal FLOPs.

Three frozen mixed300 R1 lineages are additional reference arms. R1 already
consumed 32,768 PPO steps and additional BC/curve/mixed300 collection
(see historical_exposure in protocol). Do NOT describe this reference as
a matched 32k-from-scratch method. Only the three new classical algorithms
are equal-world-step comparisons. R1 requires hash-verified archived triplets.

Evaluate all 12 arms on exactly 27 new development scenes, 15 capability
and 12 interaction, seeds 64000–64026; 324 rollouts, not 324 independent
scenes. Retain all failures, route, lane, speed, comfort, stall and inference
evidence. Final 315 scenarios (65000–65314) remain unopened, as do historical
R1 validation/release domains. No promotion. The next 100k/200k stages
and additional baselines (full-action BC/DAgger, PID-Lagrangian, EGPO)
require separate implementation and verification. CAT requires licensed
compatible data; no claim of a completed state-of-the-art comparison.
