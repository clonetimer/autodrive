# R1-03: data-scale and failure-adaptive curriculum

## Scope
The v4.2 frozen training and reserved validation16/release19 protocol are unchanged.
R1-03 introduces a separate procedural MetaDrive DAgger training path and new
R1 train seed domain 50000–52999 (three rounds, ten fixed profile pools per round).
R1 selection/release domains 53000–53399 / 54000–54599 are reserved but not opened by this launcher.

## Comparisons
- Scale: standard × 15/60/150/300 episodes × initialization seeds 16400/17400/18400.
- Profile diversity: standard vs mixed at equal budget.
- Curriculum: mixed vs adaptive at equal budget; first round identical, later
  rounds allocate a mixture of uniform and previous-round failure-weighted
  quotas with one episode minimum per active profile. Uses only completed
  training-domain outcomes, including non-success/timeouts.
- The 15-episode arm uses only five original profiles; mixed/adaptive require
  >=60 episodes so every round covers every active profile.
- Three DAgger rounds, common teacher mixing (1,.5,.2), same GPL model architecture
  and base/lateral checkpoints, fixed 40 epochs/round; actual transitions,
  optimizer budget and elapsed time should be reported. More episodes also
  imply more gradient updates: this is a data-plus-compute scaling comparison,
  not a fixed-compute causal estimate. The 800-step R1 cap is not the historical
  420-step v4.2 cap; do not call the 15-episode arm a reproduction of v4.2.
- Profile seeds have fixed prefixes across budgets and modes. Data overlap
  across arms is intentional. Different adapter seeds are not independent
  source PPO lineages.
- Standard and stress profiles reuse existing validated map/density combinations.
  No explicit cut-in, scripted hard braking or novel road generator in this increment.

## Execution
Preview (no simulator, model or output writes):
```bash
python scripts/run_r1_curriculum.py --budget 150 --mode adaptive --training-seed 16400 --output experiments/r1/adaptive150_s16400
```
For actual training, append `--execute` after restoring the two pinned models and
MetaDrive 0.4.3/assets. Runs real doctor smoke then invokes the original real
MetaDrive collection worker and trains the GPL adapter with the original fitter.
No native fallback, no validation/release evaluation. Saves per-round allocation,
worker JSON/NPZ hashes, logs, fit metrics and adapter artifacts. Collection
success is teacher-mixed/protected exposure, never a final raw-policy score.
Run each arm in a new directory (resume is deliberately not implemented in this
initial pilot). No real simulation or performance result has yet been obtained.

## Next gates
Run baseline v4.2 first; run R1 training pilot; define and freeze matched raw
closed-loop evaluation on fresh R1 selection before opening it; only promote if
standard capability is preserved and interaction improves. Do not infer
performance from allocation tests. Report budgets, transitions, time, per-profile
metrics and confidence intervals. Keep the final holdout unopened until selection.
