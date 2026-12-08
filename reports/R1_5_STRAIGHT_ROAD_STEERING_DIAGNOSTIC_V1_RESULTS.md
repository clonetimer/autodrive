# R1.5 straight-road steering response — v1 measured results

Run: 48009332778  
Artifact: 16144542823  
Artifact ZIP SHA-256: `0f0e202334b98a8f3dec6bc52f5c3eb04294fa28b3f8ca904782859e0153f0d2`  
MetaDrive 0.4.3, map `SSSSSSSS`, exploratory seed 59103, traffic 0, +0.2 longitudinal, 8-step warmup, 48-step nominal probes.

| Steering | Samples | Median lateral displacement | Final displacement | Median speed | Off-road |
|---:|---:|---:|---:|---:|---|
| +0.08 | 36/48 | -0.095960 m | -0.512744 m | 1.610 m/s | yes |
| -0.08 | 48/48 | +0.184597 m | +1.209104 m | 1.975 m/s | no |
| +0.16 | 27/48 | -0.106924 m | -0.467759 m | 1.332 m/s | yes |
| -0.16 | 48/48 | +0.367060 m | +2.372913 m | 1.968 m/s | no |
| +0.24 | 23/48 | -0.118745 m | -0.467415 m | 1.204 m/s | yes |
| -0.24 | 48/48 | +0.545009 m | +3.445767 m | 1.957 m/s | no |

## Interpretation

The directional asymmetry persists on the straight-map configuration, so S-curve curvature alone does not explain it. However, the probe uses MetaDrive's default spawn lane; all traces show lane ID index 0 at initialization. This is potentially a boundary-lane spawn, making one steering direction point toward the road edge while the other points inward. The current v1 report did not record the route lane roster or initial lane index/offset explicitly, so it cannot distinguish actuator asymmetry from a one-sided boundary condition.

Therefore do not infer a universal steering actuator defect or change the sign again. The corrected LC-3 negative-feedback law remains source-level only. Next v2 diagnostic records the initial lane index within the navigation reference lane roster, total reference lane count, adjacent lane availability, and initial lateral coordinate. Only after confirming a central spawn (or explicitly paired mirrored spawn lanes) can a symmetric actuator comparison be interpreted.

This v1 evidence is immutable. No gain, threshold, seed or formal SOTA protocol change; no LC-3 execution or release.
