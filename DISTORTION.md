# UV Distortion Analysis

The feature both reviews agreed to prioritise. Implemented in MAXScript, not in
the C++ worker — the worker generates seams, while the MAXScript has the UV
coordinates after unfolding, which is where distortion can actually be measured.

## Files

| File | Role |
| --- | --- |
| `UnfoldUV_Distortion.ms` | the feature: report, face selection, viewport colours |
| `tests/distortion_reference.py` | a Python twin of the same math, for validation |

## Entry points

```
UnfoldUV_DistortionReport()     -- measure and summarise
UnfoldUV_SelectWorstFaces count:20    -- select the 20 worst faces in the UV editor
UnfoldUV_DistortionColors()     -- write viewport vertex colours
UnfoldUV_DistortionClear()      -- remove the colour display
```

Load the `.ms`, then call from the Listener or wire the four calls to buttons.
`UnfoldUV_DistortionColors()` adds a temporary `VertexPaint` modifier named
"UV Distortion Preview" and paints through `AcquirePaintState` / `SetFaceColor` /
`ApplyPaintState`, rather than writing directly to underlying mesh colour maps.
For safety it refuses to display on non-triangulated or face-index-mismatched
meshes. `Clear` removes the preview modifier. The preview is **experimental**;
report/select should be tested first in 3ds Max. Test on a copy of your scene.

## The metric

Per triangle, build the 2×2 Jacobian **J** of the map from an isometric frame in
the triangle's own plane to its UVs, and take its singular values σ₁ ≥ σ₂:

| Quantity | Formula | Meaning |
| --- | --- | --- |
| stretch | `max(σ₁, 1/σ₂)` | 1.0 = isometric |
| area ratio | `σ₁·σ₂` | >1 stretched, <1 compressed |
| shear | `σ₁/σ₂` | 1.0 = conformal, angles preserved |

Everything is divided by the atlas's optimal uniform scale first, so a correct
unwrap reads **1.000 whatever size it was packed to**. Skipping that step makes
a small shell report enormous distortion for no reason — it is the single
easiest thing to get wrong here, and it was wrong in an earlier draft of the
harness in this repository.

## Colour ramp

Driven by measured area ratio, never by island size.

| Colour | Condition |
| --- | --- |
| Blue | compressed (ratio < 1) |
| Green | near uniform (ratio ≈ 1) |
| Yellow | moderate stretch (ratio ≈ 2) |
| Red | severe stretch (ratio ≥ 5) |
| Magenta | reversed UV orientation; could be intentional mirroring, NOT proof of overlap |

## Validation

MAXScript cannot run outside 3ds Max, so `tests/distortion_reference.py`
implements the identical math and was checked against reference geometry:

| Mesh | faces | max stretch | mean | flipped | area > 2× |
| --- | ---: | ---: | ---: | ---: | ---: |
| reference "desired" result | 4,437 | 3.3480 | 1.0980 | 0 | 0.5% |
| known-bad result | 4,383 | 7.6 × 10⁸ | 573,983 | 1,398 | 63.5% |

An independently written measurement (`tests/measure_uv.py`) agrees exactly on
the good mesh — max 3.3480, mean 1.0980, zero flips — from a separate code path.

Worst faces on the bad mesh come out deep blue at ratio ≈ 0.000: their UV area
has collapsed to nothing. On the good mesh the worst faces are mild teal at
ratio 0.64. That difference is exactly what the artist needs to see.

```
python3 -I tests/distortion_reference.py result.obj --faces 10
```

## Status

**The algorithm is validated. The MAXScript bindings are not.** No part of
`UnfoldUV_Distortion.ms` has been executed inside 3ds Max. It uses only API calls
already proven elsewhere in `Rotate_UV_PRO_NATIVE_UNFOLD_V2.ms`
(`numberPolygons`, `numberPointsInFace`, `getVertexIndexFromFace`,
`getVertexGeomIndexFromFace`, `getVertexPosition`, `selectFaces`) plus
`snapshotAsMesh` for 3D positions, which works for any geometry type rather than
Editable Poly alone.

Test the report first, then face selection, then preview colours on a saved
copy of a simple triangulated object. Preview colour bindings are not verified
in 3ds Max in this environment. The report now records zero-UV-area faces as
high distortion (finite cap `1e9`) instead of silently dropping them.

The labels "flipped" in historical offline reports mean **negative UV
orientation**, not verified UV triangle overlap. Mirror-reversed UVs can be
perfectly valid.
