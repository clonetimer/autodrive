# AutoDrive — Next-Conversation Handoff

**Last updated:** 2026-12-11  
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## Current task

Continue Stage B integrated control acceptance on PR #76.

- Branch: `feat/studio-r1.5-stage-b-dynamics`
- Code-under-test SHA: `3a510e7538bfb91692c21c4759eca60ba088ef7c` (documentation-only checkpoint follows on this branch; use the latest branch head for the next checkout).
- PR: https://github.com/clonetimer/autodrive/pull/76 (Draft)
- Overall latest CI: https://github.com/clonetimer/autodrive/actions/runs/48757045631 (FAIL)

## First actions

1. Read `docs/development/CURRENT_STATUS.md`.
2. Read `docs/development/STAGE_B_ACCEPTANCE.md`.
3. Read the latest failed integrated audit receipt from Run 48757045631 artifacts.
4. Inspect only the code and trace fields implicated by the failed predicates.
5. Form one root-cause hypothesis and add/adjust a regression test.
6. Implement the smallest correction; keep thresholds and paired experiment identity unchanged.
7. Run focused contract tests, then real MetaDrive 0.4.3 paired gate.
8. Update CURRENT_STATUS, STAGE_B_EXPERIMENT_LOG and this HANDOFF with the new commit/run/evidence.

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
