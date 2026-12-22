#!/usr/bin/env python3
"""Measure an OBJ that already has UVs: implied seams, islands, distortion.

Used to read the reference ("desired") result as a target, in the same units
the evaluator reports, so the two are directly comparable.
"""
import math
import sys
from collections import defaultdict

import numpy as np


def read(path):
    V, VT, F = [], [], []
    for line in open(path, errors="replace"):
        if line.startswith("v "):
            p = line.split(); V.append((float(p[1]), float(p[2]), float(p[3])))
        elif line.startswith("vt "):
            p = line.split(); VT.append((float(p[1]), float(p[2])))
        elif line.startswith("f "):
            cs = []
            for t in line.split()[1:]:
                b = t.split("/")
                cs.append((int(b[0]), int(b[1]) if len(b) > 1 and b[1] else 0))
            F.append(cs)
    return np.array(V), np.array(VT), F


def main(path):
    V, VT, F = read(path)
    edge_uv = defaultdict(set)
    edge_f = defaultdict(list)
    for fi, cs in enumerate(F):
        n = len(cs)
        for k in range(n):
            (v1, t1), (v2, t2) = cs[k], cs[(k + 1) % n]
            key = (min(v1, v2), max(v1, v2))
            edge_uv[key].add((t1, t2) if v1 < v2 else (t2, t1))
            edge_f[key].append(fi)
    seams = {k for k, u in edge_uv.items() if len(edge_f[k]) == 2 and len(u) > 1}

    adj = defaultdict(list)
    for k, fs in edge_f.items():
        if len(fs) == 2 and k not in seams:
            adj[fs[0]].append(fs[1]); adj[fs[1]].append(fs[0])
    seen = [False] * len(F); islands = []
    for s in range(len(F)):
        if seen[s]:
            continue
        st, comp = [s], []
        seen[s] = True
        while st:
            f = st.pop(); comp.append(f)
            for g in adj[f]:
                if not seen[g]:
                    seen[g] = True; st.append(g)
        islands.append(comp)

    # island topology on the cut mesh (texture verts define the cut)
    nondisk = 0
    for comp in islands:
        tris = []
        for fi in comp:
            cs = F[fi]
            for k in range(1, len(cs) - 1):
                tris.append((cs[0][1], cs[k][1], cs[k + 1][1]))
        ed = defaultdict(int)
        for a, b, c in tris:
            for e in ((a, b), (b, c), (c, a)):
                ed[(min(e), max(e))] += 1
        vs = {x for t in tris for x in t}
        chi = len(vs) - len(ed) + len(tris)
        bnd = [e for e, n in ed.items() if n == 1]
        nb = defaultdict(list)
        for a, b in bnd:
            nb[a].append(b); nb[b].append(a)
        seen2 = set(); loops = 0
        for v in nb:
            if v in seen2:
                continue
            loops += 1; st = [v]; seen2.add(v)
            while st:
                x = st.pop()
                for y in nb[x]:
                    if y not in seen2:
                        seen2.add(y); st.append(y)
        if not (chi == 1 and loops == 1):
            nondisk += 1

    # distortion of the existing UVs
    a3 = auv = 0.0; data = []
    for cs in F:
        for k in range(1, len(cs) - 1):
            p0, p1, p2 = V[cs[0][0]-1], V[cs[k][0]-1], V[cs[k+1][0]-1]
            u0, u1, u2 = VT[cs[0][1]-1], VT[cs[k][1]-1], VT[cs[k+1][1]-1]
            d1, d2 = p1 - p0, p2 - p0
            nrm = np.cross(d1, d2); ar2 = np.linalg.norm(nrm)
            if ar2 < 1e-14:
                continue
            e1 = d1 / np.linalg.norm(d1); e2 = np.cross(nrm / ar2, e1)
            A = np.array([[np.dot(d1,e1), np.dot(d2,e1)],[np.dot(d1,e2), np.dot(d2,e2)]])
            if abs(np.linalg.det(A)) < 1e-14:
                continue
            B = np.array([[u1[0]-u0[0], u2[0]-u0[0]],[u1[1]-u0[1], u2[1]-u0[1]]])
            a3 += 0.5*ar2; auv += 0.5*abs(np.linalg.det(B))
            data.append((B @ np.linalg.inv(A), 0.5*ar2))
    inv = 1.0/math.sqrt(auv/a3) if a3 > 0 and auv > 0 else 1.0
    worst = 0.0; ws = 0.0; wsum = 0.0; flips = 0
    for J, ar in data:
        if np.linalg.det(J) < 0: flips += 1
        s = np.linalg.svd(J*inv, compute_uv=False)
        s1, s2 = float(s[0]), float(s[1])
        if s2 < 1e-9: worst = float('inf'); continue
        st = max(s1, 1.0/s2); worst = max(worst, st); ws += st*ar; wsum += ar

    us = VT[:,0]; vs_ = VT[:,1]
    fill = max(us.max()-us.min(), vs_.max()-vs_.min())
    bbox = (us.max()-us.min())*(vs_.max()-vs_.min())
    print("%-24s seams=%-5d islands=%-4d non_disk=%-3d max_stretch=%-9.4f mean=%.4f flips=%-5d fill=%.3f coverage=%.3f"
          % (path.split('/')[-1], len(seams), len(islands), nondisk, worst,
             ws/wsum if wsum else 0, flips, fill, auv/bbox if bbox else 0))


if __name__ == "__main__":
    for p in sys.argv[1:]:
        main(p)
