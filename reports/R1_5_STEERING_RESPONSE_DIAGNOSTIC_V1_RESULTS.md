# R1.5 steering-response diagnostic v1 — measured results

Run: 47997634934  
Artifact: 16140545421  
Artifact ZIP SHA-256: `74e983bdb59828575de20c6623a5053a34141941c0486889db489ec674d948fd`  
Simulator: MetaDrive 0.4.3, verified matching assets  
Exploratory seed: 59102  
Map S, traffic density 0, 8 neutral warmup steps, longitudinal action +0.2, 48-step nominal observation window.

## Measurements

| Steering | Status | Samples | Median lateral displacement (m) | Final displacement (m) | Median speed (m/s) | Final speed (m/s) | Lane-ID transitions | Off-road |
|---:|---|---:|---:|---:|---:|---:|---:|---|
| +0.08 | episode ended early | 37 | -0.099467 | -0.540268 | 1.614671 | 2.690971 | 1 | yes |
| -0.08 | measured | 48 | +0.180319 | +1.176300 | 1.943600 | 3.348281 | 1 | no |
| +0.16 | episode ended early | 27 | -0.104800 | -0.456655 | 1.311345 | 2.086356 | 0 | yes |
| -0.16 | measured | 48 | +0.358555 | +2.309300 | 1.937390 | 3.335096 | 2 | no |
| +0.24 | episode ended early | 23 | -0.116475 | -0.456843 | 1.185107 | 1.837185 | 0 | yes |
| -0.24 | measured | 48 | +0.532460 | +3.355685 | 1.925973 | 3.309964 | 2 | no |

All six raw per-step traces are preserved in the Actions artifact. No probe was dropped or replaced.

## Findings

1. The response is strongly asymmetric under the current fixed test setup. All three positive steering probes leave the road and terminate early (at steps 37, 27 and 23); all three negative steering probes complete the 48-step window without collision or off-road termination.
2. Increasing the magnitude from 0.08 to 0.24 increases the observed negative-steering lateral displacement. Positive-steering probes do not show a comparable safe response because they terminate early.
3. This is not a controller-performance result and not a lane-change completion test. The constant-input probes only characterize the plant response under one exploratory seed and one map/configuration.
4. The asymmetry is a strong diagnostic signal, but the data alone do not identify whether the cause is the lane-coordinate convention, map orientation, vehicle heading, steering sign mapping between the candidate and MetaDrive action, or the controller's target-error definition. Do not infer a global steering correction from this single map/seed.
5. The V2 calibration pass (run 47997007271, seed 59101) established a sign mapping for its paired probe configuration only. It does not override the asymmetric response evidence on seed 59102.

## Engineering action

The initial workflow validator incorrectly required every probe to produce all 48 samples even though the diagnostic intentionally records early termination. The raw artifact contains valid, explicitly marked early-termination outcomes. CI validation has been corrected to accept either a complete 48-step trace or a physically terminated shorter trace, and to require that early termination be accompanied by a recorded collision/off-road event. This corrects an acceptance-script defect; it does not convert early termination into a pass.

## Next diagnostic

Before changing LC-3 gains or connecting its candidate to the worker:
- inspect the recorded map heading and lane-local coordinate orientation for each probe;
- independently derive the desired lateral correction sign from the measured target-lane error convention;
- add a mirrored route-orientation probe as a separately frozen exploratory diagnostic, with the same action magnitudes and no seed selection;
- verify that steering sign maps desired lateral correction to vehicle displacement consistently across route orientations;
- keep LC-3 disabled until this cross-orientation check and pre-step action provenance tests pass.

No gains, steering thresholds, seed, formal SOTA protocol, R1 v4.2 weights, or reserved-domain data were changed.
