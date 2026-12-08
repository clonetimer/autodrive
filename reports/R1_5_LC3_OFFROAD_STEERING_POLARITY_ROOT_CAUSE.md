# R1.5 first LC-3 off-road — causal steering-polarity diagnosis

Source: P2 run 48104244704 (failed as intended under paired safety non-regression gate), real-http job 147611765169, fixed dense_progress seed 58001, model lineage 101. All six applied-action frames and terminal state were captured in the smoke receipt.

## Measured sequence
| Step | Applied steering | Model steering | Target lane lateral error (m) | Heading error (rad) | Ego y (m) | Road offset (m) |
|---:|---:|---:|---:|---:|---:|---:|
|139|-0.3500|+0.0005|+3.3495|-0.0077|+0.1505|+3.3495|
|140|-0.3500|-0.0074|+3.4050|-0.0380|+0.0950|+3.4050|
|141|-0.3500|+0.0375|+3.4993|-0.0836|+0.0007|+3.4993|
|142|-0.3500|+0.1048|+3.6092|-0.1302|-0.1092|+3.6092|
|143|-0.3484|+0.1521|+3.7192|-0.1727|-0.2192|+3.7192|
|144|-0.3341|+0.1802|+3.8158|-0.2076|-0.3158|+3.8158|

At step 144, MetaDrive reported out_of_road=true, collision=false; the enabled episode ended at 144 steps, versus 300 steps without off-road for the same-seed disabled baseline.

## Root cause
The existing LC-3 law was `-(Kp * target_lane_lateral_error + Kheading * ego_minus_lane_heading_error)`. With target lane error +3.35 m it produced negative saturated steering (-0.35). The measured vehicle moved away from the target: lateral error increased monotonically to +3.82 m and road offset crossed the boundary. The earlier sign interpretation conflated steering response and lane-local error polarity; the real target-lane feedback was positive, not negative, on the lateral channel.

## Corrective patch (unchanged gains and steering limit)
`raw = Kp * lateral_error - Kheading * heading_error`.

Measured negative steering caused negative heading error; a positive heading error must therefore be corrected by negative steering. Both channels now follow the observed physical response, without changing gains or max steering magnitude. Update deterministic lateral-sign contracts and preserve heading-sign tests.

The test is an exploratory MetaDrive-specific plant correction, not a proof of safe lane changing. The P2 paired safety non-regression gate remains enabled and must pass on the exact same frozen three-scene matrix before accepting the fix. R1 v4.2, SOTA-R1 and reserved data remain untouched. No release.