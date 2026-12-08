# R1.5 steering calibration protocol v2

Status: diagnostic protocol; not a retroactive pass of protocol v1.

## Why v2 exists
Protocol v1 on MetaDrive 0.4.3, exploratory seed 59101, 8 neutral warmup steps and 24 samples per direction measured median lane-local lateral displacement of -0.0437016487 m for +0.08 steering and +0.0437096357 m for -0.08. The responses were symmetric and opposite, but both were below the unchanged 0.05 m minimum. The recorded v1 outcome remains inconclusive.

## Fixed v2 protocol
- Same simulator and verified 0.4.3 assets.
- Same exploratory seed 59101; no seed selection.
- Same map S, traffic density 0, neutral warmup 8 steps.
- Same paired steering commands +0.08 and -0.08.
- Same longitudinal command +0.2.
- Same minimum absolute median lane-local displacement 0.05 m.
- Only diagnostic change: extend the observation window from 24 to 48 steps in each direction to observe the response over a longer fixed horizon.
- Record the full per-step displacement traces, medians, initial lane identity and completion status.
- Any lane identity change, episode termination, missing sample, non-opposite response, asymmetry beyond the existing ratio gate, or displacement below 0.05 m remains inconclusive/fail-closed.

## Interpretation
A v2 pass can establish only the steering-sign mapping for this pinned simulator/configuration. It does not establish lane-change completion, safety, performance, or release readiness. If v2 is inconclusive, do not increase steering magnitude, lower the displacement threshold, or choose another seed within this protocol. Any further diagnostic must be separately specified and preserve both v1 and v2 receipts.

LC-3 remains disconnected from the worker until calibration and separate integration gates pass. R1 v4.2 weights and formal SOTA-R1 seeds, budgets, scenarios and holdouts remain untouched.

## V2 first execution: instrumentation failure (preserved)
The first 48-step V2 attempt on run 47996233140 failed because the probe aborted when `vehicle.lane.index` changed during the longer run. No 48-step displacement result was produced; the 24-step V1 receipt remains the only completed measurement. This is an instrumentation/coordinate-frame failure, not evidence that the steering response passed or failed the 48-step threshold.

Fix committed as `bad0f24899480a07e4d2f00f7ef6cdea0b7b0a9d`: keep measuring position in the original lane-local reference frame for all 48 samples, while recording the observed lane identity on every step and counting identity transitions. This avoids switching coordinate frames or prematurely aborting the extended measurement. The 0.05 m threshold, seed, action inputs, warmup, simulator, and sample budget remain unchanged. A new CI run must produce a complete receipt before interpreting steering response.
