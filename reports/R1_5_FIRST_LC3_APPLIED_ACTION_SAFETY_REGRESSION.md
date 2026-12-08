# R1.5 first applied LC-3 maneuver: closed-loop safety regression

Evidence: P2 workflow 48093617736, real-http job 147573902243, artifact 16183835301, ZIP SHA-256 9185548986b0e9e871657a2e2ec338adfb40e79fae602a52c988a0299f225bbd.

## Fixed paired matrix outcome
- ramp_merge / 58000: no LC-2 maneuver, no LC-3 applied steps, no collision/off-road.
- dense_progress / 58001: baseline 300 steps, 33 LC-2 left recommendations, no collision/off-road; LC-3 enabled 144 steps, 6 applied LC-3 steering steps, 7 frames in change_left, no collision but 1 off-road terminal. Baseline and enabled had identical initial ego state.
- intersection_yield / 58002: no LC-2 maneuver, no LC-3 applied steps, no collision/off-road.

Total applied LC-3 steps: 6. The first real pre-step actuator handoff has been demonstrated, but it resulted in an observed safety regression (off-road) and no completed lane change. The P2 workflow was green because the smoke checked only for >0 applied steps and action provenance, not paired safety non-regression. **That green CI was an integration pass, not a performance or release pass.**

## Engineering correction
The paired smoke now archives all applied-action frames with original model action, actual applied action, LC-3 state, target/origin lane, ego, lane index/offset, road offset and tracking error. It also retains the terminal frame. It fails the CI when enabled LC-3 has more collision or off-road events than its same-seed disabled baseline, after writing the complete receipt. This is a stronger acceptance gate, not a change to LC-2 thresholds, LC-3 gains, steering bound, seed, or frozen model.

## Next physical diagnosis
Inspect the first applied step and each of the subsequent five steps to identify whether (a) the target lane was outside route bounds, (b) lateral error and steering sign were consistent, (c) the controller saturated at its existing bound, (d) a target gap screen failed after initiation, (e) the vehicle exited the road after a transition back to keep/model control, or (f) a geometry/reference-lane transition invalidated tracking. These are hypotheses, not established root causes.

Do not tune gains or claim autonomous lane-change success until the per-frame traces identify the failure mechanism. R1 v4.2 and SOTA-R1 remain frozen; no release.
