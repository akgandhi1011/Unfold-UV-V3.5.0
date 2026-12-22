#!/usr/bin/env python3
"""Offline evaluator: does this seam set produce a good unfold?

3ds Max native Unfold3D cannot be run here, so this stands in for it. It builds
the cut mesh exactly as any unwrapper would, checks each chart's topology, runs
a two-pin LSCM proxy and measures scale-invariant distortion.

LSCM is an offline stand-in, not the proprietary Max Unfold3D implementation.
Its distortion and triangle flips are diagnostics, not a prediction of Max's
final UVs. Disk topology is checked on the cut mesh (assuming manifold input),
though non-disk charts can be valid in other UV workflows.

Usage: python3 -I evaluate.py mesh.obj mesh.seams
"""
import math
import sys
from collections import defaultdict

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import lsqr


# ----------------------------------------------------------------- input
def read_obj(path):
    V, F = [], []
    with open(path, errors="replace") as fh:
        for line in fh:
            if line.startswith("v "):
                p = line.split()
                V.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith("f "):
                F.append([int(t.split("/")[0]) for t in line.split()[1:]])
    return np.array(V, dtype=float), F


def read_seams(path):
    s = set()
    with open(path, errors="replace") as fh:
        for line in fh:
            t = line.split()
            if t and t[0] == "SEAM":
                a, b = int(t[1]), int(t[2])
                s.add((min(a, b), max(a, b)))
    return s


# ------------------------------------------------------------- cut mesh
class DSU:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.p[b] = a


def build_charts(V, F, seams):
    """Corner-level union-find across non-seam manifold edges, then chart BFS.

    This is the standard construction: a seam splits texture vertices but not
    geometry vertices, so charts are found on face adjacency that ignores seams.
    """
    start = [0]
    for f in F:
        start.append(start[-1] + len(f))
    nc = start[-1]
    dsu = DSU(nc)

    edge_half = defaultdict(list)
    for fi, f in enumerate(F):
        n = len(f)
        for k in range(n):
            a, b = f[k], f[(k + 1) % n]
            edge_half[(min(a, b), max(a, b))].append((fi, k, a, b))

    adj = defaultdict(list)
    for key, hs in edge_half.items():
        if len(hs) != 2 or key in seams:
            continue
        (f0, k0, a0, _), (f1, k1, a1, _) = hs
        n0, n1 = len(F[f0]), len(F[f1])
        c0, c0n = start[f0] + k0, start[f0] + (k0 + 1) % n0
        c1, c1n = start[f1] + k1, start[f1] + (k1 + 1) % n1
        if a0 == a1:
            dsu.union(c0, c1); dsu.union(c0n, c1n)
        else:
            dsu.union(c0, c1n); dsu.union(c0n, c1)
        adj[f0].append(f1); adj[f1].append(f0)

    # chart components over face adjacency
    seen = [False] * len(F)
    charts = []
    for s in range(len(F)):
        if seen[s]:
            continue
        stack, comp = [s], []
        seen[s] = True
        while stack:
            f = stack.pop(); comp.append(f)
            for g in adj[f]:
                if not seen[g]:
                    seen[g] = True; stack.append(g)
        charts.append(comp)
    return charts, start, dsu, edge_half


def chart_local(V, F, comp, start, dsu):
    """Local vertex indexing + triangle list for one chart."""
    root_to_local = {}
    pos = []
    tris = []
    for f in comp:
        n = len(F[f])
        loc = []
        for k in range(n):
            r = dsu.find(start[f] + k)
            if r not in root_to_local:
                root_to_local[r] = len(pos)
                pos.append(V[F[f][k] - 1])
            loc.append(root_to_local[r])
        for k in range(1, n - 1):
            tris.append((loc[0], loc[k], loc[k + 1]))
    return np.array(pos, dtype=float), tris


def chart_topology(pos, tris):
    """Euler characteristic and boundary-loop count of the cut chart."""
    edges = defaultdict(int)
    for a, b, c in tris:
        for e in ((a, b), (b, c), (c, a)):
            edges[(min(e), max(e))] += 1
    V = len(pos); E = len(edges); Fc = len(tris)
    chi = V - E + Fc
    bnd = [e for e, n in edges.items() if n == 1]
    # count boundary loops
    nb = defaultdict(list)
    for a, b in bnd:
        nb[a].append(b); nb[b].append(a)
    seen = set(); loops = 0
    for v in nb:
        if v in seen:
            continue
        loops += 1
        stack = [v]; seen.add(v)
        while stack:
            x = stack.pop()
            for y in nb[x]:
                if y not in seen:
                    seen.add(y); stack.append(y)
    return chi, loops


# ----------------------------------------------------------------- LSCM
def lscm(pos, tris):
    """Least Squares Conformal Map (Levy et al. 2002) with two pinned vertices."""
    nt, nv = len(tris), len(pos)
    if nt < 1 or nv < 3:
        return None
    rows, cols, vals = [], [], []
    for ti, (a, b, c) in enumerate(tris):
        p0, p1, p2 = pos[a], pos[b], pos[c]
        d1, d2 = p1 - p0, p2 - p0
        nrm = np.cross(d1, d2)
        area2 = np.linalg.norm(nrm)
        if area2 < 1e-14:
            continue
        e1 = d1 / np.linalg.norm(d1)
        e2 = np.cross(nrm / area2, e1)
        # local 2D coordinates
        x = np.array([0.0, np.dot(d1, e1), np.dot(d2, e1)])
        y = np.array([0.0, np.dot(d1, e2), np.dot(d2, e2)])
        dt = math.sqrt(area2)
        W = [complex(x[2] - x[1], y[2] - y[1]),
             complex(x[0] - x[2], y[0] - y[2]),
             complex(x[1] - x[0], y[1] - y[0])]
        for j, vtx in enumerate((a, b, c)):
            wr, wi = W[j].real / dt, W[j].imag / dt
            rows += [2 * ti,     2 * ti,        2 * ti + 1, 2 * ti + 1]
            cols += [vtx,        vtx + nv,      vtx,        vtx + nv]
            vals += [wr,         -wi,           wi,         wr]
    if not rows:
        return None

    # pin the two most distant vertices so the map is determined up to nothing
    d = np.linalg.norm(pos - pos.mean(axis=0), axis=1)
    p_a = int(np.argmax(d))
    p_b = int(np.argmax(np.linalg.norm(pos - pos[p_a], axis=1)))
    if p_a == p_b:
        return None
    span = float(np.linalg.norm(pos[p_b] - pos[p_a]))

    A = coo_matrix((vals, (rows, cols)), shape=(2 * nt, 2 * nv)).tocsr()
    pinned = [p_a, p_a + nv, p_b, p_b + nv]
    pin_val = np.array([0.0, 0.0, span, 0.0])
    free = np.setdiff1d(np.arange(2 * nv), pinned)
    rhs = -A[:, pinned] @ pin_val
    sol = lsqr(A[:, free], rhs, atol=1e-10, btol=1e-10, iter_lim=4000)[0]

    uv = np.zeros(2 * nv)
    uv[free] = sol
    uv[pinned] = pin_val
    return np.column_stack([uv[:nv], uv[nv:]])


def measure(pos, tris, uv):
    """Scale-invariant stretch, area distortion and flip count."""
    a3 = auv = 0.0
    data = []
    for a, b, c in tris:
        p0, p1, p2 = pos[a], pos[b], pos[c]
        d1, d2 = p1 - p0, p2 - p0
        nrm = np.cross(d1, d2); area2 = np.linalg.norm(nrm)
        if area2 < 1e-14:
            continue
        e1 = d1 / np.linalg.norm(d1)
        e2 = np.cross(nrm / area2, e1)
        A = np.array([[np.dot(d1, e1), np.dot(d2, e1)],
                      [np.dot(d1, e2), np.dot(d2, e2)]])
        if abs(np.linalg.det(A)) < 1e-14:
            continue
        B = np.array([[uv[b][0] - uv[a][0], uv[c][0] - uv[a][0]],
                      [uv[b][1] - uv[a][1], uv[c][1] - uv[a][1]]])
        J = B @ np.linalg.inv(A)
        a3 += 0.5 * area2
        auv += 0.5 * abs(np.linalg.det(B))
        data.append((J, 0.5 * area2))
    if not data or a3 < 1e-15 or auv < 1e-15:
        return None
    inv = 1.0 / math.sqrt(auv / a3)

    worst = 0.0; wsum = 0.0; wstretch = 0.0; flips = 0
    for J, ar in data:
        s = np.linalg.svd(J * inv, compute_uv=False)
        s1, s2 = float(s[0]), float(s[1])
        if np.linalg.det(J) < 0:
            flips += 1
        if s2 < 1e-9:
            worst = float("inf")
            wstretch = float("inf")
            wsum += ar
            continue
        st = max(s1, 1.0 / s2)
        worst = max(worst, st)
        wstretch += st * ar; wsum += ar
    return dict(max_stretch=worst,
                mean_stretch=wstretch / wsum if wsum else 0.0,
                flips=flips, area3d=a3)


def evaluate(obj_path, seam_path):
    V, F = read_obj(obj_path)
    seams = read_seams(seam_path)
    charts, start, dsu, _ = build_charts(V, F, seams)

    rows = []
    for comp in charts:
        pos, tris = chart_local(V, F, comp, start, dsu)
        chi, loops = chart_topology(pos, tris)
        is_disk = (chi == 1 and loops == 1)
        r = dict(tris=len(tris), verts=len(pos), chi=chi, loops=loops, disk=is_disk,
                 max_stretch=None, mean_stretch=None, flips=None)
        if is_disk:
            uv = lscm(pos, tris)
            if uv is not None:
                mm = measure(pos, tris, uv)
                if mm:
                    r.update(mm)
        rows.append(r)
    return dict(seams=len(seams), charts=len(charts), rows=rows)


def main():
    if len(sys.argv) < 3:
        print("usage: evaluate.py mesh.obj mesh.seams", file=sys.stderr)
        return 2
    res = evaluate(sys.argv[1], sys.argv[2])
    nd = sum(1 for r in res["rows"] if not r["disk"])
    tot_area = sum(r["area3d"] for r in res["rows"] if r.get("area3d"))
    mx = max((r["max_stretch"] for r in res["rows"] if r["max_stretch"]), default=0)
    mean = 0.0
    if tot_area:
        mean = sum(r["mean_stretch"] * r["area3d"]
                   for r in res["rows"] if r.get("area3d") and r["mean_stretch"]) / tot_area
    flips = sum(r["flips"] or 0 for r in res["rows"])
    print("seams=%d charts=%d non_disk=%d max_stretch=%.4f mean_stretch=%.4f flips=%d"
          % (res["seams"], res["charts"], nd, mx, mean, flips))
    for i, r in enumerate(res["rows"]):
        print("  chart %-2d tris=%-5d chi=%-3d loops=%-2d %s stretch=%s"
              % (i, r["tris"], r["chi"], r["loops"],
                 "disk " if r["disk"] else "NOTDISK",
                 ("%.4f" % r["max_stretch"]) if r["max_stretch"] else "-"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
