# AutoDrive — Current Engineering Status

**As of:** 2026-12-11  
**Current stage:** B — integrated control acceptance  
**Current PR:** #76, Draft  
**Current branch:** `feat/studio-r1.5-stage-b-dynamics`  
**Code-under-test SHA:** `eb8bd71cef213a72475093fda55d2c0f79d063db`  
**Latest implementation checkpoint:** `eb8bd71cef213a72475093fda55d2c0f79d063db`

## Source-of-truth pointers

- R1.4 integration PR #73: merged to main at `05aa51bd55e73f3b153e3936a781d1488c2630d1`.
- R1.5 plan: Issue #74.
- Execution adapter: PR #75.
- Stage B integrated acceptance: PR #76.
- Previous failed evidence: [Run 48757045631](https://github.com/clonetimer/autodrive/actions/runs/48757045631).
- Completed 0.25 steering-blend sensitivity: [Run 48793397555](https://github.com/clonetimer/autodrive/actions/runs/48793397555) (FAIL at maneuver gate; artifact reviewed).
- 0.45 midpoint sensitivity implementation: commit `05e573af5679dc36ced6e51798bef99860aa0e04`.
- Completed 0.45 experiment: [Run 48797492929](https://github.com/clonetimer/autodrive/actions/runs/48797492929), integrated gate FAIL; artifact reviewed.
- New 0.45 / 10 s outbound-window experiment: [Run 48814160167](https://github.com/clonetimer/autodrive/actions/runs/48814160167), real MetaDrive job running on implementation SHA `5d594cd3844d9fc53e01ae942b01088b8961fa7f`; documentation/provenance checkpoint `eb8bd71cef213a72475093fda55d2c0f79d063db`.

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

## 0.45 blend / 8 s outbound-window result (Run 48797492929)

- Integrated completion audit: FAIL; one left stable completion in the three-scene smoke, no stable return there, one tracking drop.
- Directional paired replay selected dense_progress seeds 58006 (left) and 58007 (right).
- Left: 81 applied outbound steps; lateral error 3.3077 m → 0.2471 m; max |yaw| 0.2119 rad; min speed near 0.0001 m/s; maneuver timed out at 8.1 s with heading error 0.1311 rad (gate remains 0.12 rad). Next return was blocked by `target_gap_screen_failed` after one applied return step.
- Right: 162 applied outbound steps across two attempts; lateral error remained about -3.44 m → -3.09 m; max |yaw| 0.1300 rad; stable outbound completion zero. Two later 8-frame origin-lane events followed maneuver timeouts and do not constitute successful round trips.
- Paired collision/off-road regression: none observed. Hazard pilot `not_exercised_no_measured_conflict`; all hazard intervention counts were zero in its calibration arms.

Interpretation: 0.45 reduces yaw relative to 0.65 but remains insufficient for right-lane lateral convergence. The left run reached the lateral tolerance but narrowly missed heading tolerance at the 8 s timeout. This supports testing a longer outbound settling window without changing completion or gap thresholds.

## Latest diagnostic and controlled follow-up

Run 48757045631 artifacts show a strong steering-authority/yaw-coupling hypothesis: with blend 0.65, the right candidate's first applied step saturated at -0.35 (final steering about -0.233), yaw reached about -0.326 rad and lateral acceleration about -2.16 m/s²; speed collapsed toward 0.1 m/s while the paired baseline remained moving. The left return also applied steering but lateral error barely changed before timeout. These observations do not yet prove causality.

Completed 0.25 blend sensitivity (Run 48793397555): yaw and steering authority fell substantially, but outbound progress was insufficient. Left lateral error improved only from 3.31 m to 2.30 m over the maneuver window and timed out; a later return to origin was stable for 8 frames but cannot count as a round trip because outbound completion never occurred. Right lateral error improved only from -3.45 m to -3.01 m before the target-gap screen aborted. Neither direction completed; no collision/off-road regression was observed. Hazard calibration remained unexercised.

Interpretation: 0.25 is underpowered; 0.65 is too aggressive/unstable in the observed right case and causes severe speed loss. The next bounded experiment uses the midpoint 0.45, keeping model longitudinal action, scene/seed pair, 420-step horizon and acceptance thresholds unchanged. This is a bracket-refinement experiment, not a tuned optimum or a default change.

Implementation changes now thread `lc3_max_duration_s` through worker → SceneRecorder → LC3Config, defaulting to 8.0 s. The directional sensitivity replay explicitly requests 10.0 s and records the value in scene provenance. Frozen default behavior remains unchanged.

## Release/merge guard

PR #76 remains Draft. Do not merge to main, mark ready, or publish a Release until Stage B repeatability, safety and comfort evidence is accepted.
