# R1 complete-pipeline rebuild on the instrumented baseline

## Objective
Reconstruct the complete in-house AutoDrive R1 stack from one audited set of baseline weights, then add the GPL longitudinal residual adapter and evaluate the composed policy. This closes the current gap where the new rebuild has PPO + capability BC + curve adapter but no GPL.

## Frozen baseline source
Run 46238700012 produced three independent research-mode baseline artifacts:
- lineage 101: PPO/base/lateral hashes pinned in its baseline_pair.json;
- lineage 202: same;
- lineage 303: same.

The exact approved base/lateral hashes are recorded in REBUILT_PAIRS in scripts/run_r1_curriculum_comparison.py. Historical PAIRS remains unchanged because the older 60-episode scale controls are tied to the historical weights.

Each baseline lineage includes:
- PPO: 32,768 real MetaDrive world steps;
- capability BC: 8,577 teacher-labelled transitions;
- curve adapter: 4,962 / 4,946 / 5,024 collected transitions for lineages 101 / 202 / 303.

The baseline artifact also records optimizer updates and sample exposures:
- PPO updates: 1,280 / 1,272 / 1,280;
- BC updates: 2,100 per lineage;
- curve-adapter updates: 840 / 870 / 870.

These counts are from the instrumented baseline artifacts, not estimates.

## GPL stage
For each lineage, train GPL in mixed mode for 300 registered episodes, three rounds, beta schedule 1.0 / 0.5 / 0.2, 40 epochs per round and batch size 512. Training uses the exact base/lateral checkpoints from the same baseline artifact. It is not valid to combine the historical mixed300 GPL adapter with these newly rebuilt weights.

## Evaluation
After training, evaluate the composed raw policy on the same r1_rebuild_dev roster:
- 15 capability episodes;
- 12 interaction episodes;
- same stage/seed keys as the raw-curve baseline evaluation already stored in the baseline artifact;
- runtime RouteAssist and SafetySupervisor disabled.

The primary internal comparison is paired raw-curve baseline → full R1. It isolates the incremental contribution of the GPL longitudinal adapter while holding PPO and lateral weights fixed.

## Resource ledger
scripts/audit_r1_resource_ledger.py now supports both legacy iterations/run_config and current rounds/plan GPL artifacts. The full ledger reports:
- real world steps per stage;
- teacher-label steps per stage;
- GPL SafetySupervisor decision steps;
- optimizer updates;
- optimizer sample exposures;
- wall time;
- PPO/base/lateral/GPL checkpoint SHA-256 chain.

A complete ledger is a prerequisite for declaring this R1 rebuild complete. A partial optimizer counter set must remain explicitly partial.

## Execution and acceptance
Workflow: .github/workflows/r1-full-pipeline.yml

The workflow downloads the exact baseline artifacts from run 46238700012, executes all three GPL lineages on MetaDrive 0.4.3, evaluates raw policies and aggregates the three-lineage matrix. It runs from a ready-for-review PR or explicit workflow_dispatch.

Acceptance:
1. All three lineages complete 300 GPL episodes and have non-empty final adapter hashes.
2. All four stages have complete optimizer update and sample-exposure receipts.
3. Resource ledger reconciles baseline + GPL world steps and checkpoint hashes.
4. Each lineage evaluates the same 27 R1 development episodes as its raw-curve baseline.
5. No R1 validation/release or SOTA final seed is accessed.
6. Results are development-only and not automatically promoted.

This is an internal full-pipeline reconstruction, not a claim of equal compute to the external PPO/SAC/DAgger 200k arms.
