# Stage B first online hazard paired result

Source: PR #75 head 6d4ec4c, P2 run 48504097056, real-http job 149005589794. Windows and Ubuntu contracts passed. Overall real-http failed because the existing smoke gate includes the LC-3-only negative control; no gate pass is claimed.

| Scene/seed | R1 collision frames / steps | LC3 collision frames / steps | LC3+hazard collision frames / steps | hazard applied steps |
|---|---|---|---|---|
| ramp_merge/58000 | 0/300 | 0/300 | 0/300 | 0 |
| dense_progress/58001 | 0/300 | 1/208 | 0/300 | 43 |
| intersection_yield/58002 | 0/300 | 0/300 | 0/300 | 10 |

All nine arms recorded zero off-road frames. Dense hazard arm logged 43 LC3 applied steps and target_lane_stable_completion. Total hazard intervention steps 53. This is exploratory evidence, not generalized safety or route completion. No comfort, progress, right-change or return acceptance claim. Next: audit candidate separately against baseline while retaining LC3-only negative control and unchanged legacy gate; measure progress, speed, jerk, completion and intervention timing. No model or threshold changes, no main merge or release.
