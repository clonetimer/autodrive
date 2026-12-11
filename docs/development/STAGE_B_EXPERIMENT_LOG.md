# Stage B — Compact Experiment Ledger

This is an index of decision-relevant results. Raw JSON/JSONL, traces and CI artifacts remain in GitHub Actions artifacts and must not be copied wholesale into chat.

| Workflow run | Commit / context | Result | Decision-relevant evidence |
|---|---|---|---|
| [48890344863](https://github.com/clonetimer/autodrive/actions/runs/48890344863) · [artifact](https://github.com/clonetimer/autodrive/actions/runs/48890344863/artifacts/16578070965) | `9e05e4a0adcdb304ed9207d1276521f1faac34c0` | **FAIL** | 0.45 primary reproduced left stable 263, no return, right timeout 180. Separate 0.55 left stable 245, deferred through 420. Right applied conflicts 85→51 of 101, native target at 167, timeout errors −0.894 m / −0.189 rad. Jerk 3.78→5.50 m/s³. No paired collisions/off-road frames or verified round trips. Hazard comfort/progress 0/3. |
| [48890350734](https://github.com/clonetimer/autodrive/actions/runs/48890350734) · [artifact](https://github.com/clonetimer/autodrive/actions/runs/48890350734/artifacts/16577841628) | `45634235945bb3ac12f2b9d7a0b3e2819d6ef339` (PR merge ref for `9e05e4a`) | FAIL | Reproduced 18 discovery summaries, both blends, safety, dynamics and integrated predicates. Same leads. [Calibration](https://github.com/clonetimer/autodrive/actions/runs/48890350745) passed separately. |
| [48887519853](https://github.com/clonetimer/autodrive/actions/runs/48887519853) · [artifact](https://github.com/clonetimer/autodrive/actions/runs/48887519853/artifacts/16575003808) | `2f7bc9106dae74678d1f4d4225229c43d5f3b41d` | **FAIL** | 0.45 timing fix. Left stable at 263, deferred all 157 remaining frames. Right timeout 180, model at 181, recovery at 207. 85/101 applied right conflicts. No directional collision/off-road regression. Zero round trips. Hazard reference alone passed comfort/progress. |
| [48887538328](https://github.com/clonetimer/autodrive/actions/runs/48887538328) · [artifact](https://github.com/clonetimer/autodrive/actions/runs/48887538328/artifacts/16575333597) | `738d934d0d65dbe247f49c010a2845927925fe9e` (PR merge ref for `2f7bc91`) | FAIL | Same timing, conflict and completion results. Lane pair continued at 320 vs 321. Hazard comfort/progress 0/3. Repeated seeds. [Calibration](https://github.com/clonetimer/autodrive/actions/runs/48887538265) passed separately. |
| [48881320580](https://github.com/clonetimer/autodrive/actions/runs/48881320580) · [artifact](https://github.com/clonetimer/autodrive/actions/runs/48881320580/artifacts/16573395809) | `82b34fe5244903eb46b331ee50ae60b2d31186d6` | **FAIL** | Guarded +0.08, 0.45 / 10 s. No paired collision/off-road regression. Left 58006 stable at 263, return timeout at 315, 17 assisted steps. Right 58007 assisted 49 steps, outbound timeout at 180, abort recovery at 208. Zero round trips. Corrected intersection_yield/58002 triggered 10/7/8 interventions, 0/3 comfort passes. |
| [48881329961](https://github.com/clonetimer/autodrive/actions/runs/48881329961) · [artifact](https://github.com/clonetimer/autodrive/actions/runs/48881329961/artifacts/16571919198) | `aec2e1b9f79a8e68415377d4f7eb9e2eff56bd7d` (PR merge ref for `82b34fe`) | FAIL | Same discovery, directional, hazard and integrated outcomes as 48881320580. Duplicate evidence, no additional seed coverage. |
| [48881330031](https://github.com/clonetimer/autodrive/actions/runs/48881330031) · [steering](https://github.com/clonetimer/autodrive/actions/runs/48881330031/artifacts/16572367380) · [pedal](https://github.com/clonetimer/autodrive/actions/runs/48881330031/artifacts/16572197222) | `82b34fe5244903eb46b331ee50ae60b2d31186d6` (PR head) | PASS (calibration only) | Opposed ±0.08 steering responses, sign +1, magnitude ratio 1.00016. +0.08 pedal measured +0.223 m/s². |
| [48845431132](https://github.com/clonetimer/autodrive/actions/runs/48845431132) · [artifact](https://github.com/clonetimer/autodrive/actions/runs/48845431132/artifacts/16556937636) | `23f7580b233189a526007fec6c6322a706171337` (implementation `81bd6b8`) | **FAIL** | 0.45 / 10 s / +0.08. Left 58006 stable at 263, return blocked at 302. Right 58007 hit the current-lane lead at 109 after 30 pedal overrides, baseline 0 collisions. Dense 58002 calibration initial pair invalid, zero intervention. |
| 48845038993 | `81bd6b8e72dffc121d033094abde0890be104605` | FAIL | Same implementation. Hazard calibration, directional replay and integrated gate failed. Use 48845431132 for detailed analysis. |
| 48844131002 | `e3e5676380a32401db669b64739b6082f348a735` | PASS (calibration only) | Independent MetaDrive pedal probes: +0.08 = +0.223 m/s², +0.12 = +0.334 m/s², +0.20 = +0.557 m/s², 0.0 = -0.364 m/s²; no collision/off-road. |
| 48814160167 | `5d594cd3844d9fc53e01ae942b01088b8961fa7f` | FAIL | 0.45 / 10 s: left stable outbound completion but no stable return; right no stable outbound completion. Model longitudinal output remained negative during maneuver and speed collapsed; this motivated bounded assist. |
| 48844131691 | `e3e5676380a32401db669b64739b6082f348a735` | FAIL | Reduced +0.08 cap. Contracts passed. Directional replay and integrated gate failed. |
| 48843403040 | `b2795147d4f73e825375f3d8cccf95dfd1534833` | FAIL | Initial +0.12 cap. Contracts passed. Directional replay and integrated gate failed. |
| 48797492929 | `05e573af5679dc36ced6e51798bef99860aa0e04` | **FAIL** | 0.45 blend / 8 s window: left outbound reached 0.247 m lateral error but heading error 0.131 rad at timeout; return blocked by target-gap screen. Right outbound remained at ~3.09 m lateral error after 162 applied steps; no stable completion. No collision/off-road regression; hazard calibration not exercised. |
| 48793397555 | `1bd9e054ff7e0e9c5ca21f4df2f226fc3dfa421a` | **FAIL** | 0.25 blend reduced yaw/steering but underpowered lateral progress: left 3.31→2.30 m then timeout; right -3.45→-3.01 m then target-gap abort. Left later returned to origin for 8 frames, but without stable outbound completion it is not a round trip. No collision/off-road regression; hazard pilot unexercised. |
| 48734233910 | Earlier PR #76 integrated head | Real-runtime evidence reviewed | Left reached 7 stable target frames; right timed out before stable target completion; 51 applied steering steps each; no paired collision/off-road regression; hazard intervention count zero. Not a round-trip pass. |
| 48742517170 | PR #76 follow-up | Real-runtime evidence reviewed | Left reached 8 stable target frames but no stable return; return began at step 264 of 300, leaving only 36 frames against a 5 s return window. Right had no stable outbound completion. Hazard calibration had no measured conflict. |
| 48756890138 | Horizon-extension contract/workflow trigger | See linked Actions before use | Triggered to validate 420-step paired replay request preservation; do not infer result from trigger alone. |
| 48757045631 | `3a510e7538bfb91692c21c4759eca60ba088ef7c` | **FAIL** | Ubuntu and Windows contracts passed; real setup, scene capture, paired smoke, discovery and replay steps completed; integrated physical lane-change completion gate failed. Inspect artifacts for exact failed predicates. |

## Predeclared steering comparison after 48887519853

On the 85 opposed right actions, the zero-crossing blend for fixed inputs, `abs(model) / (abs(model) + abs(signed_candidate))`, had a median of 0.50223 and maximum of 0.53741. A fixed 0.55 would reverse all 85 signs on those observations. A new closed loop can change the observations, speed, gap decisions and model response.

Keep the 0.45 primary and its integrated audit. After writing that receipt, run a separate 0.55 probe for both directions on the same deterministically selected leads and frozen baselines. Change only the steering blend during active LC-3 phases. Retain 18 discovery cases, 420 steps, 10 s / 5 s deadlines, guarded +0.08, hazard response, all thresholds and the five-arm pilot. Verify paired first actions and poses, request and scene hashes. Compare model and final sign conflicts, target errors, native stable intervals, gaps, return timing, collision/off-road events, speed, progress and comfort. Record both leads in `studio_runs/directional-paired/steering_sensitivity.json` even if safety regresses. Do not substitute this arm for primary acceptance or count it toward B6.

## Predeclared follow-up to 48881320580

Compare the following two distinct state transitions with the prior guarded run. Keep all 18 discovery combinations, deterministic selection, identical 420-step paired requests, 0.45 steering blend, 10 s outbound, 5 s return, +0.08 optional support, five-arm hazard pilot and acceptance criteria unchanged.

1. **Outbound timeout.** Archive the expired target measurement on its event. Withhold the next LC-3 override until a fresh observation measures the origin. Count the fallback step and keep any abort recovery separate from a completed round trip.
2. **Return after stable completion.** Keep the pending obligation while the existing occupied-lane and successor front screen blocks. Recheck native topology, exact gaps and TTC before starting the return timer. Report deferrals, start step, actual applied steps and outcome. Require consecutive occupancy and unique measured successor links across segment changes.
3. **Steering diagnosis only.** Compare sign-calibrated LC-3, model and applied steering per phase. Verify conflict intervals against trajectory, native lane error and heading. No authority or gain change in this run.

On the fixed inputs from 48881320580, right step 181 was the sole changed right action. Left return would wait 34 frames until 298. A new closed-loop trajectory can diverge after the first changed action.

## Predeclared follow-up to 48845431132

- Directional experiment retains the full discovery matrix, deterministic ranking, same-request baseline, 420 steps, blend 0.45, 10 s outbound, 5 s return, +0.08 maximum support and all acceptance thresholds. No model or steering changes. Only the optional pedal support gets an additional veto. Preserve braking for a closing occupied-lane lead, apply the existing 15 m / 2.5 s front screen on the occupied lane and on geometrically verified unique successors of both lanes. Missing evidence blocks support. Record final pedal after hazard response. Check collision/off-road deltas, reasons, stable occupancy, return and dynamics.
- Separate five-arm exposure pilot uses the actual step-114 smoke request, intersection_yield/58002, density 0.08, target 8.5 m/s, 300 steps, lineage 101. The failed dense_progress/58002 run above remains invalid. No seed substitution, pooling or rerolling unmatched pairs. Retain all first actions, initial poses, conflicts, opportunities and applied counts. Report safety and comfort separately. Zero interventions cannot pass B4.
- Offline evaluation against the old inputs vetoed 5 closing-lead brake overrides and 25 short-gap overrides on the right, plus 37 short successor gaps on the left return. These are fixed-input checks, not new trajectories.

## Interpretation rules

- “Step completed” means the script ran; it does not imply its acceptance predicate passed.
- A no-regression paired safety result is necessary but not sufficient for Stage B.
- A lane-change attempt or applied steering is not stable completion.
- Stable outbound completion is not a round trip until a subsequent stable origin-lane return is measured.
- No observed hazard intervention is not a hazard-controller pass.
- Keep all failures and rejected candidates in the ledger; do not report only successful seeds.

## Adding a new experiment

Append one row with run ID, immutable commit SHA, disposition and concise evidence. Link the raw Actions run and artifact in the row. Do not paste full logs or trajectory JSON into this file.
