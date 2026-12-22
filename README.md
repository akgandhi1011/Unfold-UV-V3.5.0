# RotateUV Professional V3.8.0 — Geometry-Aware Seam Optimization

**Build:** GitHub-ready Windows x64 C++ worker. **Status:** Offline C++/Python
regression-verified; requires verification inside 3ds Max 2026/2027.

## What is actually new in V3.8

V3.8 retains all original V3.7 seam-classification and disk-topology repair
logic, then runs an **intrinsic-curvature relief pass**. Some disk UV charts still
stretch badly because concentrated Gaussian curvature lies at an interior vertex.
For those high-confidence cases, V3.8 finds a short seam route to the existing
chart boundary, checks that the resulting cut mesh is still **one disk chart**,
and only then adds the slit. It does **not** add UV islands by design, change
Unfold3D, or require new UI controls. Seams can increase to reduce distortion.

The algorithm is **a curvature/graph heuristic, not a UV solver**. It does not
compute actual LSCM or Unfold3D distortion in C++. Evaluate it on your own
models, not solely on our examples.

### Reproduced offline comparison

| Mesh (triangulated) | V3.7-equivalent | V3.8 | Notes |
|---|---:|---:|---|
| Cone seam edges | 0 | 2 | Single chart maintained |
| Cone max LSCM stretch | 2.0998 | 1.0000 | Exact conical developable surface |
| Cone flipped triangles | 0 | 0 | Neither has inverted chart faces |
| Earlier sample asset seam edges | 532 | 572 | 40 additional relief edges |
| Sample asset UV charts | 41 | 41 | No extra islands |
| Sample asset non-disk charts | 0 | 0 | Disk topology preserved |
| Sample asset max LSCM stretch | 120.0561 | 13.2864 | Offline two-pin LSCM proxy |
| Sample asset flipped LSCM triangles | 66 | 4 | Not native 3ds Max output |

The earlier sample asset is **not** distributed in this GitHub ZIP to avoid
publishing potentially private geometry. For the comparison, its polygonal OBJ
was triangulated by face fan while retaining original vertex indices; that
triangulation is only a test approximation. Input to the worker must be triangles.
Results may differ after Max's native Unfold3D solve. V3.8 is not guaranteed
better for every mesh, nor does it yet minimize seams globally.

**Direct A/B comparison with one EXE:**

```text
RotateUV_AutoSeam.exe mesh.obj before.seams --no-curvature-relief
RotateUV_AutoSeam.exe mesh.obj after.seams
```

The `--no-curvature-relief` option gives the original V3.7 seam plan while
keeping the same `RUVSEAM 1` protocol. Nothing needs to change in Unfold UV.

## Build the V3.8 EXE on GitHub

1. Back up your existing `RotateUV_AutoSeam.exe`.
2. Extract this ZIP and upload **all contents**, including `.github`, to the
   root of your GitHub repository. Do not upload an additional parent folder.
3. Commit, then open **Actions → Build RotateUV Professional V3.8 → Run workflow**.
4. Download artifact **`RotateUV-Professional-V3.8-Windows`** after all gates pass.
5. Replace **only** the existing `RotateUV_AutoSeam.exe` in the active Unfold UV
   installation folder. Keep your `.ms`, `.mse`, `.mcr`, icons and MZP unchanged.
6. Restart 3ds Max and test **Auto Seam → Analyze → Preview → Apply**, first on
   a backup model. New seams appear only on models whose geometry meets the
   curvature relief criteria.

The optional standalone `UnfoldUV_Distortion.ms` is included separately. It
is **not integrated** into Unfold UV and needs in-app runtime testing.

## Offline quality checks

```text
python -m pip install numpy scipy
python -I tests/fixtures.py
python -I tests/run_regression.py path/to/RotateUV_AutoSeam.exe
python -I tests/test_curvature_relief.py path/to/RotateUV_AutoSeam.exe
python -I tests/compare_curvature.py path/to/RotateUV_AutoSeam.exe path/to/private_tri.obj
```

V3.8's ten fixtures and the curvature-relief A/B benchmark must pass in GitHub
Actions before it publishes the artifact. Never commit proprietary geometry to
a public repository. `tests/assets` is optional; it is not populated here.

---

## Compatibility and file map

| File | Purpose | Replace in existing Unfold UV? |
|---|---|---|
| `src/autoseam_worker.cpp` | C++ seam-planning worker, source of V3.8 EXE | Build via GitHub |
| `.github/workflows/build-windows.yml` | Compiles MSVC x64 and runs 10 quality gates | No runtime use |
| `tests/*` | Regression fixtures, numerical LSCM evaluator and private-model A/B script | No runtime use |
| `Rotate_UV_PRO_NATIVE_UNFOLD_V2.ms` | Separate, historical Rotate UV MAXScript | **No** |
| `Rotate_UV_PRO_NATIVE_UNFOLD_V2.mcr` | Macro launcher for separate Rotate UV UI | **No** |
| `UnfoldUV_Distortion.ms` | Experimental standalone MaxScript analysis | **Not needed for EXE update** |
| `CHANGES.md`, `VALIDATION.md`, `DISTORTION.md` | Development and testing documentation | No runtime use |

**Protocol:** the worker continues reading a triangulated OBJ and writing
`RUVSEAM 1` with the same `COMPONENTS`, `FAILED_COMPONENTS`,
`UNMATCHED_TRIANGLES`, `POLICY PROFESSIONAL_MINIMAL_SEAMS`, `SEAMS`, `SEAM`,
and `END` records. Original V3.7 geometrical recognition and classification
paths are retained. The output can include more seam edges on a difficult mesh;
that is intentional when relieving significant curvature-induced stretching.

## Safety and limitations

- **Keep a backup of the V3.7 EXE** until tested in your specific 3ds Max
  installation. A successful GitHub build only verifies compilation and the
  configured automated tests; it does not replace malware assessment.
- The new relief pass selects short routes using the intrinsic angle deficit and
  the mesh's geometry-edge graph. It does not run Unfold3D internally or guarantee
  better results on every asset. More seams can be undesirable on some models.
- Do not replace `.mse`, `.ms`, `.mcr`, icons or MZP when testing the new worker.
- Only triangulated OBJ input is supported. Test valuable scene data on copies.
- `UnfoldUV_Distortion.ms` remains experimental and independent of this update;
  it has not been tested in a live 3ds Max session here.
- Windows MSVC build must be performed on GitHub Actions. The offline validation
  reported in this repository used GCC and a Python two-pin LSCM proxy, not
  Autodesk's native solver.
- The ten procedural fixture meshes are generated by the test harness. Your
  private model is **not included** in the ZIP, and should not be pushed to a
  public repository.

See `VALIDATION.md`, `tests/README.md`, `CHANGES.md`, and historical
`MAYA_PARITY.md` for more information.
