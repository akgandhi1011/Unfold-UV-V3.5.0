# V3.8 validation results (offline — NOT 3ds Max)

The local GCC x64 build passed all ten geometric fixtures and invalid-input
regressions. The nine pre-existing fixtures produce byte-identical `SEAM`
outputs between V3.8 and V3.7. The tenth, `conical_cap`, passes a numerical
A/B test of measured offline two-pin LSCM stretch.

| Test | With curvature relief disabled (V3.7 equivalent) | With V3.8 relief |
|---|---:|---:|
| Synthetic conical cap seam edges | 0 | 2 |
| Cone charts / non-disk charts | 1 / 0 | 1 / 0 |
| Cone max LSCM stretch | 2.0998 | 1.0000 |
| Earlier sample seam edges | 532 | 572 |
| Earlier sample charts / non-disk | 41 / 0 | 41 / 0 |
| Earlier sample max LSCM stretch | 120.0561 | 13.2864 |
| Earlier sample mean LSCM stretch | 1.2854 | 1.1899 |
| Earlier sample LSCM flips | 66 | 4 |

The comparison sample is not in this ZIP. Its original OBJ used quads/ngons;
we triangulated it by fan for the benchmark only. The production `.max`
scene's final native Unfold3D result is **not verified**. The reference
result's own measured UVs are a separate target and not used by the planner.

## Re-run on your triangulated private model

```text
python -I tests/fixtures.py
python -I tests/run_regression.py RotateUV_AutoSeam.exe --asset private_tri.obj
python -I tests/compare_curvature.py RotateUV_AutoSeam.exe private_tri.obj
```

Only the `tests/assets` fixtures that you deliberately commit are available in
public CI. An empty directory generates a warning, not fake coverage.

---

## Earlier V3.7 historical validation

# Validation report — RotateUV Professional V3.6.0

This report documents checks executable in a Linux evaluation container using **GCC 14.2**, `numpy 2.3.5`, and `scipy 1.17.0`. It is **not** a claim that the binary has already compiled under Microsoft Visual C++ or passed interactive 3ds Max testing. The GitHub Actions workflow will do the MSVC build and its own offline regression checks.

## Confirmed unchanged V3.5 seam plans

Comparison using the supplied V3.5 repository and the V3.6 source, both compiled locally:

| Model | V3.5 seams | V3.6 seams | Identical `.seams` output |
|---|---:|---:|---|
| Cube | 10 | 10 | Yes |
| Cylinder | 49 | 49 | Yes |
| Hollow tube | 100 | 100 | Yes |
| Torus | 36 | 36 | Yes |
| Sphere | 12 | 12 | Yes |
| Lathe | 104 | 104 | Yes |
| Chamfer box | 7 | 7 | Yes |
| Supplied current-result production geometry (triangulated) | 532 | 532 | Yes |
| Supplied desired-result production geometry (triangulated) | 531 | 531 | Yes |

The V3.6 changes here are versioning, OBJ preflight validation, documentation and CI/test reliability. The planner's heuristics and V3.5 repair algorithm are unchanged.

## Offline quality checks on the V3.6 build

| Fixture | Seams | Charts | Non-disk | LSCM flips | Maximum LSCM stretch |
|---|---:|---:|---:|---:|---:|
| Cube | 10 | 4 | 0 | 0 | 1.0000 |
| Cylinder | 49 | 3 | 0 | 0 | 1.0000 |
| Hollow tube | 100 | 4 | 0 | 0 | 1.0000 |
| Torus | 36 | 1 | 0 | 0 | 2.6585 |
| Sphere | 12 | 1 | 0 | 0 | 6.4153 |
| Lathe | 104 | 6 | 0 | 0 | 1.0000 |
| Chamfer box | 7 | 1 | 0 | 0 | 1.0000 |
| Synthetic annulus | 1 | 1 | 0 | 0 | 1.0000 |
| Synthetic compound asset | 96 | 9 | 0 | 0 | 2.6585 |
| Current-result private production geometry | 532 | 41 | 0 | 66 | **120.0561** |

10 malformed OBJ cases were rejected without output, and valid relative-negative vertex indices were accepted. The regression test verifies the worker's deterministic file output and validates all seam records against actual triangulated geometry edges.

### Interpretation

The **private production asset remains badly distorted in the LSCM offline proxy**; no claim is made of higher UV quality than V3.5. It also has 66 LSCM orientation flips, while the procedural fixtures have none. Max Unfold3D performance must be measured separately using actual UV output. This conservative release is a safe reproducible baseline for the next distortion-aware development phase.
