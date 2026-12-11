# AutoDrive — Current Engineering Status

**2026-12-11 · Stage B integrated control acceptance · NOT PASSED**

[PR #76](https://github.com/clonetimer/autodrive/pull/76) stays Draft on `feat/studio-r1.5-stage-b-dynamics`, based on the isolated PR #75 branch. R1.4 landed via PR #73 at `05aa51bd55e73f3b153e3936a781d1488c2630d1`. Issue #74 tracks R1.5. The [acceptance contract](STAGE_B_ACCEPTANCE.md) and [experiment ledger](STAGE_B_EXPERIMENT_LOG.md) define the gates and retain earlier failures.

## State transitions and return timing

[2f7bc91](https://github.com/clonetimer/autodrive/commit/2f7bc9106dae74678d1f4d4225229c43d5f3b41d) records the expired outbound error only on the timeout event. The adapter leaves steering with the model until a fresh origin measurement is available. Lane loss breaks the stable-frame streak. Normal return selection rechecks the existing front screen on both lanes and their verified successors, plus the LC-2 front and rear gaps and TTC. A blocked return remains pending without spending the return window. The audit follows the completed origin across uniquely measured lane continuations.

[Push 48887519853](https://github.com/clonetimer/autodrive/actions/runs/48887519853) and [PR 48887538328](https://github.com/clonetimer/autodrive/actions/runs/48887538328) passed Windows and Linux contracts, discovery and paired replay. Both failed integrated physical completion. [Calibration 48887538265](https://github.com/clonetimer/autodrive/actions/runs/48887538265) passed. Both archives matched their published SHA-256 digests (push `1d7d864da1ce282a80ff1941553b7d66e87ef3f10229936dcbddddc79a916513`, PR `0c946b4e04944ff6badede7066c122c7e7a7f4fd575e0c48e9f7da6fae0c365a`). Replaying recorded observations reproduced the controller states, deferrals, fallback and steering counts. There were no directional collisions or off-road frames in either arm.

- **Left 58006.** Stable at 256–263, pending at 264–420. On the push run 57 observations failed on the successor gap, starting at 11.68 m. The direct front gap / TTC and rear gap / TTC failed on 86 / 45 / 22 / 6 observations respectively, with overlap. The lane pair continued at 321. No return started. The old fixed-input estimate of clearance at 298 did not hold after the trajectory changed. Progress rose from 0.53168 in 48881320580 to 0.60171. Stopped fraction fell from 0.19332 to 0.09069 and RMS jerk from 9.53 to 8.59 m/s³, still above the frozen 0.05728 and 7.41.
- **Right 58007.** Timeout at 180, model steering +0.2294 at 181, 26 recovery actions at 182–207. Origin stability at 200–207 followed a failed outbound maneuver. Progress was 0.95185 vs baseline 0.95142 and RMS jerk 3.78 vs 4.82 m/s³. The model opposed the signed candidate on 99/101 outbound steps. Final steering opposed it on 85/101 (96–180), all before reaching the target. Their mean model / signed / applied values were +0.23770 / −0.23474 / +0.0251. Offset peaked at 1.490 m and lateral error was −2.010 m at timeout. Left had 8/90 applied conflicts.
- **Repeatability.** Initial measurements matched within each pair. Small differences appeared across runs. PR actions first changed from 48881320580 at left 265 and right 181, whereas the push differed at step 1. The five-arm pilot on intersection_yield/58002 reproduced 3 opportunities per candidate, 10/7/8 applied steps and 3/3 safety screens. Only the push reference passed comfort/progress (jerk delta −0.42464 m/s³ vs PR +0.20370). No promotion or B6 claim.

A separate 0.55 sensitivity run is predeclared in the ledger. The integrated audit continues to consume only the 0.45 arm.

## Guarded support before the timing changes

[82b34fe5244903eb46b331ee50ae60b2d31186d6](https://github.com/clonetimer/autodrive/commit/82b34fe5244903eb46b331ee50ae60b2d31186d6) adds a veto to **opt-in** longitudinal support. It preserves the model's braking when closing on a vehicle in the occupied lane. The existing 15 m / 2.5 s front screen also applies to the occupied lane and the unique lane-level successors of both lanes. The successor veto uses projected actor clearance and closing speed. It cannot establish swept-path clearance or resolve every predecessor or merge. A missing or ambiguous successor blocks support. Steering, the +0.08 cap, 0.45 exploratory blend, 10 s outbound and 5 s return windows, 420-step paired horizon and eight consecutive stable frames are unchanged. Default assist remains off.

The shadow audit now reads scene identity from the request. The separate five-arm hazard pilot uses the full smoke request for `intersection_yield/58002` (density 0.08, target 8.5 m/s, 300 steps, lineage 101). Pairing compares the first model action and the first post-step pose. A mismatch writes an invalid receipt and fails. Conflict frames, eligible opportunities, applied steps and comfort outcomes remain separate.

## Guarded support evidence before the timing changes

[Calibration 48881330031](https://github.com/clonetimer/autodrive/actions/runs/48881330031) passed the adapter contract and all three real diagnostic jobs. [Steering v2](https://github.com/clonetimer/autodrive/actions/runs/48881330031/artifacts/16572367380) measured −0.18731 / +0.18734 m for +0.08 / −0.08 input, sign +1, magnitude ratio 1.00016. The [longitudinal receipt](https://github.com/clonetimer/autodrive/actions/runs/48881330031/artifacts/16572197222) reproduced +0.223 m/s² at +0.08 over 20 samples. These probes cover calibration only.

[Push run 48881320580](https://github.com/clonetimer/autodrive/actions/runs/48881320580) is the primary record. Its [artifact 16573395809](https://github.com/clonetimer/autodrive/actions/runs/48881320580/artifacts/16573395809) matched SHA-256 `594d1369e6b8247bcccd74e1f51974c2322bd7d2157fc4b8f4159e9b06a4517c`. The [PR run 48881329961](https://github.com/clonetimer/autodrive/actions/runs/48881329961) tested merge ref `aec2e1b9f79a8e68415377d4f7eb9e2eff56bd7d`. Its [artifact](https://github.com/clonetimer/autodrive/actions/runs/48881329961/artifacts/16571919198) reproduced all discovery summaries, hazard results, directional results and integrated predicates after removing run identifiers and hashes. Count the same seeds once.

Both platforms passed contracts. Real setup, smoke, shadow, B5.1, hazard pilot, discovery and directional replay steps succeeded. **Integrated physical completion failed in both runs.** Packaging was skipped. The local workflow commands reported 199 test executions including imported tests. Offline checks verified request and scene hashes, matched first actions and poses, all 18 discovery combinations, intervention counts, native tracking windows and the integrated audit.

| dense_progress | Steering / assisted steps | Lateral error (m) | Peak absolute yaw (rad) | Min speed (m/s) | Native result |
|---|---:|---|---:|---:|---|
| 58006 left | 90 / 0 | +3.307 → +0.004 | 0.212 | 0.00013 | Lane 1 stable at steps 256–263 |
| 58006 return | 51 / 17 | −3.521 → −3.427 | 0.049 | 0.008 | Return timed out at 315 |
| 58007 right | 101 / 49 | −3.443 → −2.010 | 0.130 | 0.210 | Timed out at 180 while still in lane 0 |
| 58007 abort recovery | 28 / 0 | +1.493 → +0.074 | 0.158 | 3.493 | Lane 0 stable at 201–208 without prior outbound completion |

- Both directions had 0 collisions and 0 off-road frames in both arms. The previous right collision did not recur. There were **zero verified round trips**.
- **Left timing.** Return selection at 264 precedes clearance of the connected target segment (11.68 m). The veto withheld support for 34 steps. Clearance reached 15.10 m at 298. The next 17 pedals changed from −0.295…−0.232 to +0.080. By timeout speed reached only 0.351 m/s. This motivated deferring return selection while blocked.
- **Right steering.** Eight model brake commands were preserved for a closing lead and seven more frames failed the occupied-lane gap screen. Support changed 49 pedals from −0.326…+0.078 to +0.080. Applied steering opposed the LC-3 request in 85/101 outbound frames (96–180). At 150 the model requested +0.2465 and LC-3 requested −0.2199, yielding +0.0367. Peak outbound offset was 1.490 m on a 3.5 m lane. The timeout at 180 changed the receipt target to the origin while retaining the old target's error and −0.2290 candidate for step 181. This motivated the timeout handoff change.
- **B5 progress and comfort.** Left baseline → candidate route progress 0.5758 → 0.5317, stopped fraction 0.0573 → 0.1933, RMS longitudinal jerk 7.41 → 9.53 m/s³. Right 0.9514 → 0.9386, 0.0457 → 0.0549, 4.82 → 5.23 m/s³ respectively. Right baseline ended at 373 frames, candidate at 420. Hazard actions across the directional episodes were 19 left and 0 right.

### Hazard exposure and comfort

All five arms had matching initial measurements on `intersection_yield/58002`. Each enabled arm had three measured conflicts and three rear-clear opportunities. Applied counts include hold and release. The pedal remained positive during intervention. Each candidate had zero collision/off-road regression, but none passed the combined comfort/progress screen. Deltas below use the frozen baseline.

| Arm | Applied steps | Δ RMS jerk (m/s³) | Δ stopped fraction | Δ route progress | Rejection |
|---|---:|---:|---:|---:|---|
| Reference | 10 | +0.20370 | −0.00334 | +0.00437 | Jerk |
| A | 7 | +1.15527 | +0.01003 | +0.00116 | Jerk and stopped time |
| B | 8 | −0.15677 | 0 | −0.00452 | Route progress |

B2 right, B3 round trips and B5 remain blocked. B4 has a measured single-seed exposure only. B6 remains open.

## Why the previous candidate was rejected

[Run 48845431132](https://github.com/clonetimer/autodrive/actions/runs/48845431132) tested `81bd6b8` at workflow head `23f7580b233189a526007fec6c6322a706171337`. [Artifact 16556937636](https://github.com/clonetimer/autodrive/actions/runs/48845431132/artifacts/16556937636) matched SHA-256 `2016125d6028154ab898179b4e992932849ab12c39999788e49cd379797ce47f`. Both contracts, real setup, smoke, shadow, B5.1 and discovery completed. Calibration, directional replay and the integrated gate failed. The package job was skipped.

| dense_progress | Steering / assisted steps | Model → applied pedal range | Lateral error (m) | Peak absolute yaw (rad) | Speed (m/s) | Outcome |
|---|---:|---|---|---:|---|---|
| 58006 left | 90 / 0 | −0.405…+0.716 unchanged | +3.307 → +0.003 | 0.212 | 0.003–5.217 | Stable for 8 frames at step 263 |
| 58006 return | 38 / 37 | −0.730…+0.121 → +0.080…+0.121 | −3.521 → −2.313 | 0.108 | 4.051–4.939 | Target gap failed at 302 |
| 58007 right | 30 / 30 | −0.409…−0.101 → +0.065…+0.080 | −3.442 → −2.272 | 0.122 | 7.787–8.387 | Native vehicle collision at 109, baseline 0 |

- **Right.** At step 79 the target gap was 27.77 m. The occupied-lane lead was closing at 17.91 m / 2.89 s TTC. By 84 its gap was 14.84 m / 2.43 s, by 108 only 0.97 m / 0.14 s. The ego still occupied lane 0. The lead's native crash flag matched the contact. Adjacent cut-in monitoring did not flag this same-lane vehicle. No hazard actions and no right completion or return. Route progress fell from 0.9514 over 373 baseline frames to 0.3406 over 109 candidate frames. Early termination precludes a comfort improvement claim.
- **Left.** At 264 the exact target segment reported no front actor, but the verified successor already had an actor at 11.67 m projected clearance. After crossing the segment boundary, measured target gap was 0.62 m / 0.18 s at 302. No round trip. No collision/off-road regression. The candidate applied 19 hazard actions over the episode. Stopped fraction rose from 0.0573 to 0.0979 and RMS longitudinal jerk from 7.41 to 8.72 m/s³.
- **Calibration.** The five `dense_progress/58002` archives contained 300 frames each and zero interventions. Reference and candidate B first-step speeds were 0.192359 m/s against baseline 0.185779. First model pedals were +0.691306 versus +0.667656. These violate initial pairing before candidate comparisons. Equidistant traffic had opposite ID ordering between groups. Frozen observation sorting breaks distance ties by ID, a plausible explanation requiring reset-state evidence. The original summary was absent. The step-114 warning actually belonged to `intersection_yield/58002`, where the existing smoke recorded three conflict frames and ten applied steps (115–124).
- **Offline check.** Re-evaluating the previous observations reproduced the integrated failure predicates. The new support checks blocked all 30 right overrides (5 preserved braking, 25 short front gaps) and 37 left-return overrides (short successor gaps) with unchanged steering. Closed-loop outcomes require a fresh run.

## Sensitivity context

| Run | Intervention | Observed limitation |
|---|---|---|
| [48757045631](https://github.com/clonetimer/autodrive/actions/runs/48757045631) | 0.65 blend | Right peak yaw magnitude about 0.326 rad and speed near 0.1 m/s. Left return failed. |
| [48793397555](https://github.com/clonetimer/autodrive/actions/runs/48793397555) | 0.25 | Lower yaw. Left error 3.31 → 2.30 m then timeout. Right −3.45 → −3.01 m then gap abort. No verified outbound completion. |
| [48797492929](https://github.com/clonetimer/autodrive/actions/runs/48797492929) | 0.45 / 8 s | Left heading error 0.131 rad exceeded 0.12 at timeout. Right remained about 3.09 m off target. |
| [48814160167](https://github.com/clonetimer/autodrive/actions/runs/48814160167) | 0.45 / 10 s without support | Left stable at 263, then 51 return steps and timeout. Two right attempts, 202 applied steps, peak yaw 0.130 rad, lateral error −3.456 → −3.147 m. Braking nearly stopped the vehicle. Origin stabilization after timeout cannot count as a round trip. |
| [48844131002](https://github.com/clonetimer/autodrive/actions/runs/48844131002) | Straight-road calibration | +0.08 and +0.12 pedals measured +0.223 and +0.334 m/s² mean acceleration. No general maneuver claim. |

Leave frozen R1 v4.2, canonical SOTA and reserved data untouched. Keep route assist and safety supervisor off. No default promotion, merge, Ready state or Release before B1–B6 and the integrated audit pass.
