# R1.5 Stage B — collision actor trajectory indicates adjacent-lane lateral encroachment

## Confirmed collision evidence
From P2 run 48230563935 / artifact 16250006921: MetaDrive native ego and traffic flags both report `crash_vehicle=true`; no object/human/building crash flags. The simulator-identified actor is `0ce9ccb9-947e-4ecb-abf0-db54ce2c511b`.

## Actor trajectory around the collision
The actor remains assigned to native lane ordinal 0 while ego has completed into lane ordinal 1. The actor's recorded trajectory shows:
- step 175: x=112.690 m, y=6.186 m, yaw=+0.150 rad, speed=0.807 m/s;
- step 180: x=113.090 m, y=6.244 m, yaw=+0.148 rad, speed=0.811 m/s;
- step 200: x=113.339 m, y=6.183 m, yaw=+0.083 rad, speed=0.851 m/s;
- step 205: x=113.884 m, y=5.954 m, yaw=-0.087 rad, speed=1.588 m/s;
- step 208: x=114.371 m, y=5.760 m, yaw=-0.191 rad, speed=2.010 m/s; collision flag true.

The actor's native lane ordinal remains 0, but its yaw and lateral position change toward ego's lane-1 corridor. At the collision frame the approximate ego-frame center separation is longitudinal 0.80 m and lateral 2.10 m; rotated vehicle footprints overlap. This is consistent with a dynamic lateral encroachment from the adjacent lane, not a clean lane-ID transition. The exact contact is confirmed by MetaDrive flags; the geometric overlap remains approximate.

## Current diagnosis
The collision is post-completion (step 208, 27 steps after LC-3 stable completion at step 181), while LC-3 is `keep` and the original model action is active. The target-lane continuity fix worked; the remaining safety issue is detecting a vehicle that remains assigned to the adjacent lane but physically sweeps into the ego corridor after completion. Existing lane-ID-only occupancy checks are insufficient for this dynamic interaction.

## Engineering action submitted
Added `DynamicCutInMonitor` as a shadow-only diagnostic. It tracks each actor's ego-relative longitudinal/lateral displacement across consecutive frames, calculates lateral/longitudinal closing rates and time-to-overlap estimates, and marks adjacent lane ordinal actors. It does not change actions, thresholds, gains, or model weights. Each frame and paired smoke receipt now retain the monitor trace. Added tests for lateral+longitudinal closing and episode reset.

Current P2 run 48238650342: Windows/Ubuntu contracts passed; real MetaDrive job 148080088014 is running. LC-3 adapter contract passed; steering calibration is running. The run will determine whether the adjacent actor's lateral/longitudinal overlap estimates become critical before the collision. No safety supervisor intervention has been added yet; first establish the measured warning horizon and avoid speculative braking logic.

Stage B remains blocked until the fixed paired matrix shows no collision regression. PR #75 remains Draft. R1 v4.2 and formal SOTA-R1 remain frozen.