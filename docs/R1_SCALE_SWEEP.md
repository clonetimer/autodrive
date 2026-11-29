# R1-03B — scale sweep and R1-06/07 negative results

## Verified receipt: real reinforcement learning
Runs 46141026583 and 46141421318 passed all 9 MetaDrive arms and aggregation.
Downloaded matrix artifacts 15261348684 and 15262685121, ZIP CRC and SHA-256
verified (f44c5283de5e7460b6fac3d97301abe9479586c58a2783260b20d6ea5ce3f391
and 24c9ffc519f9418b235c428f6073daf11de68a592e86b58104e86f876f13a584).
Total 360 completed training episodes and 181785 actual world steps:
P 60502, L 60669, JL 60614. Actor parameter changes nonzero.
Raw paired development evaluation, three independent C0 source lineages:

| Arm | Capability success /45 | Interaction success /36 | Interaction collision | Interaction offroad | Interaction catastrophic |
|---|---:|---:|---:|---:|---:|
| C0 |43|29|4|3|7|
| P |43|28|5|3|8|
| L |41|27|6|3|9|
| JL|43|26|7|3|10|

P/L/JL fail to improve the development incumbent. Retain as negative results.
C0 remains an exploratory baseline, not a promoted release. L last-round
mean collision cost across the three source lineages 0.0667 vs 0.05 target;
JL 0.0333 but its development collision counts worsened. The small training
sample and stochastic exploration do not establish constraint satisfaction.
Do not tune the formal holdout. No repeated RL experiments in this increment.

## Complete the original scale ladder
R1-03 60-episode comparison showed mixed 28/36 interaction success vs
standard 24/36 and adaptive 26/36. Return to the prespecified scale
question using the unchanged GPL architecture and existing curriculum trainer.

- Standard: 15, 60, 150, 300 episodes.
- Mixed: 60, 150, 300 episodes (15 cannot cover all 10 profiles each round).
- Three source lineages; 21 arms including six existing 60-episode arms.
  15 new arms, 2745 new planned collection episodes; 360 archived episodes
  are referenced once each, never retrained.
- Common original source/adapter initialization per lineage, fixed profile
  seed prefixes inside 50000..52999, same three DAgger rounds and 40 epochs
  per round. More episodes imply more gradient updates; this tests data
  plus compute scaling, not fixed-compute sample efficiency. On-policy
  collected trajectories can differ with budget; not literal dataset subsets.
- Recheck frozen 60-arm hashes and every worker's NPZ, metadata, episode IDs,
  contiguous steps, cumulative dataset fingerprints and artifact binding.
  Keep paired successes and catastrophic transitions, progress, lane error,
  speed and actual transition counts; report all arms and lineages.
- Reuse the 27 consumed development scenario IDs. Archive the full evidence,
  not just success rates. No best seed choice or promotion.
- New training jobs run on real MetaDrive 0.4.3 with the same environment
  and teacher as R1-03. No native fallback. Existing trainer has no resume;
  a failed arm is retained and cannot count as complete. Archive retention 90 days.

After completion, compare standard and mixed scaling before any fresh R1
selection. Explicit future risk prediction, formal generalization on fresh
scenes, ScenarioNet and visual transfer remain open. The historical v4.2
protocol and R1 validation/release domains are unchanged. Simulation only.


## Verified completion receipt — run 46142768852
All 15 new arms, six archived 60-episode controls, both OS unit jobs and the aggregate passed. Matrix artifact 15263812327, ZIP SHA-256
`b374dbdb89e1d967446fb108e549f29bba3f14ef61788ae92acfb614e05a54c4`.

| Training mode | Episodes / lineage | Capability success | Interaction success | Interaction collision | Interaction offroad | Interaction catastrophic | New training transitions (3 lineages) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Standard | 15 | 42/45 | 19/36 | 11 | 6 | 17 | 18,615 |
| Standard | 60 | 43/45 | 24/36 | 7 | 5 | 12 | 74,613 |
| Standard | 150 | 42/45 | 24/36 | 6 | 5 | 11 | 189,873 |
| Standard | 300 | 43/45 | 27/36 | 5 | 4 | 9 | 378,362 |
| Mixed | 60 | 43/45 | 28/36 | 5 | 3 | 8 | 78,555 |
| Mixed | 150 | 44/45 | 30/36 | 3 | 3 | 6 | 198,873 |
| Mixed | 300 | 44/45 | 31/36 | 2 | 3 | 5 | 396,106 |

The mixed 300-episode arm is the strongest arm in this predeclared R1 development ladder. Relative to mixed-60 it adds 3 interaction successes, removes 3 collisions and 3 catastrophic failures, with 5.04× the collected transitions. The 150→300 increment is smaller (+1 success, −1 collision, −1 catastrophic), indicating diminishing returns. Standard-300 reaches 27/36, below mixed-300 at 31/36. This is a data-plus-compute scaling experiment, not fixed-compute sample efficiency and not final generalization.

The three mixed-300 lineage transition counts are 133,501 / 131,361 / 131,244 (396,106 total), matching the historical SOTA reference exposure ledger. The full end-to-end R1 interaction budget must also include the PPO base, capability BC and curve DAgger stages; see `docs/AUTODRIVE_R1_CORE_ROADMAP.md`.
