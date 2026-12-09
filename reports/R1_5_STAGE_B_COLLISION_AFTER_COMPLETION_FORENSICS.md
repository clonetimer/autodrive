# R1.5 Stage B — collision occurs after maneuver completion

Source: P2 run 48118722886, real-http job 147663360282, artifact 16195220397, SHA-256 `95ba8c59785b925bbae509a6e10ebd4d068769976247c32c84a928e5b205a3ff`.

## Event chronology
- Step 138: LC-3 starts change_left.
- Step 172: active target lane is continued across connected road segment.
- Step 181: LC-3 transitions change_left -> keep with `target_lane_stable_completion`.
- Steps 205, 206, 207: LC-3 remains keep; no LC-3 action is applied; original model action is sent unchanged.
- Step 208: collision=true, out_of_road=false; LC-3 remains keep and original model action is sent unchanged.

Therefore the recorded collision is 27 simulation steps after stable lane-change completion, not during the LC-3 steering intervention. This does not absolve the enabled run: the paired episode still has one collision vs zero in the disabled baseline. It identifies the next fault boundary as post-completion traffic interaction/model handoff.

## Strongest geometric overlap candidate at step 208
Ego: x=113.53835 m, y=3.67218 m, yaw=-0.01323 rad, speed=5.54578 m/s, length=4.515 m, width=1.852 m.

Traffic vehicle `519bd6ce-a5e0-46fc-b139-90cee1814d31`: x=114.37057 m, y=5.75963 m, yaw=-0.19145 rad, speed=2.00991 m/s, length=4.6 m, width=1.85 m.

Approximate ego-frame center separation: longitudinal ~0.80 m, lateral ~2.10 m. With the traffic vehicle's yaw projected into the ego frame, its effective lateral half-extent plus ego half-width can exceed the lateral center separation. This is the strongest oriented-rectangle overlap candidate in the recorded traffic roster, but not an authoritative contact partner. MetaDrive's collision callback distinguishes vehicle/object/human/building categories on the native ego flags; current snapshots do not identify the exact partner.

## New instrumentation
- `diagnose_collision_geometry()` calculates approximate oriented-rectangle separations and overlap candidates for every frame.
- SceneRecorder records native collision categories: crash_vehicle, crash_object, crash_human, crash_building, and any traffic vehicle crash flags.
- The paired smoke's ±3-frame safety-event trace includes these fields.
- Added geometry unit tests.

Next acceptance: rerun the same fixed three-scene paired matrix; determine whether native MetaDrive marks vehicle-vs-vehicle contact and whether the candidate actor overlaps at the collision frame. Only then change post-completion stabilization or dynamic hazard handling. No gain, gap/TTC threshold, seed or formal SOTA protocol changed. Stage B remains blocked.