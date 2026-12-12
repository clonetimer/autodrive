# AutoDrive Studio R1.5 — Stage A–D Roadmap

**Status date:** 2026-12-11  
**Repository:** clonetimer/autodrive  
**Engineering source of truth:** GitHub branches, PRs, commits and CI artifacts. This document is the compact roadmap, not a substitute for raw evidence.

## Product and research boundary

- R1.4 is merged to `main` (PR #73; merge commit `05aa51bd55e73f3b153e3936a781d1488c2630d1`).
- R1.5 develops autonomous lane-change execution in isolated MetaDrive 0.4.3 simulation.
- Frozen R1 v4.2 checkpoints, hashes, canonical benchmark protocol, reserved evaluation data and SOTA-R1 comparison protocol must remain unchanged.
- LC-2 advice, LC-3 candidate intent and the action actually applied to MetaDrive are distinct evidence levels.
- No real-vehicle control, safety certification, or SOTA promotion is claimed.

## Stage A — Decision-chain repair

**Objective:** make lane-change intent and target-lane reasoning observable and correctly connected.

Completed foundation:
- LC-2 advisory decision evidence.
- LC-3 candidate policy and diagnostic observations.
- Initial real LC-2 left-change decision evidence.
- R1.4 integration preserved as the baseline; LC-3 execution remains explicitly opt-in.

**Exit evidence:** decision/intent is traceable and is not misrepresented as actuator execution. Keep this stage frozen unless a regression is demonstrated.

## Stage B — Closed-loop control capability acceptance

**Objective:** establish that the integrated LC-3 + hazard-response candidate can execute useful, safe, stable lane changes and returns in real MetaDrive 0.4.3 runs.

Sub-gates:
1. B1 execution contract and symmetric steering-direction calibration.
2. B2 directional outbound maneuvers: left and right, with applied-steering trace and stable target-lane occupancy.
3. B3 stable return to the recorded origin lane after a completed outbound maneuver.
4. B4 hazard-response exposure and paired safety screening, including scenarios where intervention is actually exercised.
5. B5 dynamics/comfort/progress screening: lateral and heading error, steering variation, jerk or suitable comfort proxies, speed/progress and route completion.
6. B6 repeatability and integrated paired regression across predeclared seeds/scenes.

Minimum event criterion currently used by the integrated gate: at least 8 consecutive measured frames in the target lane and at least 8 consecutive measured frames back in the recorded origin lane. This is a minimum event criterion, not a complete comfort or safety standard.

**Stage B PASS requires all required sub-gates and evidence.** Contract tests alone cannot pass the stage. An absent intervention opportunity is inconclusive, not a hazard-controller pass. A safety-screen pass is not comfort acceptance.

## Stage C — Product capability convergence

Start only after Stage B control semantics and metrics are stable. Reuse the R1.4 Studio; do not rebuild it.

- Expose validated experiment parameters and clearly separate exploratory runs from canonical benchmark runs.
- Show live road/vehicle state and distinguish candidate intent from applied steering.
- Record maneuver lifecycle events: keep, intent, execution, target-lane entry, stable completion, abort, return and timeout.
- Provide event-filtered history, failed-trajectory replay and export.
- Present per-run and per-seed success, collision/off-road, progress, comfort and TTC/gap evidence with provenance.

## Stage D — Windows stable release

- Build the Windows x64 executable/installer from the accepted integration.
- Test clean installation, first launch, dependency provisioning, default mode and opt-in lane-change mode.
- Exercise custom experiment configuration, real simulation, live view, replay and export.
- Verify package contents, version, provenance and SHA-256.
- Publish only after Windows runtime acceptance and the full release checklist pass; then merge the release PR to main and create the GitHub Release.

## Change-control rules

- One focused technical objective per implementation/verification iteration.
- Keep failures and rejected candidates; never tune against reserved evaluation data.
- Never weaken predeclared thresholds to turn a failed run green.
- Every reported result must cite commit SHA, workflow run, artifact/receipt and exact scene/seed.
- Stage transitions are based on evidence, not conversation length or elapsed effort.
