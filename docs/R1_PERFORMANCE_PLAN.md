# AutoDrive 性能突破计划 R1 — first increment

## Mainline and status
- R1-01: formal v4.2 G0/GPL × 13400/14400/15400 remains frozen; source package contains no binary checkpoints or simulator assets. No new metrics.
- R1-02: training-only diagnostic implementation in this PR. Its numerical outputs describe DAgger mixed/protected collection, not final raw closed-loop evaluation.
- R1-03: after baseline audit, compare standard-only vs expanded difficult training scenes on separate development domains, then investigate temporal neighbor encoding, risk-conditioned authority and constrained residual PPO. Do not tune on validation16/release19.
- Subsequent R1 targets are research goals, not guaranteed performance.

## Run with the historical artifacts
From repository root:

```bash
python scripts/r1_authority_audit.py preflight --base-model models/metadrive_ppo_state_capability_distilled_v28.pt --lateral-adapter models/metadrive_curve_route_adapter_v32.pt --output reports/r1/preflight.json
python scripts/doctor.py --smoke --output reports/r1/metadrive_doctor.json
python scripts/run_v42_formal_authority.py --base-model models/metadrive_ppo_state_capability_distilled_v28.pt --lateral-adapter models/metadrive_curve_route_adapter_v32.pt --output experiments/v4_2/formal --dry-run
```

Only after the hash/version checks and actual MetaDrive smoke pass, run the same formal launcher without `--dry-run`. Use `--resume` only for the same frozen plan. Do not substitute newly trained checkpoints, native backend, or synthetic data. The preflight is a separate prerequisite, not an enforcement change to the historical launcher.

For each completed/partial trial, run:

```bash
python scripts/r1_authority_audit.py diagnose --run experiments/v4_2/formal/GPL_seed13400/train --output reports/r1/gpl13400_diagnostics.json
```

The audit requires pinned base/lateral hashes and exact per-iteration authority_train seed blocks. It reports teacher corrections with/without visible neighbors, under-braking relative to teacher, failure event onset, and the theoretical hard-presence-gate MSE floor. The first collection iteration uses the incumbent learner and teacher mixing; later iterations differ in exposure. Interpret per-stage/per-iteration results; no gate causal claim from imitation errors alone. Missing stages return nonzero, not PASS. Synthetic unit tests are contract checks only.

## Decisions
Preserve original formal trainer/protocol; add a separate diagnostic. No holdout rollouts, no new training, no model promotion in this increment. Next: recover the two pinned checkpoints and a MetaDrive 0.4.3 runtime/assets, run six training jobs, audit artifacts, then implement and freeze the formal evaluation/selection gate before opening validation16.
