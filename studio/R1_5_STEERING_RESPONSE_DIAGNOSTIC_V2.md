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

## Measured result — run 48001406441

Artifact 16141925494; ZIP SHA-256 `4e0f421263da4a05c394f1a366bc627ae445fbce3b6d7e7ff4a82d690aa7f00d`. All six probes produced 48 samples and the diagnostic completeness job passed.

| Steering | Median lateral displacement (m) | Final lateral displacement (m) | Final ego-minus-lane heading error (rad) | Heading-error range (rad) | Off-road |
|---:|---:|---:|---:|---:|---|
| +0.08 | -0.099467 | -0.540268 | +0.127867 | +0.000280 to +0.127867 | yes |
| -0.08 | +0.180319 | +1.176299 | -0.201544 | -0.201544 to -0.000280 | no |
| +0.16 | -0.104799 | -0.456655 | +0.149373 | +0.000558 to +0.149373 | yes |
| -0.16 | +0.358555 | +2.309300 | -0.401790 | -0.401790 to -0.000558 | no |
| +0.24 | -0.116475 | -0.456843 | +0.170968 | +0.000831 to +0.170968 | yes |
| -0.24 | +0.532460 | +3.355685 | -0.599134 | -0.599134 to -0.000830 | no |

The initial ego/reference-lane heading error was 0 rad for all six probes. The sign and magnitude of heading error developed consistently with the steering input: positive steering -> positive ego-minus-lane heading error and negative lateral displacement; negative steering -> negative heading error and positive lateral displacement. All positive-steering probes went off-road, all negative-steering probes remained on-road in this fixed S-map setup.

## Implication for LC-3 feedback polarity

For the measured lane-local convention:
- positive lateral error means ego is on the positive side of the target lane centre; the measured plant moves toward negative lateral coordinates under positive steering, so corrective steering must be negative;
- positive heading error is ego heading rotated positively relative to target-lane heading; the measured plant associates positive steering with increasing positive heading error, so corrective steering must be negative.

The corrected negative-feedback law in `lane_change_controller.py` is therefore:
`steering_candidate = -(Kp * lateral_error_m + Kheading * heading_error_rad)`.
This is a sign-consistency correction, not a gain optimization or closed-loop validation.

## CI regression evidence

PR #75 run 48003794680 completed successfully:
- adapter-contract: passed;
- real-steering-calibration: passed;
- steering-response-diagnostic: passed.
The diagnostic artifact is retained unchanged. This run validates the response-measurement and source-level sign correction contracts; P2 scene capture and installed-product acceptance were skipped by workflow path filters and are not claimed passed.
