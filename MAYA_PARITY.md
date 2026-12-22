> **Historical V3.5 research note — not a V3.6 implementation checklist.**
> Claims about solver lineage and parameter exposure were not confirmed against
> Autodesk's version-specific MAXScript reference during this offline review.
> In particular, do **not** assume that Maya pinning and solver options are
> available as the same Max Unfold3D options. A non-disk chart is also not
> universally invalid, and LSCM proxy measurements do not predict Max results.
> Features suggested below (distortion display, pinning, UDIM, etc.) are **not
> implemented** in the V3.6 worker or unchanged MAXScript.

# Matching Maya's UV unfold — what is already done, and what is left

Every number below was measured in this repository, on the seven canonical
primitives and on the production asset. Nothing is estimated.

## 0. Scope of this document

This analysis was written against `Rotate_UV_PRO_NATIVE_UNFOLD_V2.ms` in **this**
repository. It is **not** a complete audit of the separate Unfold UV V5.x tool,
which already ships texel-density controls and packing of its own. Where an item
below says a feature is missing, read that as "missing from this repository's
MAXScript" and check it against V5.x before planning work.

## 1. The solver gap is already closed, and that changes the plan

V3.4 dropped the external unfold worker and calls `uv.Unfold3DSolve()` /
`uv.Unfold3DOptimize()`. That matters more than the changelog suggests.

Maya's modern unfold **is** Unfold3D — Autodesk licensed the technology from
Rizom-Lab, and it is the same engine behind the `Unfold3D` method in Maya's
`UV > Unfold`. 3ds Max's native Unfold3D is that same lineage. So the tool is
not running a weaker solver than Maya; it is running the same family of solver.

*Verify this before quoting it in marketing* — I have no web access in this
session and am going from knowledge, not a current source.

The practical consequence: **stop trying to out-solve Maya. The remaining gap is
entirely in what surrounds the solve** — where the seams go, what the solver is
told, and what the artist can see and control afterwards.

## 2. Measured state of the seam planner

Scored with `tests/evaluate.py`. `non_disk` counts charts that are not a
topological disk; every parameterizer is ill posed on those.

| Mesh | seams | charts | non-disk | LSCM max stretch | flips |
| --- | ---: | ---: | ---: | ---: | ---: |
| cube | 10 | 4 | 0 | 1.0000 | 0 |
| cylinder | 49 | 3 | 0 | 1.0000 | 0 |
| hollow tube | 100 | 4 | 0 | 1.0000 | 0 |
| lathe | 104 | 6 | 0 | 1.0000 | 0 |
| chamfer box | 7 | 1 | 0 | 1.0000 | 0 |
| torus | 36 | 1 | 0 | 2.6585 | 0 |
| sphere | 12 | 1 | 0 | 6.4153 | 0 |

Every developable primitive unrolls **exactly**. Sphere and torus cannot be
flattened without distortion, so those numbers are inherent, not defects.

On primitives this planner is in good shape. The documented `2N+1` cylinder and
`4N+4` tube formulas hold.

## 3. The defect this pass fixes

On the production asset the V3.4 planner left **5 of 37 charts non-disk, holding
25.8% of the surface area**. The worst was a 54-triangle region with χ = −2 and
4 boundary loops covering 20.4% of the model.

The cause: the disk-topology guarantee present in an earlier revision was not
carried into V3.4. Each planner path opens *some* regions, but none guarantees
the result, because each only reasons about the structure it recognizes.

`enforceDiskRegions` is restored and now runs on every path:

| | V3.4 | V3.5 |
| --- | ---: | ---: |
| asset non-disk charts | 5 (25.8% of area) | **0** |
| asset seams | 512 | 532 |
| asset charts | 37 | 41 |
| all 7 primitives | — | **byte-identical** |

A first attempt at this over-cut the primitives badly (chamfer box 1 → 13
charts). The cause was reusing `regionBoundaryComponents`, which counts an edge
as boundary only when *one* adjacent face is in the region — so a seam running
*through* a chart, like a sphere meridian, was invisible to it and open disks
looked like closed shells. `regionCutTopology` now derives both χ and the
boundary-loop count from the cut mesh directly. That is why the primitives come
through untouched.

## 4. Reference comparison

`tests/measure_uv.py` reads an OBJ that already has UVs, in the same units:

| | desired (target) | currently shipped | V3.5 planner |
| --- | ---: | ---: | ---: |
| seam edges | 496 | 310 | 532 |
| islands | 37 | 25 | 41 |
| non-disk | 3 | 10 | **0** |
| mean stretch | 1.098 | 57.55 | — |
| flips | 0 | 2631 | — |
| packing coverage | 0.601 | 2.580 (overlapping) | — |

Seam and island counts are already close to the target. The shipped result is
not: 2,631 flipped triangles and coverage above 1.0 means islands are stacked on
top of each other.

## 5. What is actually missing for Maya parity

Ranked by what an artist notices first.

### 5.1 Distortion feedback — IMPLEMENTED in V3.7 (`UnfoldUV_Distortion.ms`)
Maya's UV editor has a distortion shader: compressed areas blue, stretched red.
Artists trust the tool because they can *see* where it went wrong. This is the
highest-value single feature and the cheapest: the Jacobian singular values in
`tests/evaluate.py` are the whole computation. Surface it as a vertex-colour
overlay plus a "select worst N faces" button.

### 5.2 The solver runs entirely on defaults
No Unfold3D parameter is set anywhere in the script. Maya exposes iterations,
room space, and prevent-self-intersection. Max's Unwrap UVW exposes equivalents —
confirm the exact property names against the MAXScript reference for your target
version, then expose at minimum iteration count and the self-intersection guard.
Shipping a solver on defaults leaves quality on the table for free.

### 5.3 Pinning and partial unfold
Maya: pin UV border / pin selected / pin unselected, and constrain to U or V.
These are all just different constraint sets handed to the same solver. Without
them an artist cannot say "keep this border, re-solve the interior", which is
the single most common real unwrapping action.

### 5.4 Texel density is minimal, and shells are not scale-consistent
The shipped result varies 10× in texel density across islands; the target varies
1.01×. Scale each chart by `sqrt(area3D / areaUV)` before packing and expose a
target px/m field, as Maya's Set/Get Texel Density does.

### 5.5 Packing wastes half the sheet
Target coverage is 0.601 with a bounding-box shelf packer. Mask-based packing
with 90° shell rotation, pixel-accurate padding, and UDIM tiles is the standard
set. `udim` appears zero times in the script.

### 5.6 Interactive seam editing
Maya's 3D Cut and Sew lets artists paint seams in the viewport and ctrl-click an
edge loop. The current Generate → Preview → Apply → Unfold cycle is modal by
comparison: every change is a full regenerate.

## 6. Suggested order

1. **Distortion display** — cheapest, highest visible payoff, and it makes every
   later change measurable.
2. **Expose Unfold3D parameters** — free quality from a solver already present.
3. **Pinning / unfold-selection-only** — the biggest functional gap versus Maya.
4. **Texel density + real packer** — fixes the 10× spread and the wasted sheet.
5. **Interactive seam editing** — largest effort, do it last.

Items 1 and 2 are small and would close much of the perceived distance on their
own.

## 7. What this harness cannot tell you

`tests/evaluate.py` runs plain LSCM with two pins. Unfold3D is stronger and
optimizes on top, so its real stretch will be lower than reported here. Treat the
stretch column as a relative signal between builds, not a prediction of Max's
output. `non_disk` is exact — it is topology, not a solver artifact.

The final UVs still have to be checked inside 3ds Max.
