# R1.5 isolated LC-3 pre-step exploratory execution

Status: implemented behind explicit opt-in; not yet physically validated end-to-end.

## Causal execution timing
1. At reset, the LC-3 state machine and one-tick gate are reset. There is no pending receipt.
2. On each worker step, `LC3PreStepGate.prepare(model_action)` is called immediately before `world.step`.
3. The first step has no prior LC-3 receipt and therefore passes the original model action unchanged.
4. After the simulator step, the scene recorder captures the actual post-step state, computes LC-2 tactical reference, target-lane tracking errors and the next LC-3 candidate.
5. That candidate is stored as a single-use pending receipt.
6. On the next call, the pending receipt can replace steering only; the model longitudinal action is preserved.
7. The consumed receipt's state, target lane, calibrated sign, model action, final action and applied-before-step flag are recorded in each scene frame.

This is a one-simulation-tick delayed feedback loop, aligned with the policy observation used to generate the model action. It is not a same-tick actuator call.

## Safety boundaries
- Disabled by default for all existing R1 run, compare-arm, doctor and standard Studio paths.
- Opt-in is accepted only for exploratory `custom-run`.
- Explicit calibrated MetaDrive steering sign is mandatory.
- Missing/invalid candidate, non-active LC-3 state or missing calibration falls back to original model action.
- Longitudinal action always remains the original model action.
- Candidate receipts are single-use; reset clears pending receipts; a second unconsumed receipt raises an ordering error.
- No R1 v4.2 model weights are changed. No formal SOTA-R1 or reserved evaluation domain is accessed.

## Explicit exploratory invocation
The existing Studio custom-run request file must already be present and pass its normal custom request validation. To run the isolated LC-3 branch in the worker, add:
`--lc3-execution --steering-sign 1`
to the `studio/worker.py --kind custom-run` command. Without these flags, the original model action path remains in force.

## Required next acceptance
1. Pass adapter/gate unit tests and worker/recorder compilation.
2. Run a short paired exploratory baseline (LC-3 disabled) and LC-3 enabled case with identical model lineage, scene, initial state and seed.
3. Verify every applied action in `scene_record.json` matches the recorded provenance and actual simulator telemetry.
4. Inspect target-lane state transitions, stable completion, return/abort, collision, off-road, min gap/TTC, route completion and speed.
5. Retain all failures. Do not tune gains until the first closed-loop traces are understood.

A successful unit/compile job does not count as a physical closed-loop pass. R1.5 Release remains blocked until paired closed-loop performance and Windows product acceptance pass.
