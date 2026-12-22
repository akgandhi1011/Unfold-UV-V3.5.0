# V3.8.0 — Curvature-relief seam optimization (2026-12-22)

- **Real seam-planning change:** after V3.7's established geometry-specific
  planning and disk-topology repair, detect concentrated **interior Gaussian
  curvature** on the cut-mesh charts (angular defect). Where appropriate,
  connect the singularity to an existing chart boundary via a short edge path.
  A candidate is accepted only when it leaves one topological disk chart.
- Geometry-specialized paths (cylinder/torus/sphere/lathe/hard-surface/etc.),
  UV solver, `RUVSEAM 1` output and the main MAXScript are unchanged.
- `--no-curvature-relief` provides exact V3.7 planning for A/B comparisons.
- New conical-cap fixture: V3.7-equivalent = 0 seams and max LSCM stretch
  2.0998; V3.8 = 2 seams and 1.0000, while chart count remains 1.
- Earlier reference sample (triangulated privately with face-fan): V3.7-equivalent
  532 seams / 41 charts / max LSCM 120.0561 / 66 flips; V3.8 572 seams /
  41 charts / max LSCM 13.2864 / 4 flips. Zero non-disk charts in both.
- All nine previous reference fixtures retain identical seams; the new tenth
  fixture checks a genuine measurable improvement. C++ compiled with GCC,
  offline Python regression passed. Windows MSVC and 3ds Max runtime testing
  are still required.
- Curvature is a proxy, not a direct Unfold3D evaluation; the small cutoff
  (0.30 rad), path-length cap (16 edges) and disk gate are conservative
  heuristics. Additional seams may be undesirable on some models.

# V3.7 GitHub-ready packaging correction (2026-12-22)

- **Seam engine unchanged:** `src/autoseam_worker.cpp` is byte-identical to the uploaded V3.7 source.
- Fixed `tests/run_regression.py` checking V3.6 when worker reports V3.7.
- GitHub Actions now includes `UnfoldUV_Distortion.ms` and `DISTORTION.md` in its artifact and triggers; added full protocol/input/determinism regression plus distortion numeric tests before uploading artifact.
- MAXScript distortion report now counts UV-collapse as severe distortion; reversed orientation no longer described as proof of overlapping UVs.
- Experimental viewport display now uses a VertexPaint state with per-face colours instead of editing source mesh vertex-colour data. Requires 3ds Max runtime validation.
- `tests/distortion_reference.py` handles collapsed UV triangles, added `tests/test_distortion.py` for positive/mirrored/collapsed cases.

# Changes

## V3.7.0 - UV distortion analysis, plus CI correctness fixes

Built on the V3.6 worker, which is adopted unchanged apart from the version
string: its OBJ input validation is a real improvement and its seam output is
byte-identical to V3.5 on all 9 fixtures and on the production asset, verified
by direct comparison.

**New: UV distortion analysis** (`UnfoldUV_Distortion.ms`, see `DISTORTION.md`).
Per-face stretch, area ratio and shear from the 3D->UV Jacobian's singular
values, scale-normalized so a correct unwrap reads 1.000 at any atlas size.
Report, "select worst N faces", and a blue/green/yellow/red viewport colour ramp
with flipped faces in magenta. The math is validated by a Python twin
(`tests/distortion_reference.py`) against reference geometry; the MAXScript
bindings still need a run inside 3ds Max.

**Two CI defects fixed, both found in review:**

- The Windows artifact was uploaded BEFORE the quality gates ran, so a failing
  regression still published a package. Upload now runs last.
- `.gitignore` carried both `*.obj` and `tests/assets/*.obj`, so the
  production-asset gate could never see a committed mesh and silently passed on
  nothing - worse than having no gate. A `!tests/assets/*.obj` negation now lets
  assets be committed, verified against real git, and the gate emits a GitHub
  warning annotation when it finds none.
- The fixture list in CI was hard-coded and broke when V3.6 renamed `washer` to
  `annulus`. CI now derives the list from whatever `fixtures.py` writes, so
  renaming or adding a fixture cannot silently drop it from the gate.


## V3.6.0 — Corrected GitHub build and regression-ready source

- **Preserved V3.5 seam generation without heuristics changes:** baseline fixture and supplied production-geometry seam outputs are identical (verified with local GCC builds). The V3.5 disk-topology repair remains intact.
- **Defensive OBJ validation:** invalid/out-of-range vertex and UV indices, nonfinite coordinates, repeated triangle indices and zero-area triangles now fail cleanly before topology processing.
- **Consistent V3.6 branding:** `--version`, GitHub workflow label, expected binary version, CI artifact name, README and stale V3.4 install warning.
- **Portable regression tools:** removed hardcoded `/home/claude/bench` paths in sweep and diagnose commands.
- **More test coverage:** 7 canonical primitives + synthetic annulus and compound assembly; deterministic protocol and geometry-edge checks; 10 intentionally malformed OBJ cases; relative negative OBJ index case.
- **CI release gating:** artifact uploads only after compiler, version, offline chart quality and invalid-input checks pass; writes `CI_VALIDATION.txt`.
- **Private production models intentionally excluded** from public repository. An optional `--asset /path/to/triangulated.obj` regression mode runs offline on private geometry.
- **No changes** to UV solver, packing, pinning, texel density, or other MAXScript tool logic; no claim of improved stretch relative to V3.5.

## V3.5.0 — Disk-topology repair + offline seam-quality harness

- Restored `enforceDiskRegions` and `regionCutTopology` cut-mesh topology evaluation.
- Reduced five non-disk charts on the supplied production asset to zero in the earlier development evaluation.
- Preserved seam results on seven canonical primitives.
- Added an initial offline LSCM evaluator. Its distortion is a relative proxy and not Max Unfold3D output.

## V3.4.0 — Clean one-worker repository

- Removed the external UV flattening EXE; only `RotateUV_AutoSeam.exe` proposes seam edges.
- Apply resets old UV splits before remapping the proposed geometry edges onto new UV topology.
- Native Max `Unfold3DSolve()` / `Unfold3DOptimize()` run after applying seams.
- Consolidated seam presets into one Professional Minimal Seams policy.
- Preserved protocol `RUVSEAM 1`.
