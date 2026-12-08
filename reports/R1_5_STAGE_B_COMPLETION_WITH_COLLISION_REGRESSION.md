# AutoDrive Studio R1.5 — Stage B target completion vs collision regression

Evidence: P2 run 48114044008, real-http job 147646708623, artifact 16190065686, SHA-256 55db78df028a0411e16ca40fda1ed28a9192b736b1ec16aa29f88c2d68aed667.

## Actual measured result
- Fixed dense_progress / seed 58001: first LC-3 left maneuver begins at step 138.
- At step 172 the connected target-lane continuation is applied: ['>>>','1S0_0_','1'] -> ['1S0_0_','2S0_0_','1']. This eliminates the previous tracking drop.
- At step 181, change_left -> keep with reason target_lane_stable_completion; target lane index 1, lateral error -0.2288 m, heading error -0.03849 rad, within frozen completion tolerances.
- However the LC-3 enabled run has 1 collision vs 0 in its same-seed disabled baseline. The paired safety gate correctly fails. 43 LC-3 steering steps were applied before the run ended at step 208.
- The earlier 300-step, zero-collision result is superseded for this patch and cannot be used to claim safety acceptance.

## Engineering response
- Preserve the successful target-lane continuation and completion evidence, but do not merge or release.
- Add a ±3-frame safety-event neighborhood to the smoke receipt, including ego, nearby traffic, actual action, LC-2 recommendation, LC-3 target/tracking and gap/TTC observations.
- Make the Stage B completion audit run even when the paired smoke fails so completion and safety evidence remain independently visible.
- Determine whether collision occurred during LC-3 steering, after LC-3 returned to model action, or due to a newly emerged adjacent-lane actor. Do not change gap/TTC thresholds or gains until the frame-level cause is established.

## Acceptance status
Target continuity: demonstrated in one fixed scenario. Stable completion: demonstrated once. Safety non-regression: failed. Broader left/right repeatability: not yet demonstrated. Stage B: BLOCKED. PR #75 remains Draft. R1 v4.2 and formal SOTA-R1 unchanged.