# AutoDrive — Next-Conversation Handoff

**Last updated:** 2026-12-11  
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## Current task

Continue Stage B integrated control acceptance on PR #76.

- Branch: `feat/studio-r1.5-stage-b-dynamics`
- Previous sensitivity implementation SHA: `1bd9e054ff7e0e9c5ca21f4df2f226fc3dfa421a`.
- Next implementation: 0.45 midpoint steering-blend sensitivity.
- PR: https://github.com/clonetimer/autodrive/pull/76 (Draft)
- Previous integrated gate: https://github.com/clonetimer/autodrive/actions/runs/48757045631 (FAIL)
- 0.25 sensitivity: https://github.com/clonetimer/autodrive/actions/runs/48793397555 (FAIL; artifact reviewed)
- Next experiment: predeclared 0.45 midpoint sensitivity, same left/right scene-seed pairs.

## First actions

1. Read `docs/development/CURRENT_STATUS.md`.
2. Read `docs/development/STAGE_B_ACCEPTANCE.md`.
3. Read the 0.25 blend result in STAGE_B_EXPERIMENT_LOG and compare it with 0.65 baseline evidence.
4. Run the 0.45 midpoint sensitivity on the same predeclared left/right scene-seed pairs.
5. Compare yaw, lateral error, speed, target-gap aborts, stable completion and return events; do not promote a default from one seed.
6. If 0.45 still fails, inspect lane geometry and dynamic gap-screen inputs before changing controller gains.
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
