# Stage B hazard response experiment

Evidence: Issue #74, run 48290906931, dense_progress/58001 warning step 183 and crash flag 208. Same-step actor attribution is not proof of contact pair. Verify corrected audit at b6c0fbb before actuator experiment.

## Candidate
Keep LC-3 lateral tracking unchanged. Add separate opt-in longitudinal hazard supervisor that remains active after maneuver completion. Compare disabled, warning-only, and bounded longitudinal response on identical exploratory seeds 58000–58002. Use native relative position/velocity and predicted swept overlap; reject invalid observations without applying candidate action. Calibrate normalized pedal against measured acceleration in isolated MetaDrive smoke; do not equate pedal to m/s². Apply rate-limited deceleration only when predicted conflict warrants it; release with hysteresis. Record original and applied actions, hazard actor, prediction, intervention duration, minimum gap, collision, offroad, progress, speed and jerk. Check rear conflict before stronger braking. No safety guarantee.

## Literature anchors
- Kesting et al., MOBIL, https://doi.org/10.3141/1999-10 (interaction-aware lane change).
- Werling et al., Optimal trajectories for time-critical street scenarios using discretized terminal manifolds, https://doi.org/10.1177/0278364911423042 (trajectory planning).
- Ames et al., Control Barrier Function Based Quadratic Programs for Safety Critical Systems, https://doi.org/10.1109/TAC.2016.2638961 (constraint-based supervision; not a claim of implemented CBF).

## Gate
First verify corrected actor attribution CI; then calibrate response, run paired exploratory ablation, retain all failures. Require no paired safety regression, no loss of existing stable completion, and report progress/comfort to reject stop-only solutions. Do not tune on formal SOTA or frozen R1 domains. No main merge or release until physical gate passes. MPC is deferred unless tracking evidence indicates need. This document is a proposal, not an executed control experiment.
