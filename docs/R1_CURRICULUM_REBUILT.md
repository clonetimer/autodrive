# R1-03R: curriculum comparison on rebuilt research lineages

## Actual reconstruction receipt
Run 46129461060 passed all three source lineages (101,202,303) and matrix audit.
Each actually executed 32768 PPO world steps; BC collected 8577 transitions per lineage;
curve DAgger collected 4962 / 4971 / 5024 transitions.
Raw base vs base+curve on shared development scenes:
- standard: 11/45 -> 41/45 success; offroad 31/45 -> 1/45; collision 3/45 -> 3/45.
- interaction: 2/36 -> 17/36 success; offroad 21/36 -> 7/36; collision 13/36 -> 12/36.
- Per-lineage standard 14/15,13/15,14/15 and interaction 4/12,7/12,6/12.
27 unique evaluation scenarios repeated across source lineages, not 81 independent scenarios.
Historical v3.2 weights not recovered; historical and R1 holdouts remain unopened.

Run 46129877269 passed execution of the 2x2 pilot coverage comparison:
all four arms 0/5 standard and 0/4 interaction success. Full episodes increased
high-turn samples from 0 to 220 (50% teacher) and 208 (100% teacher), and
improved route completion versus short prefixes. No pilot promotion. Different
data/compute exposure and weak longitudinal baseline limit interpretation.

## Next controlled experiment
Use the three research pairs with exact SHA-256 pins, not pilot or historical weights.
Each source lineage has three matched arms (standard, mixed, adaptive) and
one common adapter initialization per lineage, total 9 arms x 60 collected
episodes (540 total). GPL architecture, teacher, epochs and optimizer identical.
Use preexisting R1 train domain only, same 27 already-consumed development cases
per arm, paired with archived raw curve baseline. No best seed selection.
No original v4.2 hash gate change; rebuilt preflight is explicitly separate.
The audit records no-visible-neighbor teacher correction/brake and hard gate
imitation error floor, as descriptive training diagnostics, not causal failure claims.
Fixed scenario budget does not guarantee identical transition or compute count.
The experiment only tests curriculum at 60 episodes, not the full scale sweep.
No candidate promotion until a later frozen fresh evaluation and non-regression gate.
