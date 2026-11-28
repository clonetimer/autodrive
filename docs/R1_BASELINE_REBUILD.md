# R1-01R: baseline reconstruction after historical weights were lost

The user confirmed the original delivery ZIP is unavailable. The two uploaded
files are MetaDrive 0.4.3, not project checkpoints. Local inspection found:
- assets.zip SHA-256 4f0da9f5143a1258131c5b55f77bdf170c0f9bce8a9f18dd41b3678df779eac9;
  152 files, ZIP CRC passed, 7 local glTF references resolved, version 0.4.3.
- official PyPI wheel SHA-256 c6f8a42baac939a0af53a8e1cd9d48ec2bf0051917e7c19083e156a6506493d9;
  CRC passed, Requires-Python >=3.6,<3.12. Installation in the available Python
  3.13.5 container was refused by pip. Network/DNS and binary dependencies
  are missing there.
- Neither archive contains historical .pt checkpoints.

## Change of plan
Historical v4.2 protocol and model hashes remain unchanged. Do not execute its
validation16/release19 with a replacement model. Its formal comparison is
blocked, not failed. The 93.3% v3.2 result is historical context only.

A new R1 reconstruction lineage is started: independent PPO (seeds 101,202,303)
-> privileged IDM full-action capability imitation -> curve DAgger -> frozen
new hash-bound pair -> raw development capability and interaction evaluations.
Both runtime assist layers disabled. PPO uses original train domain 0..999;
BC 55000..55999, curve 56000..56999, diagnostic evaluation 57000..57399.
Only the new development domain is exposed; R1 validation/release remain unopened.
The pilot is deliberately undertrained (2048 PPO steps, short BC and curve data).
Research mode uses 32768 steps and larger BC/curve budgets, three independent
source lineages. These are new experiments, not a recreation of old byte-identical
weights or a guaranteed improvement. Evaluate and report all three lineages
before freezing a baseline for R1-03; use fresh R1 validation/release only under
a separately frozen protocol. R1-03's historical-weight preflight is not relaxed
in this increment.

## Execution
Python 3.11, genuine MetaDrive 0.4.3 dependencies/assets, Linux runner.
```bash
python scripts/run_r1_rebuild.py --seed 101 --mode pilot --output experiments/r1_rebuild --execute
```
The GitHub workflow obtains public official assets and verifies exact hashes
against the user's supplied files before any simulation. It does not redistribute
the uploaded archives. Checkpoints and evidence are stored as CI artifacts
(90-day retention); download and archive externally to avoid another lost baseline.
No native fallback. The workflow is a real execution attempt, not a test result
until the completed report and logs are inspected.
