# R1-07A — bounded joint residual Lagrangian PPO

R1-06 run 46141026583 was still executing six P/L arms when this
increment was designed. Do not cancel, duplicate, or relabel those runs.
C0 development baseline: 43/45 standard and 29/36 interaction success;
interaction had four collisions and three offroad outcomes. Longitudinal
optimization might not resolve all lateral failures; this is a hypothesis.

## Matched experiment
Three independent C0 lineages, one new JL arm each (120 complete training
episodes in total). Compare with the pre-existing R1-06 L arms after all
finish, and with C0. Same frozen C0 model hashes, same 40 train scenarios
per lineage, reward/cost signals, discount/GAE, dual updates, optimizer,
four rounds and initialization for longitudinal actor and critics.
Steering uses a separate learned actor initialized from the original
actor's weights; no change to the original C0 stack. Cap normalized
steering residual at .04 and longitudinal at .25 via signed available
action slack. Both zero means initially give exactly the anchor action.
Steering sampling uses a separate seeded generator; longitudinal latent
noise stream matches L (where episode step counts overlap). Joint latent
likelihood uses sum of log probabilities; KL to zero residual sums axes.
Additional parameters and exploration dimension are part of the joint
treatment. Equal episode budgets do not equalize actual transitions or
compute. This is bounded joint residual learning, not end-to-end
fine-tuning of the base PPO policy.

Report both actor parameter changes and per-axis residual magnitudes,
training event costs, model hashes, raw deterministic evaluation on the
same already consumed 27 development scenario IDs. Evaluation never
uses RouteAssist or SafetySupervisor. Preserve all three lineages and
negative results; no selecting best seed. Do not compare against a
partial longitudinal matrix or claim constraint satisfaction from the
target budgets. A later matched comparison must use the archived L
results and episode keys (stage,seed,lineage), not independently count
the repeated scenario IDs. Both historical and R1 holdouts remain
unopened. This is simulation research only, never for real-vehicle control.
