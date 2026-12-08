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

## Measured result — run 47997634934

Artifact 16140545421, ZIP SHA-256 `74e983bdb59828575de20c6623a5053a34141941c0486889db489ec674d948fd`.

| Steering | Outcome | Samples | Median lateral displacement (m) | Final displacement (m) | Median speed (m/s) | Final speed (m/s) | Lane-ID changes | Off-road |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| +0.08 | early termination | 37 | -0.099467 | -0.540268 | 1.614671 | 2.690971 | 1 | yes |
| -0.08 | complete | 48 | +0.180319 | +1.176300 | 1.943600 | 3.348281 | 1 | no |
| +0.16 | early termination | 27 | -0.104800 | -0.456655 | 1.311345 | 2.086356 | 0 | yes |
| -0.16 | complete | 48 | +0.358555 | +2.309300 | 1.937390 | 3.335096 | 2 | no |
| +0.24 | early termination | 23 | -0.116475 | -0.456843 | 1.185107 | 1.837185 | 0 | yes |
| -0.24 | complete | 48 | +0.532460 | +3.355685 | 1.925973 | 3.309964 | 2 | no |

All raw per-step traces remain in the Actions artifact. The three positive-steering probes each left the road and terminated early; all three negative-steering probes completed 48 steps without collision/off-road. This is a marked directional asymmetry in this fixed exploratory map/seed/configuration. It is not a lane-change success result and must not be generalized to all routes or orientations.

## CI validation correction

The initial response-matrix validator incorrectly required all six probes to complete 48 steps. That contradicted the diagnostic's explicit design to preserve early physical termination. The validator now accepts either:
- a complete 48-step trace; or
- a shorter trace whose termination step is recorded and accompanied by collision/off-road evidence.

It still rejects empty/incomplete traces and does not relabel early termination as a pass. The first run's validator failure remains in Actions history; artifact data is retained unchanged. A new run (47999410625) is re-executing the same fixed diagnostic under the corrected validator.

## Diagnostic conclusion and next work

The principal signal is not merely insufficient steering magnitude: positive and negative commands have sharply different outcomes. Before connecting LC-3 to the worker or changing gains, investigate the mapping between:
1. MetaDrive world heading and lane-local lateral coordinate;
2. target-lane tracking error sign produced by `lane_tracking_error`;
3. LC-3 raw control expression `lateral_kp * lateral_error + heading_kp * heading_error`;
4. adapter mapping `candidate * steering_sign`.

The V2 calibration's `steering_sign=+1` only maps the paired calibration response under that exact measurement convention; it does not prove that the LC-3 candidate error convention is compatible. Add an explicit sign-convention contract test using measured synthetic left/right target offsets and an isolated vehicle response, then verify on a mirrored route orientation before worker integration. Keep the controller gains and acceptance thresholds unchanged until this sign audit is complete.
