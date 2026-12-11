# AutoDrive — Next-Conversation Handoff

**Last updated:** 2026-12-11  
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## Current task

Continue Stage B integrated control acceptance on [Draft PR #76](https://github.com/clonetimer/autodrive/pull/76), branch `feat/studio-r1.5-stage-b-dynamics` based on the isolated PR #75 branch.

- **NOT PASSED.** [2f7bc91](https://github.com/clonetimer/autodrive/commit/2f7bc9106dae74678d1f4d4225229c43d5f3b41d) corrected the timeout handoff and the timing of return selection. [Push 48887519853](https://github.com/clonetimer/autodrive/actions/runs/48887519853) and [PR 48887538328](https://github.com/clonetimer/autodrive/actions/runs/48887538328) confirmed both behaviors. Neither produced a round trip.
- Left 58006 stable at 263, all 157 remaining observations blocked a normal return. Right 58007 timed out at 180, used the model at 181 and recovered to the origin at 207. Applied steering opposed the requested direction at steps 96–180. Both paired directions had zero collision/off-road frames. The hazard reference comfort screen varied across runs.
- Next experiment predeclared separately. Keep 0.45 as the only gate arm. Compare 0.55 on both directional leads against the same frozen controls, preserving all failures.

## First actions

1. Read [CURRENT_STATUS](CURRENT_STATUS.md), [STAGE_B_ACCEPTANCE](STAGE_B_ACCEPTANCE.md) and the latest rows in [STAGE_B_EXPERIMENT_LOG](STAGE_B_EXPERIMENT_LOG.md).
2. Review the new run's primary receipt and separate `studio_runs/directional-paired/steering_sensitivity.json`. Verify initial pairing, conflicts, transitions, native stability, return timing, safety and dynamics from the corresponding scenes. A repeated workflow over the same leads cannot satisfy B6.
3. Update the three development records. Keep the PR Draft.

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
