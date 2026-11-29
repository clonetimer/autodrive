# R1 v4.3 candidate — direction-aware GPL gate

## Scope
This is a candidate-only artifact format. The PPO checkpoint and v3.2 curve adapter remain frozen. The v4.2 longitudinal residual remains the incumbent and is not overwritten.

## Change
The v4.3 gate receives ten additional features derived only from the current 62-D policy-visible observation:
- front/rear presence and closing counts;
- minimum front/rear longitudinal gap;
- minimum front/rear time-to-contact proxy;
- maximum front/rear closing speed.

The proxy uses the ego-to-road heading error to rotate relative neighbour position/velocity into road-tangent coordinates, and a short lateral sweep to exclude clearly non-overlapping adjacent traffic. It is explicitly approximate; it is not the simulator's authoritative TrafficRisk and is not a rule-based controller.

The residual head and action mapping are unchanged. Steering remains an exact structural pass-through. The new gate weights are initialized so all ten new feature weights are zero and the original v4.2 gate weights/bias are copied. Therefore, before fine-tuning, v4.3 must reproduce v4.2 outputs exactly.

## Next training experiment
The next stage will train three variants from the same original v4.2 initialization and the same three cumulative mixed-300 DAgger rounds:
1. direction-aware gate only;
2. brake-tail asymmetric loss only;
3. both changes.

All variants will use the original 40-epoch-per-round schedule, same batch size and learning rate, same training-seed split, and zero new expert queries/environment interactions. The brake-tail loss will penalize a candidate that is more than 0.1 less negative than the teacher on teacher-positive, front-closing samples whose target action is below -0.5. This is an explicit diagnostic treatment, not a new safety guarantee.

The original v4.2 model is the frozen control. New evaluation uses the reserved development cohort 66000–66026 (15 capability and 12 interaction seeds) across all three lineages. Previous failure seeds are diagnostics only. Final reserve 65000–65599 remains sealed.

## Status
This PR adds the candidate architecture, loader, and unit tests only. It does not train weights, run MetaDrive evaluation, or promote a candidate. Those steps are a separate, budget-matched experiment.
