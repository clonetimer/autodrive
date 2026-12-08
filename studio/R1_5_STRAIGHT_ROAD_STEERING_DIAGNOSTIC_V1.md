# R1.5 straight-road steering response diagnostic v1

Classification: exploratory plant-response diagnostic; not LC-3 acceptance and not a formal SOTA-R1 run.

## Purpose
The prior six-probe diagnostic on MetaDrive map S (seed 59102) showed strong directional asymmetry: all positive-steering probes left the road early, while all negative-steering probes completed. Because S is a curved block sequence, that result cannot isolate actuator/coordinate polarity from road curvature and route geometry.

## Fixed straight-road protocol
- MetaDrive 0.4.3; verified asset SHA-256 `4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9`.
- Fixed map sequence: `SSSSSSSS` (eight straight blocks).
- Exploratory seed: 59103.
- Traffic density: 0.
- Warmup: 8 neutral-steering steps with longitudinal input +0.2.
- Six fresh-reset probes in fixed order: +0.08, -0.08, +0.16, -0.16, +0.24, -0.24.
- 48 nominal measurement steps per probe.
- Longitudinal input remains +0.2.
- Preserve complete lane-local lateral displacement and lane-relative heading traces, longitudinal progress, speed, lane identity, termination, collision and off-road status.
- No gain changes, no threshold changes, no probe removal/replacement, no seed selection.

## Interpretation
If positive/negative steering responses become symmetric on the straight map, the earlier S-map asymmetry is likely route-curvature/geometry-dependent and must be handled by target-lane tracking, not a global steering-sign change. If asymmetry persists, inspect vehicle spawn orientation, lane index, actuator convention and coordinate transform. This single straight map still does not establish mirrored-route generalization; that requires a separately specified opposite-direction route/spawn configuration.

LC-3 remains disconnected from the simulator pre-step worker. R1 v4.2 and formal SOTA-R1 remain frozen.
