# AutoDrive — Next-Conversation Handoff

**Last updated:** 2026-12-12<br>
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## Current task

Continue Stage B integrated control acceptance on [Draft PR #76](https://github.com/clonetimer/autodrive/pull/76), branch `feat/studio-r1.5-stage-b-dynamics` based on the isolated PR #75 branch.

- **NOT PASSED.** [44f77a0](https://github.com/clonetimer/autodrive/commit/44f77a0edce99a1be575a97384d9125a311df866) tested an isolated approach steering limit. [Push 48923601461](https://github.com/clonetimer/autodrive/actions/runs/48923601461) and [PR 48923605369](https://github.com/clonetimer/autodrive/actions/runs/48923605369) failed physical completion. Keep the primary at 0.45. Reject promotion of either 0.55 variant.
- Right 58007 first attempt had 51→17 opposed actions of 101. Both 0.55 variants crossed at 167 and timed out at 180. Entry speed and settling distance fell with the limit. Do not conflate the later seven-action retry with the first attempt. The left 0.45 survey found late return decisions but no completed round trip.
- The push survey excluded dense_progress/58004 due to different model actions at step 1 before LC-3 intervention. A separate read-only reset diagnostic is predeclared. No control change.

## First actions

1. Read [CURRENT_STATUS](CURRENT_STATUS.md), [STAGE_B_ACCEPTANCE](STAGE_B_ACCEPTANCE.md) and the latest rows in [STAGE_B_EXPERIMENT_LOG](STAGE_B_EXPERIMENT_LOG.md).
2. Check the new reset records against first model actions and poses, especially the two equal-distance actors on 58004. Preserve every invalid pair. Review the isolated receipts and integrated audit separately. Same-seed repeats do not satisfy B6.
3. Update the three records. Keep the PR Draft.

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
