# AutoDrive — Next-Conversation Handoff

**Last updated:** 2026-12-11  
**Project:** `clonetimer/autodrive`  
**Do not reconstruct project history from chat. Read this file and the linked current evidence only.**

## Current task

Continue Stage B integrated control acceptance on PR #76.

- Branch: `feat/studio-r1.5-stage-b-dynamics`
- Current implementation SHA: `81bd6b8e72dffc121d033094abde0890be104605`.
- Current experiment: 0.45 blend / 10 s outbound window plus opt-in gap-gated longitudinal assist capped at 0.08 and targeted hazard exposure seed 58002.
- PR: https://github.com/clonetimer/autodrive/pull/76 (Draft)
- Previous integrated gate: https://github.com/clonetimer/autodrive/actions/runs/48757045631 (FAIL)
- 0.25 sensitivity: https://github.com/clonetimer/autodrive/actions/runs/48793397555 (FAIL; artifact reviewed)
- Completed 0.45 / 8 s run: https://github.com/clonetimer/autodrive/actions/runs/48797492929 (FAIL; artifact reviewed).
- Completed 0.45 / 10 s run: https://github.com/clonetimer/autodrive/actions/runs/48814160167 (FAIL; artifact reviewed).
- Initial 0.12-cap run: https://github.com/clonetimer/autodrive/actions/runs/48843403040 (still running; earlier code snapshot).
- Current evidence run (same code, docs checkpoint): https://github.com/clonetimer/autodrive/actions/runs/48845431132 (contracts and setup/scene/smoke/B5.1 pass; hazard calibration running; discovery/replay/gate pending).
- Earlier duplicate same-code run: https://github.com/clonetimer/autodrive/actions/runs/48845038993; prefer 48845431132 for current analysis.
- Completed low-pedal calibration: https://github.com/clonetimer/autodrive/actions/runs/48844131002 (0.08, 0.12 and other fixed probes measured).

## First actions

1. Read `docs/development/CURRENT_STATUS.md`.
2. Read `docs/development/STAGE_B_ACCEPTANCE.md`.
3. Read the 0.25 blend result in STAGE_B_EXPERIMENT_LOG and compare it with 0.65 baseline evidence.
4. Wait for Run 48845431132 to finish left/right discovery, paired replay and integrated audit; hazard calibration already failed and must be diagnosed from the artifact.
5. Download its artifact and compare assist-applied steps, original/final pedal, yaw, lateral error, speed, target-gap aborts, stable completion and return events against 0.25/0.45/0.65 evidence.
6. Do not promote 0.45 as default from one selected seed; if it fails, inspect lane geometry and dynamic gap-screen inputs before changing controller gains.
7. Update CURRENT_STATUS, STAGE_B_EXPERIMENT_LOG and this HANDOFF with the final commit/run/evidence.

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
