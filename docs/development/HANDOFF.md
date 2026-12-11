# AutoDrive — Next-Conversation Handoff

**Last updated:** 2026-12-11  
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## Current task

Continue Stage B integrated control acceptance on PR #76.

- Branch: `feat/studio-r1.5-stage-b-dynamics`
- Current implementation SHA: `1bd9e054ff7e0e9c5ca21f4df2f226fc3dfa421a`.
- PR: https://github.com/clonetimer/autodrive/pull/76 (Draft)
- Previous integrated gate: https://github.com/clonetimer/autodrive/actions/runs/48757045631 (FAIL)
- Current sensitivity run: https://github.com/clonetimer/autodrive/actions/runs/48793397555 (real MetaDrive in progress); duplicate same-head run: https://github.com/clonetimer/autodrive/actions/runs/48793383888.

## First actions

1. Read `docs/development/CURRENT_STATUS.md`.
2. Read `docs/development/STAGE_B_ACCEPTANCE.md`.
3. Read the diagnostic summary for Run 48757045631 and the new 0.25-blend sensitivity receipt from Run 48793397555.
4. Compare right/left applied steering, yaw, lateral error, speed, route progress and stable events against the prior 0.65 evidence.
5. Decide whether the lower blend reduces yaw/braking without sacrificing lane-change progress; do not promote it from one selected seed.
6. If the sensitivity hypothesis is unsupported, inspect controller geometry/feedback and propose the next single controlled test.
7. Update CURRENT_STATUS, STAGE_B_EXPERIMENT_LOG and this HANDOFF with the new commit/run/evidence.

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
