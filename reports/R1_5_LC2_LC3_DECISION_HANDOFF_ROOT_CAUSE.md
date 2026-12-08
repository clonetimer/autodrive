# R1.5 LC-2 to LC-3 decision handoff root cause and correction

Date: 2026-12-08  
Branch: `feat/studio-r1.5-lc3-execution`  
PR: #75

## Evidence
P2 run 48090880267 showed native lane/traffic observation had recovered in at least one predeclared scenario:
- `dense_progress / seed 58001`: LC-2 emitted `change_left` on 33 frames.
- Candidate availability was present; front gaps were measured on 174/300 frames.
- Yet LC-3 remained `keep` for all 300 frames and applied zero steering steps.
- Other scenarios did not produce a maneuver candidate.

This moved the fault boundary from perception into the LC-2→LC-3 handoff.

## Root cause 1: idle LC-3 masked LC-2
`SceneRecorder.step()` passed the current LC-2 decision into `select_lc3_tracking_reference()`, but the helper unconditionally returned a synthetic `keep` decision whenever LC-3 state was `keep`. Therefore, the first screened LC-2 `change_left/change_right` action was discarded before `adapt_v5_for_lc3()` and `LC3Maneuver.update()`.

Correction:
- Extend `select_lc3_tracking_reference(..., lc2_decision=...)`.
- While LC-3 is idle, allow the current screened LC-2 change decision to select the corresponding left/right tracking reference.
- Once LC-3 is active, continue pinning the active target and ignore new opposite-side LC-2 advice to avoid target oscillation.
- SceneRecorder passes the actual current LC-2 decision.

## Root cause 2: LC-3 gap adapter stricter than LC-2
The LC-2 screen treats absent actors and TTC=None for non-closing traffic as non-applicable. `adapt_v5_for_lc3()` previously required all four gap/TTC values to be finite, potentially rejecting a candidate already accepted by LC-2.

Correction:
- Use explicit `field_validity.front/rear` to distinguish a measured absent actor from missing telemetry.
- For an absent actor, the corresponding gap/TTC is non-applicable.
- For a present actor, net gap must be finite and meet the unchanged 15 m screen; a finite TTC must meet unchanged 2.5 s front / 4.0 s rear screen.
- TTC=None is non-applicable only when actor-presence is explicitly known and the observed actor is non-closing.
- Unknown/partial legacy records fail closed; fully populated legacy records remain supported.

No LC-2 screening thresholds, LC-3 gains, steering bounds, seeds, models or formal SOTA-R1 conditions were changed.

## Regression coverage
- Fresh LC-2 left/right decisions initialize LC-3 while idle.
- Idle keep remains keep.
- Active LC-3 maneuver pins its target despite opposite fresh LC-2 advice.
- Explicit absent-actor and non-closing TTC semantics.
- Below-threshold present-actor gap remains rejected.
- Unknown partial gap metadata fails closed.

## Current validation
Latest head: `36984870a4879bbf43dd400acd2be1b355d779c0`.
- R1.5 adapter-contract run 48093351815: adapter-contract passed; physical calibration prerequisite is still running.
- P2 run 48093351844: Windows and Ubuntu contracts passed; real MetaDrive scene and paired smoke is running.
No LC-3 applied-step count or new physical maneuver result is claimed until P2 artifact is complete and inspected.

Release remains blocked pending real closed-loop evidence and product acceptance. R1 v4.2 and formal SOTA-R1 remain frozen.
