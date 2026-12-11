# R1.5 LC-3 steering polarity diagnosis — measured finding and correction

## Evidence used
- MetaDrive 0.4.3 steering-sign calibration V2: run 47997007271, artifact 16140070343; seed 59101; paired +/-0.08; lane-local medians -0.1873101 m / +0.1873405 m; inferred adapter sign +1.
- Fixed steering-response matrix: run 47997634934, artifact 16140545421; seed 59102; map S; six probes at +/-0.08, +/-0.16, +/-0.24.
- Positive MetaDrive steering consistently produced negative lane-local lateral displacement; negative steering produced positive displacement. Positive heading error (ego heading minus reference lane heading) accompanied positive steering and vice versa.

## Root cause identified
The lane-tracking function returns:
- lateral error in the target lane's native local-coordinate frame;
- heading error = wrapped (ego heading - target lane heading).

The LC-3 controller previously computed:
`steer_candidate = +Kp * lateral_error + +Kheading * heading_error`.

This sign is inconsistent with the measured plant polarity: positive steering moves the vehicle toward negative lane-local lateral displacement. To reduce a positive lateral error (vehicle is on the positive side of target lane centre), the corrective command must be negative. Likewise, positive ego-minus-target heading error requires negative steering correction. Therefore both error terms require an explicit negative feedback sign:
`steer_candidate = -(Kp * lateral_error + Kheading * heading_error)`.

This correction changes the algebraic sign only. Gains, saturation, completion thresholds, screening thresholds and adapter calibration sign are unchanged. The adapter continues multiplying by the independently calibrated MetaDrive steering_sign (+1).

## Code changes
- `studio/lane_change_controller.py`: make the negative-feedback polarity explicit.
- `studio/test_lane_change_controller.py`: update left/right signed-error assertions.
- `studio/test_lc3_sign_chain.py`: assert target-lane offset -> corrective candidate -> final action polarity, heading contribution and fail-closed behavior without calibration.
- CI now runs both sign-chain and LC-3 controller tests.

## Limits and next validation
This is a source-level correction supported by the measured sign convention, not yet a closed-loop performance pass. Next run:
1. deterministic controller/sign-chain tests;
2. fixed exploratory lane-orientation diagnostic to validate the polarity under mirrored route headings;
3. only then an isolated pre-step worker integration, default disabled, with paired LC-3 disabled/enabled runs and per-frame model/candidate/final action provenance.

All prior response artifacts and failures remain unchanged. No tuning, threshold reduction, seed selection, model-weight change, formal SOTA-R1 access or release.
