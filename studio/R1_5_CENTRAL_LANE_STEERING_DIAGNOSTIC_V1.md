# R1.5 central-lane steering response diagnostic v1

Classification: exploratory actuator-response isolation; not LC-3 performance acceptance and not formal SOTA-R1.

## Evidence motivating this protocol
Straight-road diagnostic v1 (MetaDrive 0.4.3, map SSSSSSSS, seed 59103) recorded all six probes starting at route lane index 0 of 3, with left adjacent lane absent and right lane index 1. Thus the prior left/right asymmetry was confounded by a boundary-lane spawn. Its original results remain unchanged.

## Fixed central-lane protocol
- MetaDrive 0.4.3 and verified assets SHA-256 `4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9`.
- Map: `SSSSSSSS`; seed 59103.
- Explicit `agent_configs.default_agent.spawn_lane_index=(FirstPGBlock.NODE_1, FirstPGBlock.NODE_2, 1)`.
- `random_spawn_lane_index=False`.
- Runtime must report exactly three navigation reference lanes, ego route lane index 1, left adjacent index 0 and right adjacent index 2; otherwise fail before collecting response data.
- Traffic density 0, 8 neutral warmup steps, longitudinal input +0.2.
- Six fresh-reset probes in fixed order: +0.08, -0.08, +0.16, -0.16, +0.24, -0.24.
- 48 nominal samples per probe, preserving early termination and all traces.
- Record lane-local lateral displacement, lane-relative heading, speed, longitudinal progress, lane identity, collision and off-road.

Only the spawn lane is changed relative to straight-road v1; seed, map, actions, warmup, step count, runtime and assets remain fixed. This is a separately versioned diagnostic. It is not used to retroactively reinterpret v1.

## Interpretation
With the ego in the middle of three lanes, both lateral directions have road space. A symmetric response here can attribute much of v1's asymmetry to boundary conditions. Persistent asymmetry would justify further actuator/coordinate-frame investigation. Neither result demonstrates closed-loop lane change.

LC-3 remains disconnected from pre-step worker. No gain tuning, acceptance threshold changes, SOTA-R1 or R1 v4.2 changes, reserved-domain access or release.
