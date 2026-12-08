# R1.5 steering response diagnostic v2

Classification: exploratory actuator-response characterization; not a lane-change acceptance test.

## Why v2
V1 (run 47997634934) identified a strong directional asymmetry in the fixed S-map exploratory setup: all +steering probes left the road early, while all -steering probes completed. V1 preserved absolute vehicle heading but did not record heading relative to the original lane reference. V2 adds this missing measurement; it does not change the probe matrix or reinterpret v1.

## Fixed protocol
- MetaDrive 0.4.3 with verified asset SHA-256 `4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9`.
- Exploratory seed 59102; map S; traffic density 0.
- Eight neutral warmup steps; longitudinal input +0.2.
- Six fresh-reset probes in fixed order: +0.08, -0.08, +0.16, -0.16, +0.24, -0.24.
- 48 nominal samples per probe; early termination is retained.
- Same original lane-local coordinate frame throughout.
- New in v2: at each sample, record reference-lane heading, wrapped ego-minus-reference-lane heading error, and initial heading error. This distinguishes lateral displacement response from yaw/heading response.

No gains, thresholds, seeds, steering magnitudes or map settings are changed. No probe is discarded or replaced.

## Interpretation
V2 can characterize whether the asymmetric V1 response is associated with lane-relative heading/yaw dynamics, lane transition or off-road termination. It still does not demonstrate LC-3 controller performance or a completed lane change. If the response remains asymmetric, the next experiment must isolate route-orientation/coordinate-frame effects rather than tuning controller gains. R1 v4.2 and formal SOTA-R1 remain frozen.
