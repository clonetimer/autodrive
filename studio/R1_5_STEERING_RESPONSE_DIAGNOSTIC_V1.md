# R1.5 steering response diagnostic v1

Classification: exploratory actuator-response characterization; not a lane-change acceptance test.

## Calibration prerequisite
Steering sign was measured on MetaDrive 0.4.3 using protocol v2:
- run 47997007271, artifact 16140070343;
- fixed exploratory seed 59101;
- paired +/-0.08 steering, 48 samples each;
- medians -0.1873100996 m and +0.1873404980 m;
- ratio 1.0001623; inferred steering_sign=+1.
This establishes the sign mapping for the tested build/configuration only.

## Fixed response diagnostic
- Simulator/assets: MetaDrive 0.4.3, verified asset SHA-256 4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9.
- Seed: 59102 (separate exploratory namespace; not a formal SOTA seed).
- Map S, traffic density 0, warmup 8 steps, longitudinal input +0.2.
- Six fresh-reset probes in fixed order: +0.08, -0.08, +0.16, -0.16, +0.24, -0.24.
- 48 measurement steps per probe.
- Each step records displacement in the original lane-local coordinate frame, longitudinal progress, speed, heading, current lane identity, termination, collision and off-road flags.
- Lane identity changes are recorded, not treated as a coordinate-frame switch; the original lane-local reference frame is retained for the complete trace.
- Early episode termination is preserved as a diagnostic outcome; it is not silently discarded or replaced with a new seed.

## Interpretation
The matrix characterizes steering authority, sign symmetry, saturation/nonlinearity and gross vehicle response. It does not tune LC-3 gains, change thresholds, select a favorable seed, or demonstrate a completed lane change. Any gain tuning must be a separately versioned experiment with an explicit training/development split and paired baseline. All failures remain in the record.

Next: inspect response traces; then test LC-3 candidate generation offline against measured target-lane tracking errors before wiring any candidate to the isolated worker. Keep R1 v4.2 and formal SOTA-R1 frozen.
