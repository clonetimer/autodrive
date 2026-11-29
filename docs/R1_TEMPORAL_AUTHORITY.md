# R1-04A/05A: temporal traffic context and no-neighbor authority

## R1-03 receipt
Actions 46131274369 all nine real arms and aggregate succeeded.
Matrix artifact 15258612572, ZIP SHA-256
24d78ebe987130616480dbceafa19084521931e58becf19bed2c20724e4d23be.
CRC verified. Standard vs mixed vs adaptive at 60 episodes:
standard-capability success 43/45,43/45,41/45; interaction success
24/36,28/36,26/36. Mixed baseline raw curve: 41/45,17/36.
Mixed interaction catastrophic 8/36 vs baseline 19/36. Mixed standard
collision 0/45, offroad 1/45; not a release result.
All three mixed lineages reported: capability 14/15,14/15,15/15;
interaction 10/12,9/12,9/12.
Mixed collected 26423+26646+25486=78555 transitions, with 16811
no-visible-neighbor steps and 1971 no-visible-neighbor teacher braking
requests (~11.72% of those steps), confirming a structural imitation
limit under hard presence gating. Does not prove causality of failures.
The consumed development domain includes 27 unique scenario IDs; no formal
holdout access. Active sampling did not win. The originally planned 15/60/150/300
standard and 60/150/300 mixed sweep subsequently completed in run 46142768852;
see docs/R1_SCALE_SWEEP.md for the full receipt.

## Matched factorial comparison
C0: original GPL architecture; T: temporal neighbor set encoder; E: independent
empty-neighbor learned authority; TE: both. Three archived source lineages,
same original initialization seed per lineage; 12 arms. Freeze exactly the
three cumulative mixed-collection datasets per lineage, verify NPZ/JSON and
dataset fingerprints, use original 40 epochs per round and original supervised
objective. New architectures share initial common weights with C0.
The temporal set attention is independent of slot order in each frame; a GRU
summarizes recent frames. It does not track specific vehicle identities or
predict individual future trajectories. E uses distinct supervised gate heads
on present and absent contexts, no unconditional permission or hand-coded
runtime braking. Frozen steering is exact pass-through. No simulator geometry
or rule controller in the inference model. No modification to v4.2 artifact or
evaluator protocol. Separate R1 format and isolated real evaluation entry.
Refit on identical previously collected data is a controlled representation
comparison, not new on-policy DAgger training. Compare C0/T/E/TE and archived
mixed incumbent on paired raw development capability/interaction, retain all
three lineages and all failures. No best seed selection or promotion.
Next: explicit future risk/occupancy forecast supervision and constrained
residual PPO if the architecture comparison warrants them. Final R1 validation
and release domains remain sealed. Simulation research only.


## Subsequent R1 scale result
The full scale sweep is complete, not open. Mixed-300 achieved 31/36 interaction
successes (2 collisions, 3 offroad, 5 catastrophic) versus mixed-60 at 28/36.
No T/E/TE architecture variant was promoted; the matched ablation results remain
negative. Current R1 development priorities are full-pipeline resource accounting
and failure-driven diagnosis, not another generic temporal-context variant.
