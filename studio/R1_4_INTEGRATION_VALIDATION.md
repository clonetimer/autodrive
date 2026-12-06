# AutoDrive Studio R1.4 integration validation

This document records the validation boundary for PR #73.

## Product scope

- Custom experiments use the independent `r1_studio_custom_request_v1` request schema and are marked `exploratory_noncanonical`.
- Canonical R1 v4.2 benchmark and four-method comparison requests retain their frozen contracts and settings.
- Per-episode map files are identified and SHA-256-bound; replay must preserve the exact episode map and recorded frame diagnostics.
- Lane topology, lane-local gap/TTC, State v5 and LC-2 decisions are diagnostic/advisory records only.

## Required CI

1. Windows and Linux contract tests.
2. Scene capture tests and real MetaDrive HTTP capture.
3. P2 archive replay and browser tests.
4. Installed product acceptance, including custom request bounds, custom run persistence, provenance, lane diagnostics and replay event text.
5. P3 live-view contracts and real browser regression where applicable.

## Local commands

```powershell
python -m unittest discover -s studio -p "test_contract.py" -v
python -m unittest discover -s studio -p "test_scene.py" -v
python -m unittest discover -s studio -p "test_lane_change_diagnostics.py" -v
python -m compileall -q studio
```

## Explicit non-claims

- LC-2 uses screening thresholds, not safety limits.
- LC-2 decisions have `execution=not_executed`; no steering/throttle control is issued.
- Lane-index transitions are not proof of a completed lane-change maneuver.
- No R1 v4.2 weights, canonical seeds, reserved data, or SOTA evaluation protocol are changed.

## Merge gate

Do not merge or publish the Windows EXE until the Actions runs on the exact PR head pass, the installed-product failure is resolved, and Windows package acceptance is reviewed.
