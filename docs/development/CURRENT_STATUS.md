# AutoDrive — Current Engineering Status

**As of:** 2026-12-11  
**Current stage:** B — integrated control acceptance  
**Current PR:** #76, Draft  
**Current branch:** `feat/studio-r1.5-stage-b-dynamics`  
**Code-under-test SHA:** `3a510e7538bfb91692c21c4759eca60ba088ef7c`  
**Documentation checkpoint:** `b65fa7e5a5f948615d949f126d23c3808b4c7ec0` (docs-only; branch head)

## Source-of-truth pointers

- R1.4 integration PR #73: merged to main at `05aa51bd55e73f3b153e3936a781d1488c2630d1`.
- R1.5 plan: Issue #74.
- Execution adapter: PR #75.
- Stage B integrated acceptance: PR #76.
- Latest verified workflow: [Run 48757045631](https://github.com/clonetimer/autodrive/actions/runs/48757045631).

## Latest CI disposition

Run 48757045631 on head `3a510e7538bfb91692c21c4759eca60ba088ef7c`:
- Ubuntu contract: PASS.
- Windows contract: PASS.
- Real MetaDrive 0.4.3 setup and assets: PASS.
- Real scene capture: PASS.
- Paired exploratory LC-3 smoke: PASS as a smoke step.
- Offline cut-in shadow audit: PASS as diagnostic only.
- B5.1 progress/dynamics audit: step completed; this is not the integrated stage pass.
- Hazard calibration pilot: step completed; inspect receipt for actual intervention exposure.
- Predeclared left/right discovery: step completed.
- Paired directional replay: step completed.
- Integrated physical lane-change completion gate: FAIL.
- Browser/package job: skipped after upstream failure.

Overall workflow conclusion: FAILURE. Do not describe Stage B as passed.

## Known technical findings

- Previous left candidate reached a verified 8-frame target-lane completion, but its return did not stabilize within the original 300-step horizon. The replay request was extended to 420 steps for both paired arms without changing other experiment parameters or acceptance thresholds.
- Previous right candidate did not achieve a verified stable outbound target-lane completion.
- A return observed without a preceding valid outbound completion cannot count as a round trip.
- Hazard calibration with zero applied interventions is an exposure gap and remains inconclusive.
- Latest head has corrected the replay-horizon helper syntax and both platform contract suites pass. Real-runtime integrated gate still fails.

## Immediate next action

Inspect the artifacts from Run 48757045631 and identify the exact failed predicates in the integrated completion audit. Fix only the demonstrated root cause. Preserve the paired baseline, scene/seed identity, thresholds and failed traces. Re-run the real MetaDrive gate after the targeted correction.

## Release/merge guard

PR #76 remains Draft. Do not merge to main, mark ready, or publish a Release until Stage B repeatability, safety and comfort evidence is accepted.
