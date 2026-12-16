# AutoDrive — Next-Conversation Handoff

**Last updated:** 2026-12-16<br>
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## 2026-12-16 · Deadline correction and shadow return forecast

Keep 6ab070b push 49774896130 and PR 49774909246 as independent reset evidence. Predeclare a separate test with identical reset ordering and unchanged arms, guards and thresholds. After checking completion, expire at the first frame reaching the 10 s / 5 s deadline (100 / 50 updates at 0.1 s), including floating point roundoff. No extra command. Predict remaining time to 100% from the past second of progress, capped by 420 steps. Intersect the projected exact-lane gap and TTC intervals with this budget. A full five-second margin is diagnostic only. Clipped overlaps are unknown. Never override successor vetoes or count timeout recovery. Audit each ZIP separately. Local P2 suites passed 225 tests.

## 2026-12-16 · Predeclared paired reset experiment

Stage B remains open. Run both P2 triggers once. Only isolated paired workers opt into ordering exactly equidistant reset neighbors by their seven encoded values. Preserve native input, UUID order, boundary peers and applied slot indices. Compare all 62 applied values, first action and pose within each archive. Require all four survey pairs including dense 58004 on both runs. No general determinism claim. No changes after reset, to frozen sources, or to acceptance criteria. Keep 18 discovery cases, 420 steps, 10/5 s deadlines, primary 0.45, guarded +0.08 and all five pilot arms. Inspect return timing next, then velocity and steering. Finish B, C and Windows D before starting R2.

## Current task

Continue Stage B integrated control acceptance on [Draft PR #76](https://github.com/clonetimer/autodrive/pull/76), branch `feat/studio-r1.5-stage-b-dynamics` based on the isolated PR #75 branch.

- **NOT PASSED.** [af19865](https://github.com/clonetimer/autodrive/commit/af198657e0d5a1d2bcc28f6ff64b6b7790ad5451) checks full reset equality. [Push 49059323033](https://github.com/clonetimer/autodrive/actions/runs/49059323033) excluded dense 58004. [PR 49059330107](https://github.com/clonetimer/autodrive/actions/runs/49059330107) matched all four survey pairs. Both failed integrated completion. Both archives reviewed. Do not rerun unchanged code for a match.
- Keep 0.45 as the only integrated arm. Reject promotion of either 0.55 variant. On right 58007 the approach limit reduced first-attempt opposition from 51 to 17 of 101 actions. Both 0.55 variants entered at 167 and timed out at 180. Entry speed fell from 2.642 to 1.214 m/s and settling distance from 4.59 to 2.79 m. The second attempt at 272–279 is separate. Recovery after timeout cannot count as a round trip.
- Left 58006 at 0.45 held the target at 256–263 but no return cleared. Dense 58005 cleared at 371, with only 13 return actions before route success at 384. Ramp 58005 did not complete outbound. Dense 58004 was invalid on both earlier reset diagnostic runs. Tied neighbor slots 3 and 4 swapped, altering the reset input and first model action. Its earlier return at 398 was an initiation in one matched run only.

## First actions

The offline audit below reproduced the two mismatches and one exact match across three archives. The harness now rejects different reset inputs even with equivalent first actions. This detects non-repeatability without fixing native UUID order. No changes to simulator, model, deadlines, steering or braking. Run `python studio/audit_stage_b_replay.py P2.zip` on each new archive separately.

1. Read [CURRENT_STATUS](CURRENT_STATUS.md), [STAGE_B_ACCEPTANCE](STAGE_B_ACCEPTANCE.md) and the latest rows of [STAGE_B_EXPERIMENT_LOG](STAGE_B_EXPERIMENT_LOG.md). Use the focused scenes referenced there.
2. Address reproducible initialization in the isolated harness before using 58004 for comparisons. Preserve the frozen encoder, record first input/action/pose, retain both observed orders as evidence and never retry selectively for a matching pair.
3. Use the completed brake attribution in CURRENT_STATUS to investigate the link between entry speed and settling distance. Separate exact current-lane braking from projected successor vetoes around 58007 steps 92, 107–108 and 153–155. Inspect distances and closing speeds before proposing any control change. Preserve the braking, gap, TTC and hazard guards. Measure actions per attempt and distinguish truncation, route end and maneuver timeout.
4. Predeclare any new experiment. Keep 18 discovery cases, identical 420-step paired requests, 10 s / 5 s deadlines, guarded +0.08, five-arm pilot and native stability thresholds. Repeated leads cannot satisfy B6. Update all three development records and keep the PR Draft.

## Frozen constraints

- Do not modify frozen R1 v4.2 weights or canonical SOTA protocol/seeds.
- Do not access reserved/final evaluation data.
- Keep Stage B exploratory runs isolated and predeclared.
- Do not use route assist or safety supervisor to disguise autonomous lane-change behavior.
- Do not merge PR #76 to main, mark it ready, or publish a Release before all Stage B gates pass.
- Preserve failures; no seed cherry-picking and no threshold relaxation.

## Context discipline

- GitHub repository files and Actions artifacts are the durable project record.
- Load only this handoff, current status, the relevant acceptance gate, the latest run summary and the specific code under investigation.
- Do not reload the full PR diff, all PR comments, all historical logs or all trajectory files by default.
- Keep raw evidence in Actions artifacts; summarize only metrics, failure predicates and provenance here.
- At the end of each focused work unit, update this handoff so a fresh chat can continue without replaying previous conversation.
