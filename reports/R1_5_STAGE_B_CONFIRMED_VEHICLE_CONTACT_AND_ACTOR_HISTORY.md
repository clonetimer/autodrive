# R1.5 Stage B — confirmed vehicle-to-vehicle contact and actor-trace rerun

## Confirmed evidence from P2 run 48229529822
- The run did not produce new behavioral evidence because real-http stopped at a missing import (`diagnose_collision_geometry` was not imported in `scene_record.py`). This is an instrumentation failure, not a new driving outcome.
- The prior valid collision evidence remains P2 run 48118722886 / artifact 16195220397. At collision, MetaDrive native ego flag `crash_vehicle=true`; `crash_object`, `crash_human`, `crash_building` were false.
- MetaDrive also marked traffic actor `8227cbff-8b1e-432f-ba52-aef2a527fec4` with `crash_vehicle=true`. The same actor was the sole oriented-rectangle overlap candidate. This establishes a vehicle-to-vehicle contact and identifies the simulator-reported colliding traffic actor; the oriented-rectangle calculation remains approximate geometry, not the collision authority.
- Collision occurred at step 208, 27 steps after LC-3 stable completion at step 181. LC-3 was already `keep` and `lc3_applied=false`; original model action was sent to MetaDrive.

## Forensic instrumentation correction
- Fixed missing `diagnose_collision_geometry` import at commit `57190d8`.
- Added per-frame native traffic lane mapping (`vehicle_id` → native lane ID) at commit `6e68dd9`.
- Extended collision actor history across every frame of the episode, retaining position, yaw, speed, native lane ID, ego state, LC-3 state, applied/model action and crash flag for the exact simulator-identified actor at commit `82b2975`.
- Collision safety-event windows widened to ±10 frames.

## New validation
Current P2 run: 48230469603. Windows and Ubuntu contracts passed; real MetaDrive job 148052836580 is running after model extraction, proceeding to runtime install and fixed paired matrix. Adapter contract passed; calibration prerequisite queued. No new behavioral verdict yet.

## Next decision
Use actor's lane and trajectory before/after step 181 to determine whether (a) it was already in the target lane and was missed by lane-local gap association, (b) it cut into the ego lane after the maneuver, or (c) the post-completion model action steered/accelerated into an occupied region. Then implement only the matching safety correction. Do not lower existing Gap/TTC thresholds or change seeds. Stage B remains blocked; PR #75 remains Draft; no release.