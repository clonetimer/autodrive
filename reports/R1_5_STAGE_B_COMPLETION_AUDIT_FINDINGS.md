# AutoDrive Studio R1.5 — Stage B completion audit, first physical evidence

Source: P2 run 48105296181, artifact 16188896388, SHA-256 eccf757aa543524c30678de692542a81461b2759f8f592117fcf58447c49bfc2. This report analyzes the actual per-frame scene_record.json, not only summary counts.

## Measured dense_progress / seed 58001
- 300/300 frames with LC-3 enabled; 109 applied steering frames; no collision/off-road. Disabled baseline also 300/300, no collision/off-road.
- Step 138: keep → change_left (target native lane ['>>>','1S0_0_','1']).
- Step 148: ego lane changes from native lane index 2 to index 1. This is physical entry into the selected lane, not stable maneuver completion.
- Steps 165–171: ego remains in target lane, but lateral error is approximately -0.41 to -0.38 m, outside the frozen ±0.35 m completion tolerance; stable_frames remains 0.
- Step 172: road-segment boundary changes the native lane identifier from ['>>>','1S0_0_','1'] to ['1S0_0_','2S0_0_','1']. The original target lane identifier is no longer present in the current reference roster; LC-3 emits change_left → keep with reason target_lane_no_longer_available. This is a tracking-continuity drop, not a verified completed maneuver.
- Step 173: a new LC-2 recommendation starts change_right to native lane index 2 on the next segment.
- Step 224: change_right → return on maneuver_timeout; the rightward maneuver never reached the target lane.
- Step 248: return → keep with returned_to_origin_lane after eight stable frames. This is a measured successful return, not a completed rightward lane change.
- There are zero target_lane_stable_completion transitions in the full fixed matrix.

## Stage B disposition
The first fixed paired matrix passes safety non-regression but FAILS Stage B physical completion. Counting state changes or applied steps as successful lane changes would be incorrect. The principal diagnosed continuity problem is the raw road-segment lane-ID change at step 172, which invalidates the active target despite preserved lane ordinal and geometric continuity. An additional issue is that the lateral completion tolerance was not met before that boundary. Both require further tests; do not relax completion tolerance or change controller gains to manufacture success.

## Engineering actions
- Add explicit per-frame LC-3 transition receipt to paired smoke results, preserving step, reason, target and observed native lane.
- Add a separate Stage B completion audit that requires at least one stable target-lane completion, zero target tracking drops and no paired collision/off-road regression. It writes its report before failing.
- Add Stage B audit to P2 CI and preserve the audit artifact on failure.

Next technical priority: preserve target-lane tracking across connected road segments using validated route topology (not blind lane-number matching); then verify actual stable completion and re-run the exact same paired seed. Keep R1 v4.2/SOTA-R1 frozen and PR #75 draft.