# AutoDrive — Next-Conversation Handoff

**Last updated:** 2026-12-11  
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## Current task

Continue Stage B integrated control acceptance on [Draft PR #76](https://github.com/clonetimer/autodrive/pull/76), branch `feat/studio-r1.5-stage-b-dynamics`. Work on this branch, not main. The tested implementation is [82b34fe5244903eb46b331ee50ae60b2d31186d6](https://github.com/clonetimer/autodrive/commit/82b34fe5244903eb46b331ee50ae60b2d31186d6). The follow-up commit only records evidence.

- **NOT PASSED.** [Primary run 48881320580](https://github.com/clonetimer/autodrive/actions/runs/48881320580) and [artifact 16573395809](https://github.com/clonetimer/autodrive/actions/runs/48881320580/artifacts/16573395809) reviewed. [PR run 48881329961](https://github.com/clonetimer/autodrive/actions/runs/48881329961) reproduced the same results. Both are complete. No wait or rerun of unchanged code is needed.
- [Previous run 48845431132](https://github.com/clonetimer/autodrive/actions/runs/48845431132) was reviewed. It failed initial pairing on the wrong hazard scene and produced a native vehicle collision on 58007. Retain that failure. [Current calibration](https://github.com/clonetimer/autodrive/actions/runs/48881330031) passed the isolated probes.
- The guarded candidate retained the 0.45 blend, 10 s outbound, 5 s return, +0.08 opt-in support cap, original 18-case discovery and 420-step paired replay. No paired collision/off-road regression occurred. Left 58006 completed at 263 and timed out returning at 315. Right 58007 timed out at 180. Its origin hold at 201–208 was abort recovery. Neither was a round trip.
- The step-114 warning belongs to `intersection_yield/58002`, density 0.08, target 8.5 m/s, 300 steps, lineage 101. Five arms matched. Reference/A/B applied 10/7/8 pedal interventions with three opportunities each. All passed the paired collision/off-road screen. None passed comfort/progress. Do not select a winner.

## First actions

1. Read [CURRENT_STATUS](CURRENT_STATUS.md), [STAGE_B_ACCEPTANCE](STAGE_B_ACCEPTANCE.md) and the latest rows in [STAGE_B_EXPERIMENT_LOG](STAGE_B_EXPERIMENT_LOG.md). Do not treat a green replay step as Stage B success.
2. Address the timeout handoff in `studio/lane_change_controller.py` and `studio/scene_record.py` first. At right step 180 the receipt switches to return but still computes the step-181 candidate from the outbound lane error. Add a regression test. Require a matching measured origin reference or withhold the stale override. Preserve the timeout and do not credit the subsequent recovery.
3. Isolate subsequent hypotheses. Left return begins at 264 with only 11.68 m on the verified target successor. The pedal veto blocks 34 of 51 steps. Test whether return selection should wait for the existing gap screen while retaining the obligation and tracking both lanes. Right applied steering opposed LC-3 on 85/101 steps. Inspect model, requested and final steering against measured lane position and heading before any new authority experiment. Do not relax thresholds or extend deadlines to manufacture completion.
4. Predeclare any new experiment separately. Keep full discovery and identical paired requests. Compare against run 48881320580, retain all failures and check raw native stability, gaps, safety and comfort. A repeated workflow over the same leads does not satisfy B6.
5. Update the three development records after the next focused unit. Keep the PR Draft.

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
