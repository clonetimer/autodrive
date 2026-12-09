# AutoDrive R1.5 · Stage B paired cut-in shadow evidence (2026-12-09)

Source: GitHub Actions P2 run 48265836603, real-http job 148171128101, head c4a254bb6c7774cb889f4ce992e0b95ad7f0db87. Exploratory-only; not release acceptance.

## Fixed paired matrix

| Scenario | Seed | Baseline warned actors / actor-frames / first step | LC-3 warned actors / actor-frames / first step |
| --- | --- | --- | --- |
| ramp_merge | 58000 | 0 / 0 / none | 0 / 0 / none |
| dense_progress | 58001 | 1 / 5 / 217 | 1 / 19 / 183 |
| intersection_yield | 58002 | 1 / 3 / 114 | 1 / 3 / 114 |

Predicate: finite nonnegative projected lateral AND longitudinal time-to-overlap <=2.0 seconds. This is a *candidate research screen*, not a safety limit. Counts are warned actor identities and actor-frames, not true positives/false positives. Actor IDs may not be stable across paired worlds.

## Safety outcome

P2 Stage B physical audit: attempted=1, stable_completions=1, tracking_drops=0, safety_regression=true. The LC-3 dense_progress/58001 episode completes its left lane change at step 181 but has a vehicle contact at step 208, while the baseline does not. LC-3's earliest candidate warning step 183 is 25 simulation steps (2.5 s at 0.1 s/step) before contact; this is observational lead time, not demonstrated avoidance. Baseline's step-217 warning occurs on a different trajectory and must not be treated as a matched collision warning.

## Next gates

1. Link each warning to simulator-native contact actor identity and collision step in the *same episode*. For collision-free episodes, retain warnings as unlabelled candidate alarms until a formally defined event window/ground truth is available.
2. Quantify warning stability, false-alarm proxy, and whether warning arrives early enough for an isolated, explicitly opt-in control candidate. Avoid interpreting the 2.0 s candidate as calibrated.
3. Do not change R1 v4.2 weights, formal SOTA seeds/protocol, LC-2 screening thresholds or existing LC-3 gains. Do not merge PR #75 or publish a stable release while safety regression remains.
