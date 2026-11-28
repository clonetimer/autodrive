# SOTA-R1 final evaluation protocol (plan-only freeze)

## Purpose
Prepare one common final evaluation domain for all candidates after the training roster, model hashes and analysis script are frozen. This document and its plan generator do **not** run MetaDrive or access model outputs.

## Sealed scenario design
The source of truth is `SPLITS["sota_final"] = (65000, 65599)` in `src/scenarios/generator.py`.

- Capability suite: 5 stages × 60 seeds = 300 scenarios, seeds 65000–65299.
- Interaction stress suite: 4 stages × 75 seeds = 300 scenarios, seeds 65300–65599.
- Total: 600 unique scenario seeds, each used exactly once per candidate evaluation.

Stage definitions mirror the existing capability and interaction suite builders:
- capability: curve tracking, ramp merge, bottleneck yield, intersection yield, dense progress;
- interaction: ramp merge stress, bottleneck stress, intersection stress, dense progress stress.

## Paired analysis
Every frozen candidate must use the same 600 seeds and stage definitions. Preserve all three independently trained lineages. Report stage-level and aggregate outcomes for success, collision, offroad, catastrophic failure, route completion, speed, stall fraction, jerk RMS and inference p95. Pair outcomes by scenario seed and use a 95% bootstrap interval clustered by scenario seed. Retain every lineage and failure; no best-seed selection and no model/hyperparameter changes after the first final result is observed.

## Execution gate
Before final execution, freeze:
1. candidate roster, method labels, training budget and lineage;
2. exact model/checkpoint SHA-256 and source artifact provenance;
3. code commit and dependency manifest;
4. evaluation script and statistical analysis implementation;
5. report schema and comparison contrasts.

The plan-only generator `scripts/sota_final_protocol.py` enumerates the seed manifest and asserts the exact 600-seed partition. It does not instantiate MetaDrive, load a model, or execute an episode. Final execution remains explicitly sealed until authorization after the 200k budget experiments and candidate roster review.
