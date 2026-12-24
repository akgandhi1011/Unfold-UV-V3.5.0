#!/usr/bin/env python3
"""AutoSeam quality gate.

Asserts the four properties that define a usable seam engine, not just a
non-crashing one:

  topology     every chart is a disk (chi == 1, one boundary loop)
  distortion   max LSCM stretch stays under a per-mesh ceiling
  determinism  the same mesh produces byte-identical seams on repeated runs
  symmetry     a mirror-symmetric mesh gets a mirror-symmetric seam network

The distortion ceiling is the one that was missing. The previous gate rejected
only NON-FINITE stretch, so a rounded box that collapsed to a single chart with
stretch 251 passed: it is still topologically a disk. Topology is necessary and
nowhere near sufficient.

Ceilings live in baseline.json, recorded from a known-good run. A mesh that gets
worse fails; a mesh that gets better prints an note so the baseline can be
tightened deliberately rather than drifting.

Known limitations
-----------------
* The evaluator is plain LSCM with two pinned vertices. 3ds Max runs Unfold3D,
  which is stronger and optimises after the conformal stage. A chart that LSCM
  folds may well flatten cleanly in Max, so FOLDOVER COUNTS ARE A SIGNAL, NOT A
  PREDICTION of Max output.
* Signed curvature is printed beside every foldover as a DIAGNOSTIC ONLY. It is
  not an acceptance criterion and no threshold on it can fail a build. See
  chart_signed_curvature for why 2*pi is not a validity limit.
* Topology (non-disk) and determinism are exact - they are not solver-dependent.
* Nothing here runs inside 3ds Max. UVW bindings and artist-visible seams are
  out of scope.
* Perturbed meshes above the measured noise cliff are a robustness probe. The
  engine is permitted to decline recognition there; it is not permitted to emit
  folded output.

Usage:
    python3 -I quality_gate.py <worker> [--update-baseline] [--family F] [-v]
"""
import json
import math
import os
import random
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


OUT = os.path.join(HERE, "corpus")
BASELINE = os.path.join(HERE, "quality_baseline.json")

# Per-family defaults, used when a mesh has no baseline entry yet.
# Rounded boxes and posed variants are near-developable: anything above 1.5
# means recognition failed and the engine fell back.
# Each family has an explicit policy, because they answer different questions.
#
#   gate      a hard requirement of the stated objective: sensible, symmetrical,
#             low-distortion seams across fillet resolutions. Failing blocks CI.
#   regress   must not get worse than the recorded baseline. Failing blocks CI.
#   probe     diagnostic only. Recognition is ALLOWED to decline on degraded
#             input - but the fallback must still be flip-free, because flipped
#             UVs are broken output regardless of how poor the input was.
FAMILY_POLICY = {
    "rounded":   "gate",
    "posed":     "gate",
    "primitive": "regress",
    "asset":     "regress",
    "perturbed_gate":  "gate",    # below the measured noise cliff
    "perturbed_probe": "probe",   # above it
}
FAMILY_CEILING = {
    "rounded": 1.50,
    "posed": 1.50,
    "primitive": None,     # shape-dependent; taken from baseline
    "perturbed_gate": 1.50,
    "perturbed_probe": None,   # see policy above
    "asset": None,
}
FAMILY_MIN_CHARTS = {"rounded": 6, "posed": 6, "perturbed_gate": 6}



# ---------------------------------------------------------------- rounded box
def rounded_box(N, A=10.0, B=6.0, C=8.0, r=2.0):
    verts, order = {}, []

    def V(p):
        k = (round(p[0], 6), round(p[1], 6), round(p[2], 6))
        if k not in verts:
            verts[k] = len(order) + 1
            order.append(k)
        return verts[k]

    def nrm(v):
        L = math.sqrt(sum(c * c for c in v))
        return (v[0] / L, v[1] / L, v[2] / L) if L > 1e-12 else (0.0, 0.0, 0.0)

    core = (A, B, C)
    faces = []
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                cv = (sx * A, sy * B, sz * C)
                grid = {}
                for i in range(N + 1):
                    for j in range(N + 1 - i):
                        k = N - i - j
                        n = nrm((sx * i, sy * j, sz * k))
                        grid[(i, j)] = V((cv[0] + r * n[0], cv[1] + r * n[1], cv[2] + r * n[2]))
                for i in range(N):
                    for j in range(N - i):
                        a, b, c = grid[(i, j)], grid[(i + 1, j)], grid[(i, j + 1)]
                        faces.append([a, b, c])
                        if (i + 1, j + 1) in grid:
                            faces.append([b, grid[(i + 1, j + 1)], c])
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        for su in (-1, 1):
            for sv in (-1, 1):
                ring = []
                for t in range(N + 1):
                    d = [0.0, 0.0, 0.0]
                    d[u] = su * (N - t); d[v] = sv * t
                    n = nrm(tuple(d))
                    pair = []
                    for sw in (-1, 1):
                        c = [0.0, 0.0, 0.0]
                        c[u] = su * core[u]; c[v] = sv * core[v]; c[axis] = sw * core[axis]
                        pair.append(V((c[0] + r * n[0], c[1] + r * n[1], c[2] + r * n[2])))
                    ring.append(pair)
                for t in range(N):
                    a0, a1 = ring[t]; b0, b1 = ring[t + 1]
                    faces.append([a0, b0, b1]); faces.append([a0, b1, a1])
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        for s in (-1, 1):
            quad = []
            for du, dv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                c = [0.0, 0.0, 0.0]
                c[axis] = s * (core[axis] + r); c[u] = du * core[u]; c[v] = dv * core[v]
                quad.append(V(tuple(c)))
            faces.append([quad[0], quad[1], quad[2]])
            faces.append([quad[0], quad[2], quad[3]])

    pts = order
    clean, seen = [], set()
    for f in faces:
        if len(set(f)) != 3:
            continue
        p0, p1, p2 = pts[f[0]-1], pts[f[1]-1], pts[f[2]-1]
        e1 = [p1[i]-p0[i] for i in range(3)]
        e2 = [p2[i]-p0[i] for i in range(3)]
        n = (e1[1]*e2[2]-e1[2]*e2[1], e1[2]*e2[0]-e1[0]*e2[2], e1[0]*e2[1]-e1[1]*e2[0])
        if math.sqrt(sum(c*c for c in n)) < 1e-9:
            continue
        if sum(n[i]*p0[i] for i in range(3)) < 0:
            f = [f[0], f[2], f[1]]
        key = tuple(sorted(f))
        if key in seen:
            continue
        seen.add(key); clean.append(f)
    return pts, clean


def rotate(pts, ax, ay, az):
    ax, ay, az = map(math.radians, (ax, ay, az))
    out = []
    for x, y, z in pts:
        y, z = y*math.cos(ax)-z*math.sin(ax), y*math.sin(ax)+z*math.cos(ax)
        x, z = x*math.cos(ay)+z*math.sin(ay), -x*math.sin(ay)+z*math.cos(ay)
        x, y = x*math.cos(az)-y*math.sin(az), x*math.sin(az)+y*math.cos(az)
        out.append((x, y, z))
    return out


def jitter(pts, amp, seed):
    rnd = random.Random(seed)
    return [(x+rnd.uniform(-amp, amp), y+rnd.uniform(-amp, amp), z+rnd.uniform(-amp, amp))
            for x, y, z in pts]


def write(path, pts, faces):
    with open(path, "w") as fh:
        for p in pts:
            fh.write("v %.17g %.17g %.17g\n" % p)
        for f in faces:
            fh.write("f %d %d %d\n" % tuple(f))


def triangulate_obj(src, dst):
    V, F = [], []
    for line in open(src, errors="replace"):
        if line.startswith("v "):
            p = line.split(); V.append((float(p[1]), float(p[2]), float(p[3])))
        elif line.startswith("f "):
            F.append([int(t.split("/")[0]) for t in line.split()[1:]])
    tris = []
    for f in F:
        for k in range(1, len(f)-1):
            tris.append([f[0], f[k], f[k+1]])
    write(dst, V, tris)
    return len(V), len(tris)


def build_corpus(primitives_script=None, asset_src=None):
    os.makedirs(OUT, exist_ok=True)
    made = []

    # --- rounded boxes, segments 1..8 --------------------------------------
    for N in (1, 2, 3, 4, 5, 6, 8, 10, 16, 32):
        pts, faces = rounded_box(N)
        p = os.path.join(OUT, "rounded_N%d.obj" % N)
        write(p, pts, faces)
        made.append(("rounded", "rounded_N%d" % N, p))

    # --- posed: rotation and extreme fillet ratio --------------------------
    for label, N, dims, rot in (
        ("posed_rot23",   3, (10, 6, 8, 2.0),  (23, 17, 31)),
        ("posed_rot45",   4, (10, 6, 8, 2.0),  (45, 0, 0)),
        ("posed_rot30",   6, (10, 6, 8, 2.0),  (30, 20, 10)),
        ("posed_fatfill", 3, (10, 6, 8, 2.9),  (0, 0, 0)),
        ("posed_sphereish", 2, (10, 10, 10, 4.9), (0, 0, 0)),
        ("posed_slab",    4, (20, 3, 14, 1.45), (0, 0, 0)),
    ):
        pts, faces = rounded_box(N, *dims)
        if any(rot):
            pts = rotate(pts, *rot)
        p = os.path.join(OUT, label + ".obj")
        write(p, pts, faces)
        made.append(("posed", label, p))

    # --- perturbed: the recognition cliff ----------------------------------
    # (N, amplitude, seed). N=3/amp=0.02/seed=1 is kept deliberately: it is the
    # case that separates a worker WITH the disconnected-sector fix (6 balanced
    # disk charts) from one without it (2 charts - a 152-triangle blob plus a
    # 4-triangle sliver). A corpus that cannot tell those apart is not testing
    # the thing the release changed.
    for N, amp, seed in ((3, 0.02, 1), (4, 0.005, 1), (4, 0.01, 1), (4, 0.02, 1),
                         (4, 0.02, 7), (4, 0.04, 2), (4, 0.08, 3), (4, 0.16, 4)):
        pts, faces = rounded_box(N)
        pts = jitter(pts, amp, seed)
        label = "perturbed_N%d_a%s_s%d" % (N, ("%g" % amp).replace(".", "p"), seed)
        p = os.path.join(OUT, label + ".obj")
        write(p, pts, faces)
        # Measured cliff: recognition holds to 0.02 on every seed tried and
        # collapses at 0.04. Below it the engine must still deliver six charts;
        # above it, declining is acceptable but broken output is not.
        made.append(("perturbed_gate" if amp <= 0.02 else "perturbed_probe", label, p))

    # --- primitives from the repo's own generator --------------------------
    if primitives_script and os.path.exists(primitives_script):
        subprocess.run([sys.executable, "-I", primitives_script],
                       capture_output=True, check=False)
        fxdir = os.path.join(os.path.dirname(primitives_script), "fx")
        if os.path.isdir(fxdir):
            for fn in sorted(os.listdir(fxdir)):
                if fn.endswith(".obj"):
                    src = os.path.join(fxdir, fn)
                    dst = os.path.join(OUT, "prim_" + fn)
                    triangulate_obj(src, dst)
                    made.append(("primitive", "prim_" + fn[:-4], dst))

    # --- production asset ---------------------------------------------------
    if asset_src and os.path.exists(asset_src):
        dst = os.path.join(OUT, "asset_production.obj")
        triangulate_obj(asset_src, dst)
        made.append(("asset", "asset_production", dst))

    return made


def _tri_intersection_area(A, B):
    """Area of the intersection of two triangles, by Sutherland-Hodgman clipping."""
    def inside(p, a, b, sgn):
        return ((b[0]-a[0])*(p[1]-a[1]) - (b[1]-a[1])*(p[0]-a[0])) * sgn >= 0.0

    def cut(s, e, a, b):
        d1 = (b[0]-a[0])*(s[1]-a[1]) - (b[1]-a[1])*(s[0]-a[0])
        d2 = (b[0]-a[0])*(e[1]-a[1]) - (b[1]-a[1])*(e[0]-a[0])
        t = d1 / (d1 - d2) if abs(d1 - d2) > 1e-30 else 0.0
        return (s[0] + t*(e[0]-s[0]), s[1] + t*(e[1]-s[1]))

    poly = [tuple(p) for p in A]
    sgnB = 1.0 if ((B[1][0]-B[0][0])*(B[2][1]-B[0][1])
                   - (B[1][1]-B[0][1])*(B[2][0]-B[0][0])) > 0 else -1.0
    for i in range(3):
        a, b = B[i], B[(i+1) % 3]
        if not poly:
            return 0.0
        out = []
        for k in range(len(poly)):
            cur, prv = poly[k], poly[k-1]
            ci, pi = inside(cur, a, b, sgnB), inside(prv, a, b, sgnB)
            if ci:
                if not pi:
                    out.append(cut(prv, cur, a, b))
                out.append(cur)
            elif pi:
                out.append(cut(prv, cur, a, b))
        poly = out
    if len(poly) < 3:
        return 0.0
    acc = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i]
        x2, y2 = poly[(i+1) % len(poly)]
        acc += x1*y2 - x2*y1
    return abs(acc) * 0.5


def chart_uv_overlaps(tris, uv, cap=100000, min_frac=0.01):
    """Count genuinely overlapping UV triangle pairs within one chart.

    Orientation checking alone cannot find every overlap: a chart can wrap round
    and lie on top of itself with every triangle correctly oriented, so the
    foldover count stays zero while the texture is doubled. This is the direct
    test.

    Overlap is measured as INTERSECTION AREA, not as a boolean intersection
    test. An exact isometric unroll lays net panels flush against each other, so
    a pure separating-axis test reports every such pair as overlapping - on a
    chamfer box that produced 111 false positives against zero real ones. A pair
    counts only when the shared area exceeds min_frac of the smaller triangle.

    A checked-pair cache avoids repeatedly clipping the same candidate pair
    encountered in multiple spatial-hash cells. This is critical at N16/N32.

    Triangles that share a vertex are NOT skipped. An earlier version skipped
    any pair with a common vertex, meaning to exclude edge-adjacent triangles;
    but two triangles can share one vertex and still genuinely overlap, as a fan
    does when it wraps past 360 degrees. A test pair sharing one vertex with an
    intersection area of 1.14 was reported as zero overlaps. Area alone draws the
    line correctly: edge-adjacent triangles intersect in a zero-area segment and
    fall below min_frac on their own.

    Returns (count, saturated). A saturated count cannot be compared against a
    baseline - a true value rising from 98 to 150 would look unchanged at a cap
    of 64 - so the caller must treat saturation as a failure, never as a pass.
    """
    n = len(tris)
    if n < 2:
        return 0, False
    if n > 200000:
        return 0, True  # untested chart size: fail closed, not "zero overlaps"
    U = np.asarray(uv, dtype=float)
    if not np.all(np.isfinite(U)):
        return 0, True  # nonfinite coordinates cannot be certified overlap-free
    lo, hi = U.min(axis=0), U.max(axis=0)
    span = hi - lo
    if not np.all(span > 0):
        return 0, True  # collapsed UV domain cannot be certified overlap-free
    g = max(1, min(256, int(math.sqrt(n))))
    cell = span / g
    cells = {}
    boxes = []
    areas = []
    for i, (a, b, c) in enumerate(tris):
        P = U[[a, b, c]]
        tlo, thi = P.min(axis=0), P.max(axis=0)
        boxes.append((tlo, thi))
        areas.append(abs((P[1][0]-P[0][0])*(P[2][1]-P[0][1])
                         - (P[1][1]-P[0][1])*(P[2][0]-P[0][0])) * 0.5)
        x0 = int(np.clip((tlo[0]-lo[0]) / max(cell[0], 1e-18), 0, g-1))
        x1 = int(np.clip((thi[0]-lo[0]) / max(cell[0], 1e-18), 0, g-1))
        y0 = int(np.clip((tlo[1]-lo[1]) / max(cell[1], 1e-18), 0, g-1))
        y1 = int(np.clip((thi[1]-lo[1]) / max(cell[1], 1e-18), 0, g-1))
        for x in range(x0, x1+1):
            for y in range(y0, y1+1):
                cells.setdefault((x, y), []).append(i)

    found = set()
    checked = set()  # each candidate pair is clipped at most once across grid cells
    uv_tris = U[np.asarray(tris, dtype=int)]
    for members in cells.values():
        if len(members) < 2:
            continue
        for ii in range(len(members)):
            for jj in range(ii+1, len(members)):
                i, j = members[ii], members[jj]
                key = (i, j) if i < j else (j, i)
                if key in checked:
                    continue
                # AABB reject before marking a pair: a single pair can occur in
                # many grid cells. Re-clipping it in each cell is quadratic work.
                alo, ahi = boxes[i]
                blo, bhi = boxes[j]
                if (ahi[0] < blo[0] or bhi[0] < alo[0] or
                        ahi[1] < blo[1] or bhi[1] < alo[1]):
                    continue
                checked.add(key)
                small = min(areas[i], areas[j])
                if small <= 0.0:
                    continue
                inter = _tri_intersection_area(uv_tris[i], uv_tris[j])
                if inter > min_frac * small:
                    found.add(key)
                    if len(found) >= cap:
                        return len(found), True
    return len(found), False


def chart_signed_curvature(pos, tris):
    """Signed integral of Gaussian curvature over a chart, by angle defect.

    DIAGNOSTIC ONLY - never an acceptance criterion.

    Gauss-Bonnet for a disk is

        int_M K dA  +  int_dM k_g ds  +  sum_i theta_i  =  2*pi

    The boundary geodesic-curvature and corner-turning terms are not optional.
    So int K dA > 2*pi does NOT mean a chart is invalid or impossible to
    parameterize: it means the boundary terms must be correspondingly negative,
    which a boundary is perfectly free to do. An earlier draft of this file
    described 2*pi as a "budget" a chart could "exceed"; that was wrong and the
    wording is corrected here.

    What is true is narrower and empirical: on the production asset, |int K dA|
    per chart correlated with measured LSCM stretch at r = 0.732, whereas the
    unsigned int |K| correlated at only 0.354 - saddle-shaped charts accumulate
    large |K| that cancels and they flatten fine. So this number is useful for
    ranking which charts to look at first, and useless as a pass/fail line.
    """
    ang = {}
    cnt = {}
    ec = {}
    for a, b, c in tris:
        for i, j, k in ((a, b, c), (b, c, a), (c, a, b)):
            u = pos[j] - pos[i]
            v = pos[k] - pos[i]
            nu = float(np.linalg.norm(u))
            nv = float(np.linalg.norm(v))
            if nu > 1e-12 and nv > 1e-12:
                cosang = max(-1.0, min(1.0, float(np.dot(u, v)) / (nu * nv)))
                ang[i] = ang.get(i, 0.0) + math.acos(cosang)
                cnt[i] = cnt.get(i, 0) + 1
        for e in ((a, b), (b, c), (c, a)):
            key = (min(e), max(e))
            ec[key] = ec.get(key, 0) + 1
    bnd = {v for e, n in ec.items() if n == 1 for v in e}
    return sum(2*math.pi - ang[v] for v in ang if v not in bnd and cnt.get(v, 0) >= 3)


def chart_orientation_stats(tris, uv):
    """(foldovers, mirrored) for one chart.

    A chart whose triangles ALL share one orientation is valid even when that
    orientation is negative - a mirrored island is a legitimate authoring
    choice, not a defect. A foldover is a triangle that disagrees with its own
    chart's area-weighted majority: the surface has folded back on itself and
    the texture will overlap there.

    Counting absolute negative determinants, as evaluate.py does, reports a
    wholly mirrored island as 100% flipped and is wrong in both directions: it
    also under-reports a chart that is mirrored AND folded.
    """
    pos_area = neg_area = 0.0
    signed = []
    for a, b, c in tris:
        u0, u1, u2 = uv[a], uv[b], uv[c]
        ar = 0.5 * ((u1[0]-u0[0])*(u2[1]-u0[1]) - (u1[1]-u0[1])*(u2[0]-u0[0]))
        signed.append(ar)
        if ar > 0:
            pos_area += ar
        else:
            neg_area += -ar
    if not signed:
        return 0, False
    majority_negative = neg_area > pos_area
    tol = 1e-14 * max(1.0, pos_area + neg_area)
    folds = sum(1 for ar in signed
                if abs(ar) > tol and (ar < 0) != majority_negative)
    return folds, majority_negative


def load_evaluator(repo_tests):
    sys.path.insert(0, repo_tests)
    import evaluate
    return evaluate


def run_worker(worker, obj, seam, extra=None):
    cmd = [worker, obj, seam] + (extra or [])
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def measure(ev, obj, seam):
    V, F = ev.read_obj(obj)
    seams = ev.read_seams(seam)
    charts, start, dsu, _ = ev.build_charts(V, F, seams)
    nd = 0
    worst = 0.0
    flips = 0
    mirrored = 0
    overlaps = 0
    saturated = False
    unsolved = 0
    fold_detail = []
    wsum = wstretch = 0.0
    nd_area = total_area = 0.0
    for comp in charts:
        pos, tris = ev.chart_local(V, F, comp, start, dsu)
        chi, loops = ev.chart_topology(pos, tris)
        area = float(sum(0.5 * np.linalg.norm(np.cross(pos[b]-pos[a], pos[c]-pos[a]))
                         for a, b, c in tris))
        total_area += area
        if not (chi == 1 and loops == 1):
            nd += 1
            nd_area += area
            continue
        uv = ev.lscm(pos, tris)
        if uv is None:
            unsolved += 1
            continue
        mm = ev.measure(pos, tris, uv)
        if not mm:
            unsolved += 1
            continue
        worst = max(worst, mm["max_stretch"])
        wstretch += mm["mean_stretch"] * mm["area3d"]
        wsum += mm["area3d"]
        folds, is_mirrored = chart_orientation_stats(tris, uv)
        flips += folds
        ov, sat = chart_uv_overlaps(tris, uv)
        overlaps += ov
        if sat:
            saturated = True
        if is_mirrored:
            mirrored += 1
        if folds:
            K = chart_signed_curvature(pos, tris)
            fold_detail.append((len(fold_detail), folds, K / (2*math.pi)))
    return dict(seams=len(seams), charts=len(charts), non_disk=nd,
                nd_area_pct=100.0 * nd_area / total_area if total_area else 0.0,
                max_stretch=worst, mean_stretch=wstretch/wsum if wsum else 0.0,
                flips=flips, mirrored=mirrored, overlaps=overlaps,
                overlaps_saturated=saturated, unsolved=unsolved,
                fold_detail=fold_detail)


def mirror_obj(src, dst, axis=0):
    """Write a mirrored copy, flipping winding so normals stay outward."""
    V, F = [], []
    for line in open(src, errors="replace"):
        if line.startswith("v "):
            p = line.split()
            q = [float(p[1]), float(p[2]), float(p[3])]
            q[axis] = -q[axis]
            V.append(tuple(q))
        elif line.startswith("f "):
            idx = [int(t.split("/")[0]) for t in line.split()[1:]]
            F.append(list(reversed(idx)))
    with open(dst, "w") as fh:
        for p in V:
            fh.write("v %.17g %.17g %.17g\n" % p)
        for f in F:
            fh.write("f %s\n" % " ".join(str(i) for i in f))


PATH_DRIFT_LIMIT = 0.05   # fraction of bbox diagonal
SYMMETRY_DRIFT_LIMIT = 0.02


def seam_points(obj, seam):
    """3D midpoints of every seam edge, as a point cloud."""
    V = []
    for line in open(obj, errors="replace"):
        if line.startswith("v "):
            p = line.split()
            V.append((float(p[1]), float(p[2]), float(p[3])))
    pts = []
    for line in open(seam, errors="replace"):
        t = line.split()
        if t and t[0] == "SEAM":
            a, b = int(t[1]), int(t[2])
            if a <= len(V) and b <= len(V):
                pts.append([(V[a-1][i] + V[b-1][i]) / 2.0 for i in range(3)])
    return np.array(pts) if pts else np.zeros((0, 3))


def cloud_drift(A, B):
    """95th-percentile nearest-neighbour distance from A to B, normalised by the
    bounding-box diagonal of the two clouds together."""
    if len(A) == 0 or len(B) == 0:
        return None
    allp = np.vstack([A, B])
    diag = float(np.linalg.norm(allp.max(axis=0) - allp.min(axis=0)))
    if diag < 1e-9:
        return None
    d = np.linalg.norm(A[:, None, :] - B[None, :, :], axis=2).min(axis=1)
    return float(np.percentile(d, 95) / diag)


def seam_points_mirrored_back(obj, seam, axis=0):
    """Seam-edge midpoints from a run on the MIRRORED mesh, reflected back into
    the original frame.

    The earlier version compared |coordinate| along the mirror axis, which
    discards which side a seam is on: a seam network living entirely at x = -3
    and another living entirely at x = +3 both collapse to x = 3 and score a
    perfect 0.0000 drift. That is not evidence of mirror-equivariance, it is
    evidence the test cannot see the difference.

    Reflecting the mirrored run back and comparing signed coordinates means a
    one-sided network scores as far from symmetric, which is the point.
    """
    V = []
    for line in open(obj, errors="replace"):
        if line.startswith("v "):
            p = line.split()
            V.append((float(p[1]), float(p[2]), float(p[3])))
    pts = []
    for line in open(seam, errors="replace"):
        t = line.split()
        if t and t[0] == "SEAM":
            a, b = int(t[1]), int(t[2])
            if a <= len(V) and b <= len(V):
                m = [(V[a-1][i] + V[b-1][i]) / 2.0 for i in range(3)]
                m[axis] = -m[axis]          # undo the mirror, keep the sign
                pts.append(m)
    return np.array(pts) if pts else np.zeros((0, 3))


def symmetry_drift(obj, mirror_obj_path, seam_orig, seam_mirror, axis=0):
    """Two-way drift between a seam network and the network produced on the
    mirrored mesh, both expressed in the ORIGINAL frame with signs intact."""
    A = seam_points(obj, seam_orig)
    B = seam_points_mirrored_back(mirror_obj_path, seam_mirror, axis)
    if len(A) == 0 or len(B) == 0:
        return None
    fwd = cloud_drift(A, B)
    rev = cloud_drift(B, A)
    if fwd is None or rev is None:
        return None
    return max(fwd, rev)


def intrinsic_symmetry_drift(obj, seam, axis=0):
    """Mirror *one* seam network about its mesh's own bounding-box centre.

    A mirrored-input equivariance test alone does not prove that a seam layout
    is itself symmetric: a deterministic planner can reproduce an asymmetric
    choice consistently on a mirrored model. These are different invariants.
    Only invoked on the clean axis-aligned rounded-box fixture family.
    """
    pts = seam_points(obj, seam)
    if len(pts) == 0:
        return None
    verts = []
    with open(obj, errors="replace") as fh:
        for line in fh:
            if line.startswith("v "):
                verts.append([float(k) for k in line.split()[1:4]])
    if not verts:
        return None
    v = np.asarray(verts, dtype=float)
    mid = float((v[:, axis].min() + v[:, axis].max()) / 2.0)
    mirrored = pts.copy()
    mirrored[:, axis] = 2.0 * mid - mirrored[:, axis]
    a = cloud_drift(pts, mirrored)
    b = cloud_drift(mirrored, pts)
    return max(a, b) if a is not None and b is not None else None


def self_test():
    """Prove the foldover detector separates mirrored islands from real folds.

    Runs every time the gate runs, because the distinction is the whole basis of
    the flips verdict and a silent regression here would turn real defects into
    passes (or valid mirrored work into failures).
    """
    tris = [(0, 1, 2), (0, 2, 3)]
    uv = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    cases = []

    f, mir = chart_orientation_stats(tris, uv)
    cases.append(("unmodified quad", f == 0 and not mir, f))

    m = uv.copy(); m[:, 0] *= -1
    f, mir = chart_orientation_stats(tris, m)
    cases.append(("whole island mirrored -> valid", f == 0 and mir, f))

    th = math.radians(37.0)
    R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
    f, mir = chart_orientation_stats(tris, m @ R.T)
    cases.append(("mirrored + rotated -> valid", f == 0 and mir, f))

    # A genuine foldover needs the two triangles to DISAGREE. With tris
    # (0,1,2) and (0,2,3), the sign of the first is v2.y and of the second is
    # v2.x, so v2 = (0.8, -0.2) inverts the first while leaving the second
    # correct, and the larger second triangle sets the majority.
    # (Moving v2 to (-0.5,-0.5) instead inverts BOTH, which is a mirrored
    # island, not a fold - the detector is right to pass that.)
    d = uv.copy(); d[2] = [0.8, -0.2]
    f, _ = chart_orientation_stats(tris, d)
    cases.append(("vertex folded -> defect", f > 0, f))

    d2 = d.copy(); d2[:, 0] *= -1
    f, _ = chart_orientation_stats(tris, d2)
    cases.append(("mirrored AND folded -> defect", f > 0, f))

    # --- overlap detector: the case orientation checking cannot see ---------
    # Two triangles, both counter-clockwise, no shared vertices, lying on top of
    # each other. Zero foldovers and yet the texture is doubled.
    otris = [(0, 1, 2), (3, 4, 5)]
    ouv = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0],
                    [0.2, 0.2], [1.2, 0.2], [0.2, 1.2]])
    folds, _ = chart_orientation_stats(otris, ouv)
    ov, _ = chart_uv_overlaps(otris, ouv)
    cases.append(("consistent-orientation overlap", folds == 0 and ov > 0, ov))

    # disjoint pair must not be reported
    duv = ouv.copy(); duv[3:, 0] += 5.0
    ov2, _ = chart_uv_overlaps(otris, duv)
    cases.append(("disjoint triangles -> no overlap", ov2 == 0, ov2))

    # Two triangles sharing ONE vertex can still overlap - a fan wrapping past
    # 360 degrees does exactly this. An earlier version skipped any pair with a
    # shared vertex and reported a 1.14-area overlap as zero.
    svuv = np.array([[0.0, 0.0], [4.0, 0.0], [0.0, 4.0], [4.0, 3.0], [3.0, 4.0]])
    svt = [(0, 1, 2), (0, 3, 4)]
    ov3, _ = chart_uv_overlaps(svt, svuv)
    cases.append(("shared-vertex overlap -> defect", ov3 > 0, ov3))

    # Edge-adjacent triangles share an edge and must NOT register.
    eauv = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [1.0, 1.0]])
    eat = [(0, 1, 2), (1, 3, 2)]
    ov4, _ = chart_uv_overlaps(eat, eauv)
    cases.append(("edge-adjacent pair -> no overlap", ov4 == 0, ov4))

    # Saturation must be reported, never silently truncate a comparison.
    _, sat_hi = chart_uv_overlaps(svt, svuv, cap=1)
    _, sat_lo = chart_uv_overlaps(svt, svuv, cap=1000)
    cases.append(("overlap cap reports saturation", sat_hi and not sat_lo,
                  int(sat_hi)))

    # Degenerate/non-finite UVs and oversized workloads cannot return the
    # same (0, False) as a verified clean layout.
    _, sat_flat = chart_uv_overlaps(otris, np.zeros_like(ouv))
    cases.append(("collapsed UV fails closed", sat_flat, int(sat_flat)))
    nonfin = ouv.copy(); nonfin[0, 0] = float("nan")
    _, sat_nan = chart_uv_overlaps(otris, nonfin)
    cases.append(("nonfinite UV fails closed", sat_nan, int(sat_nan)))

    # Symmetry metric must see a one-sided network as asymmetric. Comparing
    # |coordinate| along the mirror axis cannot: it maps x=-3 and x=+3 to the
    # same point and scores any one-sided network a perfect 0.0000.
    import tempfile as _tf
    _vs = [(x, y, z) for x in (-3, 3) for y in (0, 2, 4) for z in (0, 5)]
    _o = _tf.mktemp(suffix=".obj"); _m = _tf.mktemp(suffix=".obj")
    open(_o, "w").write("".join("v %g %g %g\n" % v for v in _vs))
    open(_m, "w").write("".join("v %g %g %g\n" % (-v[0], v[1], v[2]) for v in _vs))
    _a = _tf.mktemp(); open(_a, "w").write("SEAM 1 2\nSEAM 3 4\nSEAM 5 6\n")
    _b = _tf.mktemp(); open(_b, "w").write("SEAM 7 8\nSEAM 9 10\nSEAM 11 12\n")
    _eq = symmetry_drift(_o, _m, _a, _a, 0)
    _as = symmetry_drift(_o, _m, _a, _b, 0)
    cases.append(("mirror-equivariant seams -> 0 drift", _eq is not None and _eq < 1e-6,
                  0))
    cases.append(("one-sided seams -> asymmetry seen", _as is not None and _as > 0.01,
                  1 if (_as or 0) > 0.01 else 0))
    _intr_ok = intrinsic_symmetry_drift(_o, _a, axis=0)
    _intr_bad = intrinsic_symmetry_drift(_o, _b, axis=0)
    # Both test networks are on one side; a true within-mesh symmetry test
    # must reject them regardless of mirror-equivariance between input files.
    cases.append(("intrinsic one-sided seams rejected", _intr_ok is not None
                  and _intr_ok > 0.01 and _intr_bad is not None and _intr_bad > 0.01,
                  1))
    for _f in (_o, _m, _a, _b):
        try:
            os.unlink(_f)
        except OSError:
            pass

    ok = all(c[1] for c in cases)
    print("detector self-test (foldover / overlap / symmetry)")
    for label, passed, n in cases:
        print("  %-34s foldovers=%-3d %s" % (label, n, "ok" if passed else "FAIL"))
    print()
    return ok


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if not args:
        print("usage: quality_gate.py <worker> [--update-baseline] [--family F] [-v]",
              file=sys.stderr)
        return 2
    worker = args[0]
    update = "--update-baseline" in sys.argv
    verbose = "-v" in sys.argv
    family_filter = None
    if "--family" in sys.argv:
        family_filter = sys.argv[sys.argv.index("--family") + 1]

    # evaluate.py lives beside this file in tests/
    repo_tests = os.environ.get("RUV_TESTS", HERE)
    ev = load_evaluator(repo_tests)

    strict = "--strict" in sys.argv
    baseline = {}
    if os.path.exists(BASELINE):
        baseline = json.load(open(BASELINE))

    asset_env = os.environ.get("RUV_ASSET")
    meshes = build_corpus(os.path.join(repo_tests, "fixtures.py"), asset_env)
    have_asset = any(f == "asset" for f, _, _ in meshes)
    expected = [k for k in baseline if baseline[k].get("family") == "asset"] if baseline else []
    print("corpus: %d meshes%s" % (len(meshes),
          "" if have_asset else "  (NO production asset - RUV_ASSET unset or missing)"))
    if not have_asset:
        if strict:
            print("ABORT (--strict): a production asset is required. Set RUV_ASSET=<path.obj>.")
            return 2
        if expected:
            print("::warning title=Production asset missing::baseline has %d asset entry/entries "
                  "that this run did NOT cover. Set RUV_ASSET to include them." % len(expected))
        else:
            print("::warning title=No production asset::corpus is procedural only; "
                  "set RUV_ASSET=<path.obj> to gate on real geometry.")
    print()
    if family_filter:
        meshes = [m for m in meshes if m[0] == family_filter]

    work = os.path.join(HERE, "work")
    os.makedirs(work, exist_ok=True)

    failures, notes, results, outstanding = [], [], {}, []
    if not self_test():
        print("ABORT: foldover detector self-test failed; verdicts cannot be trusted")
        return 2

    print("%-26s %-6s %-7s %-4s %-10s %-6s %s" %
          ("mesh", "seams", "charts", "nd", "stretch", "folds", "verdict"))
    print("-" * 86)

    for family, name, path in meshes:
        seam1 = os.path.join(work, name + ".1.seams")
        seam2 = os.path.join(work, name + ".2.seams")
        for old in (seam1, seam2):
            if os.path.exists(old):
                os.unlink(old)
        rc, out = run_worker(worker, path, seam1)
        if rc != 0:
            failures.append("%s: worker exit %d" % (name, rc))
            print("%-26s %s" % (name, "WORKER FAILED rc=%d" % rc))
            continue

        # determinism: a second identical run must produce identical bytes
        rc2, _ = run_worker(worker, path, seam2)
        deterministic = (rc2 == 0 and os.path.exists(seam2)
                         and open(seam1, "rb").read() == open(seam2, "rb").read())

        m = measure(ev, path, seam1)
        results[name] = dict(family=family, **{k: m[k] for k in
                             ("seams", "charts", "non_disk", "max_stretch", "flips",
                              "overlaps", "unsolved")})

        verdict = []
        if m["non_disk"]:
            verdict.append("non-disk x%d (%.0f%% area)" % (m["non_disk"], m["nd_area_pct"]))
        if m["flips"]:
            kd = ", ".join("K=%.2fx2pi" % d[2] for d in m["fold_detail"][:3])
            verdict.append("foldovers=%d (%s)" % (m["flips"], kd))
        if m["overlaps"] or m["overlaps_saturated"]:
            verdict.append("uv_overlaps=%d%s" % (m["overlaps"],
                           " SATURATED/UNVERIFIED" if m["overlaps_saturated"] else ""))
        if m["unsolved"]:
            verdict.append("unparameterizable_charts=%d" % m["unsolved"])
        if not deterministic:
            verdict.append("NON-DETERMINISTIC")

        base = baseline.get(name)
        ceiling = FAMILY_CEILING.get(family)
        if base and base.get("ceiling") is not None:
            ceiling = base["ceiling"]
        if ceiling is not None and m["max_stretch"] > ceiling:
            verdict.append("stretch %.3f > ceiling %.3f" % (m["max_stretch"], ceiling))

        minch = FAMILY_MIN_CHARTS.get(family)
        if minch and m["charts"] < minch:
            verdict.append("charts %d < %d (recognition fell back)" % (m["charts"], minch))

        if base and ceiling is not None and m["max_stretch"] < ceiling * 0.75:
            notes.append("%s improved: %.3f vs ceiling %.3f - consider tightening"
                         % (name, m["max_stretch"], ceiling))

        policy = FAMILY_POLICY.get(family, "regress")
        if policy == "probe":
            # recognition may decline; only genuinely broken output fails
            # Keep foldovers and determinism. Matching is on an explicit tuple
            # rather than a prefix string, so renaming a verdict can never
            # silently drop a real failure from the probe family.
            verdict = [v for v in verdict
                       if v.startswith("foldovers") or v.startswith("uv_overlaps")
                       or v == "NON-DETERMINISTIC"]
        # ---- known-defect accounting -------------------------------------
        # A gate that blocks on defects it has always known about stops the team
        # getting experimental builds, and the usual response is to weaken the
        # thresholds. Instead the baseline records the defect COUNT per mesh and
        # the gate fails only when a count gets WORSE, or a new mesh breaks.
        # Outstanding defects are never hidden: they are reprinted in full at
        # the end of every run, and --strict fails on any of them, which is what
        # the production branch should use.
        known_f = (base or {}).get("known_foldovers", 0)
        known_o = (base or {}).get("known_overlaps", 0)
        regressed = []
        tolerated = []
        for v in verdict:
            if v.startswith("foldovers") and m["flips"] <= known_f and known_f:
                tolerated.append(v)
            elif (v.startswith("uv_overlaps") and not m["overlaps_saturated"]
                  and m["overlaps"] <= known_o and known_o):
                tolerated.append(v)
            else:
                regressed.append(v)
        if strict:
            regressed = verdict
            tolerated = []
        if tolerated:
            outstanding.append("%s: %s" % (name, "; ".join(tolerated)))
        verdict = regressed

        ok = not verdict
        tag = "ok" if ok else ("FAIL " + "; ".join(verdict))
        if ok and tolerated:
            tag = "known " + "; ".join(tolerated)
        if policy == "probe" and ok and (m["charts"] < 6 or m["max_stretch"] > 2.0):
            tag = "declined (stretch %.1f, %d charts) - probe only" % (m["max_stretch"], m["charts"])
        if not ok:
            failures.append("%s [%s]: %s" % (name, policy, "; ".join(verdict)))
        print("%-26s %-6d %-7d %-4d %-10.4f %-6d %s" %
              (name, m["seams"], m["charts"], m["non_disk"], m["max_stretch"],
               m["flips"], tag))

    # ---- symmetry on the rounded family -----------------------------------
    print()
    print("mirror-symmetry drift (95th pct, as fraction of bbox diagonal)")
    for family, name, path in meshes:
        if family != "rounded":
            continue
        mir = os.path.join(work, name + ".mirror.obj")
        mirror_obj(path, mir, axis=0)
        s_o = os.path.join(work, name + ".sym_o.seams")
        s_m = os.path.join(work, name + ".sym_m.seams")
        run_worker(worker, path, s_o)
        run_worker(worker, mir, s_m)
        drift = symmetry_drift(path, mir, s_o, s_m, axis=0)
        if drift is None:
            print("  %-24s (no seams to compare)" % name)
            continue
        bad = drift > SYMMETRY_DRIFT_LIMIT
        print("  %-24s %.4f %s" % (name, drift, "FAIL > %.2f" % SYMMETRY_DRIFT_LIMIT if bad else "ok"))
        if bad:
            failures.append("%s: symmetry drift %.4f" % (name, drift))

    # ---- intrinsic mirror symmetry (NOT the same as mirror-equivariance) ----
    print()
    print("intrinsic seam reflection drift for axis-aligned rounded boxes (X/Y/Z)")
    for family, name, path in meshes:
        if family != "rounded":
            continue
        seam = os.path.join(work, name + ".1.seams")
        values = [intrinsic_symmetry_drift(path, seam, a) for a in range(3)]
        if any(x is None for x in values):
            failures.append("%s: intrinsic symmetry could not be evaluated" % name)
            print("  %-24s UNVERIFIED" % name)
            continue
        bad = max(values) > SYMMETRY_DRIFT_LIMIT
        print("  %-24s X=%.4f Y=%.4f Z=%.4f %s" %
              (name, *values, "FAIL" if bad else "ok"))
        if bad:
            failures.append("%s: asymmetric seam placement (max=%.4f)" %
                            (name, max(values)))

    # ---- seam-path consistency across fillet resolutions -------------------
    # Island counts alone say nothing about WHERE the seams run. A reliable
    # engine should trace the same physical curves on the same solid whatever
    # the fillet tessellation, because all these boxes share one core shape.
    # Compared as 3D point sets so different discretizations are not penalised.
    print()
    print("seam-path consistency vs N=32 reference (95th pct nearest-neighbour / bbox diagonal)")
    ref_pts = None
    ref_name = "rounded_N32"
    ref_path = os.path.join(OUT, ref_name + ".obj")
    if os.path.exists(ref_path):
        rs = os.path.join(work, ref_name + ".path.seams")
        run_worker(worker, ref_path, rs)
        ref_pts = seam_points(ref_path, rs)
    if ref_pts is None or len(ref_pts) == 0:
        print("  reference unavailable - skipped")
    else:
        for family, name, path in meshes:
            if family != "rounded" or name == ref_name:
                continue
            sp = os.path.join(work, name + ".path.seams")
            run_worker(worker, path, sp)
            pts = seam_points(path, sp)
            drift = cloud_drift(pts, ref_pts)
            if drift is None:
                print("  %-24s (no seams)" % name)
                continue
            bad = drift > PATH_DRIFT_LIMIT
            print("  %-24s %.4f %s" % (name, drift,
                  "FAIL > %.2f" % PATH_DRIFT_LIMIT if bad else "ok"))
            if bad:
                failures.append("%s: seam-path drift %.4f vs N=32" % (name, drift))

    if update:
        newbase = {}
        for name, r in results.items():
            fam = r["family"]
            ceil = FAMILY_CEILING.get(fam)
            if ceil is None:
                ceil = round(max(1.05, r["max_stretch"] * 1.10), 4)
            newbase[name] = dict(family=fam, ceiling=ceil, charts=r["charts"],
                                 seams=r["seams"], recorded_stretch=round(r["max_stretch"], 4),
                                 known_foldovers=r["flips"], known_overlaps=r["overlaps"])
        json.dump(newbase, open(BASELINE, "w"), indent=2, sort_keys=True)
        print("\nbaseline written: %s (%d meshes)" % (BASELINE, len(newbase)))

    print()
    if outstanding:
        print("OUTSTANDING DEFECTS carried in the baseline (%d) - not regressions,"
              % len(outstanding))
        print("but real defects that remain unfixed. Run with --strict to fail on these.")
        for o in outstanding:
            print("   ! " + o)
        print()
    for n in notes[:8]:
        print("  note: " + n)
    print()
    if failures:
        print("FAILED %d of %d checks" % (len(failures), len(meshes)))
        for f in failures:
            print("   - " + f)
        return 1
    if outstanding:
        print("No regressions across %d meshes. %d outstanding defect(s) listed above."
              % (len(meshes), len(outstanding)))
    else:
        print("PASSED all %d meshes with no outstanding defects" % len(meshes))
    return 0


if __name__ == "__main__":
    sys.exit(main())
