# R1-01R development: curve support and teacher authority

Pilot archive 15257226937, run 46128977434, was inspected independently.
The IDM curve-training seed 55000 contributed 100 steps, maximum absolute
steering 0.0000042251; ramp 55001 contributed 6/100 steps above 0.05.
Curve adapter seeds 56000 and 56001 contributed 120 steps each; maximum
teacher steering 0.00757865 and 0.00432803, respectively. Neither had any
steps above 0.05, or successive preview-bearing differences above 0.05 rad.
Last observed route completion 0.167626 and 0.193789. These are diagnostic
thresholds, not requirements or evidence of a unique failure cause. The
short prefix has weak lateral support. All 18 pilot raw rollouts failed offroad.

## Paired exploratory 2x2
Use fixed pilot capability checkpoint (SHA pinned in launcher), not the
historical v2.8/v3.2 or in-flight research lineages.
For each of two teacher steering blends 0.5 and 1.0, collect full episodes
(up to scenario horizon 650/750) on identical curve and ramp scenarios:
58000..58002 / 58010..58012 (locally reserved R1 train seeds; disjoint
from all existing domains). Use identical privileged IDM longitudinal teacher
and no environment assist. Vary horizon by taking exactly the first 120 steps
of each episode vs full collected episode. No new simulator runs for the prefix.
Fit four CurveRouteAdapters with same initialization seed, architecture,
epochs and optimizer settings; scene-level holdout via existing fitter.
Full data yields more updates, so horizon effect includes data/compute.
Both factors are exploratory; the IDM longitudinal teacher is different from
the historical curve collector and common to all four arms. Record teacher
completion and failure, sample/turn/preview coverage, fitted metrics and
raw development capability/interaction results on previously consumed pilot
development domain only. No selection or release holdout access.
Do not attribute teacher-controlled performance to the learned policy.
Do not interrupt existing 3-seed research run, and do not promote the pilot.
