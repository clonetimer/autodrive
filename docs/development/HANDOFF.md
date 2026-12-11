# AutoDrive — Next-Conversation Handoff

**Last updated:** 2026-12-11  
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## Current task

Continue Stage B integrated control acceptance on [Draft PR #76](https://github.com/clonetimer/autodrive/pull/76), branch `feat/studio-r1.5-stage-b-dynamics` based on the isolated PR #75 branch.

- **NOT PASSED.** The tested implementation is [9e05e4a](https://github.com/clonetimer/autodrive/commit/9e05e4a0adcdb304ed9207d1276521f1faac34c0). [Push 48890344863](https://github.com/clonetimer/autodrive/actions/runs/48890344863) and [PR 48890350734](https://github.com/clonetimer/autodrive/actions/runs/48890350734) are complete and reviewed. Both failed integrated physical completion. [Primary artifact](https://github.com/clonetimer/autodrive/actions/runs/48890344863/artifacts/16578070965) includes the separate comparison under `studio_runs/directional-paired/steering_sensitivity.json`. No rerun of unchanged code is needed.
- [2f7bc91](https://github.com/clonetimer/autodrive/commit/2f7bc9106dae74678d1f4d4225229c43d5f3b41d) corrected the timeout handoff and return timing. Right 58007 timed out at 180 and used the model at 181 with both blends. Later origin stability was abort recovery. Left 58006 stabilized at 263 with 0.45 or 245 with 0.55. Every remaining observation blocked return. Preserve the pending obligation and thresholds.
- 0.45 remains the integrated arm. The isolated 0.55 probe reduced applied right conflicts from 85 to 51 of 101 steps. It reached the native target at 167 but missed both error limits at 180, with worse jerk than baseline. Neither arm achieved a round trip. No collision or off-road frames on these pairs. The hazard pilot exercised all candidates with 0/3 comfort/progress passes. Do not promote 0.55.

## First actions

1. Read [CURRENT_STATUS](CURRENT_STATUS.md), [STAGE_B_ACCEPTANCE](STAGE_B_ACCEPTANCE.md) and the latest rows in [STAGE_B_EXPERIMENT_LOG](STAGE_B_EXPERIMENT_LOG.md).
2. Isolate pre-crossing steering opposition from post-crossing stabilization. In the 0.55 right probe inspect steps 118–167, the model steering change at 167→168 and the final heading error. Check the previous observation against the next applied command. A sign disagreement can occur during legitimate heading correction. Avoid optimizing sign counts alone.
3. Before another live change, predeclare a single hypothesis against both directions and frozen controls. Preserve 18 discovery combinations, identical paired requests, 420 steps, 10 s / 5 s deadlines, guarded +0.08 and native acceptance criteria. Separately assess whether a left return opportunity ever opens in predeclared traffic. Do not force return or count recovery after timeout. Repeated leads cannot satisfy B6.
4. Update the three development records after the next unit. Keep the PR Draft.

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
