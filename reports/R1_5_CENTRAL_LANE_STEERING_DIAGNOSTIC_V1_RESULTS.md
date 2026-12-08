# R1.5 central-lane steering response — measured results and interpretation

Run: 48043885189  
Artifact: 16160131889  
Artifact ZIP SHA-256: `9c38378bb384832532095a0e04dcfe0a57dd76cdf3492f277b3a98a122a7e280`  
MetaDrive 0.4.3; verified assets; map `SSSSSSSS`; exploratory seed 59103; explicit route lane index 1 of 3; both adjacent lanes present; initial lane-local offset 0; zero traffic; 8 neutral warmup steps; longitudinal input +0.2; 48 nominal steps.

| Steering | Samples | Median lateral displacement | Final displacement | Out-of-road | Collision |
|---:|---:|---:|---:|---|---|
| +0.08 | 48/48 | -0.184579 m | -1.209013 m | no | no |
| -0.08 | 48/48 | +0.184596 m | +1.209106 m | no | no |
| +0.16 | 48/48 | -0.367036 m | -2.372824 m | no | no |
| -0.16 | 48/48 | +0.367059 m | +2.372916 m | no | no |
| +0.24 | 47/48 | -0.517811 m | -3.236033 m | yes | no |
| -0.24 | 47/48 | +0.517828 m | +3.236099 m | yes | no |

## Findings
1. Central spawn contract passed for all six probes: route lane count 3, ego index 1, adjacent indices left=0/right=2, initial lateral offset 0.
2. At ±0.08 and ±0.16, responses are nearly mirror-symmetric, complete all 48 samples, and remain on-road.
3. At ±0.24, both directions leave the road at step 47. This is symmetric high-amplitude oversteer, not left/right asymmetry.
4. The boundary-lane v1 asymmetry is explained by the original spawn at lane index 0 (left adjacent lane absent). The old result remains valid only for that boundary condition.
5. This is constant-input plant characterization, not LC-3 closed-loop performance. It does not justify a global gain change. It does indicate that large constant steering should not be treated as safe merely because sign calibration passed.

## Next engineering gate
A one-tick causal pre-step gate has been added to the exploratory SceneRecorder path:
- previous post-step observation produces an LC-3 candidate;
- next call consumes that receipt immediately before `world.step`;
- default-disabled path passes the original model action object unchanged;
- enabled path replaces steering only and preserves the model's longitudinal action;
- receipt is single-use and per-frame provenance records model action, candidate state/target, steering sign, final action and whether it was applied before the simulator step;
- enabled mode is available only to explicit exploratory `custom-run` with calibrated sign; standard R1 and comparison paths remain disabled.

The first pre-step gate unit tests and worker/recorder compilation are being added to CI. This remains an exploratory integration gate, not a release or safety acceptance.
