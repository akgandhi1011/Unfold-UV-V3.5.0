# Offline seam-quality and worker regression tests

The tested component is **C++ seam planning only**, not 3ds Max's UV solver.

```powershell
python -m pip install numpy scipy
python -I tests/fixtures.py
python -I tests/test_distortion.py
python -I tests/run_regression.py dist/RotateUV_AutoSeam.exe
python -I tests/run_regression.py dist/RotateUV_AutoSeam.exe --asset C:/local/private_tri.obj
python -I tests/sweep.py C:/local/v35_worker.exe dist/RotateUV_AutoSeam.exe
python -I tests/diagnose.py tests/fx/torus.obj tests/fx/torus.seams
```

**Fixture set (10)**: cube, cylinder, hollow tube, torus, sphere, lathe, chamfer box (V3.5 baseline), plus synthetic annulus, compound mesh and conical cap. Generated OBJ files go into the ignored `tests/fx` directory. A private OBJ is never copied into the public repository or CI.

**Quality checks:** seam count, face-connected UV chart count, disk topology (Euler χ=1 and one boundary component), LSCM inversion/flip count and scale-invariant stretch; worker protocol, seam-edge validity, no redundant open-boundary seam output, repeat-run determinism, malformed input rejection.

**Important limitations:** The LSCM evaluator uses two pins and is not native Unfold3D. It can report strong distortion or a different flip count even when Unfold3D subsequently improves the layout. The `non_disk` check is topological and assumes an ordinary manifold mesh. Treat the score as an offline regression metric, **not** a replacement for visual verification in 3ds Max. The `run_regression.py` command enforces flip=0 on the **ten procedural fixtures only**, not on optional production assets.

`tests/measure_uv.py` reads an OBJ that already has UVs for offline comparison; it does not run Max's solver. `tests/diagnose.py` and `tests/sweep.py` have no hardcoded author paths.

## V3.8 numeric quality gate

```text
python -I tests/test_curvature_relief.py path/to/RotateUV_AutoSeam.exe
python -I tests/compare_curvature.py path/to/RotateUV_AutoSeam.exe private_tri.obj
```

The conical cap is a manifold open disk with strong intrinsic angular defect at
its tip. The seam engine's older disk-topology checks alone leave it uncut and
LSCM stretch is ~2.10; V3.8 opens the tip with two edges and the LSCM proxy
returns ~1.00. The comparison script uses one EXE and V3.8's
`--no-curvature-relief` flag to get the original planning results. It never
uploads the provided geometry. Live Max UV quality must be checked separately.


## Stage 2: segment-independent rounded-box recognition

Generate exact N-segment quarter-fillet rounded boxes in pure Python; each has 6 planar faces, 12 fillet bands and 8 spherical corner patches:

```text
python -I tests/fixtures.py
python -I tests/test_surface_recognition.py path/to/RotateUV_AutoSeam.exe
```

Checks N=1,2,3,5,8,16,32; rotation/translation, uniform-scale 0.1/10 and different triangulation. Also verifies closed-manifold topology and the diagnosis flag is seam-output-neutral. Use optional `--baseline-worker path/to/V3.8-worker` to assert byte-identical seam output against the V3.8 worker. **This is geometry-recognition testing, not a UV-quality benchmark.**

## Stage 3: actual resolution-independent rounded-box seam networks

Compile the worker (GCC/Clang locally or via GitHub Actions MSVC on Windows), then:

```text
python -I tests/fixtures.py
python -I tests/run_regression.py path/to/RotateUV_AutoSeam.exe
python -I tests/test_surface_recognition.py path/to/RotateUV_AutoSeam.exe
python -I tests/test_stage3_seams.py path/to/RotateUV_AutoSeam.exe
python -I tests/test_curvature_relief.py path/to/RotateUV_AutoSeam.exe
python -I tests/test_distortion.py
```

The **Stage 3** test validates 56 cases = seven exact quarter-fillet counts multiplied by eight variants (untransformed, rotated/translated, alternate triangulation, scaled down, scaled up, mirrored with corrected winding, rectangular and shuffled faces). It verifies `RUVSEAM 1`, six connected topological disks, twelve seam curves joining eight corners, invariant selected edges under poses/triangulation and bounded 3-D seam-curve drift across tessellations. Offline LSCM and topology are additionally evaluated on 12 base/rectangular boxes. `--no-rounded-box-seams` must restore original Stage 2 routing on high-segment boxes. For extra proof, supply `--baseline-worker path/to/Stage2-worker` to compare the disabled results exactly.

**Do not supply `--baseline-worker` to the historical `test_surface_recognition.py` when running the new Stage 3 worker.** That script's optional comparison specifically demands that the seam output remain unchanged, which Stage 3 now intentionally violates. The Stage 3 test replaces that comparison by checking the explicitly disabled path.

No installed 3ds Max, proprietary UV solver or other Windows native setup is used by these Python tests; the stage-3 quality numbers are conservative offline diagnostics, not in-application guarantees.


### Stage 3.1 mapping tests
`python tests/test_stage31_mapping_contract.py <worker>` tests 10 procedural rounded boxes.
`python tests/test_stage31_mapping_contract.py <worker> --obj-zip <private-OBJ-ZIP>` validates six private samples without committing them to the repository.
An intentionally permuted UV vertex-index scenario verifies that a broken index relationship is detectable, not silently accepted as a complete seam network.
