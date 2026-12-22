#!/usr/bin/env python3
"""Canonical UV test primitives, written as triangulated OBJ.

These are the shapes whose correct seam layout is not a matter of opinion, so
they can be asserted. Quad faces are emitted as two triangles because the
AutoSeam worker reads triangles only.
"""
import math
import os
import sys

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fx")


class Mesh:
    def __init__(self):
        self.v = []
        self.f = []          # list of [i,j,k] 1-based

    def vert(self, x, y, z):
        self.v.append((x, y, z))
        return len(self.v)

    def quad(self, a, b, c, d):
        self.f.append([a, b, c])
        self.f.append([a, c, d])

    def tri(self, a, b, c):
        self.f.append([a, b, c])

    def ngon(self, idx):
        for k in range(1, len(idx) - 1):
            self.f.append([idx[0], idx[k], idx[k + 1]])

    def write(self, path):
        with open(path, "w") as fh:
            fh.write("# RotateUV test fixture\n")
            for x, y, z in self.v:
                fh.write("v %.17g %.17g %.17g\n" % (x, y, z))
            for a, b, c in self.f:
                fh.write("f %d %d %d\n" % (a, b, c))


def ring(m, r, z, n):
    return [m.vert(r * math.cos(2 * math.pi * i / n),
                   r * math.sin(2 * math.pi * i / n), z) for i in range(n)]


def cube(size=10.0):
    m = Mesh(); s = size / 2
    ids = {}
    for z in (-s, s):
        for y in (-s, s):
            for x in (-s, s):
                ids[(x, y, z)] = m.vert(x, y, z)
    c = lambda i, j, k: ids[(i * s, j * s, k * s)]
    m.quad(c(-1,-1,-1), c(1,-1,-1), c(1,1,-1), c(-1,1,-1))
    m.quad(c(-1,-1, 1), c(-1,1, 1), c(1,1, 1), c(1,-1, 1))
    m.quad(c(-1,-1,-1), c(-1,-1,1), c(1,-1,1), c(1,-1,-1))
    m.quad(c(-1, 1,-1), c(1, 1,-1), c(1,1, 1), c(-1,1, 1))
    m.quad(c(-1,-1,-1), c(-1, 1,-1), c(-1,1,1), c(-1,-1,1))
    m.quad(c( 1,-1,-1), c( 1,-1, 1), c(1,1, 1), c( 1,1,-1))
    return m


def cylinder(r=5.0, h=14.0, n=24):
    m = Mesh()
    b = ring(m, r, -h/2, n); t = ring(m, r, h/2, n)
    for i in range(n):
        j = (i + 1) % n
        m.quad(b[i], b[j], t[j], t[i])
    m.ngon(list(reversed(b))); m.ngon(t)
    return m


def hollow_tube(ro=6.0, ri=4.0, h=10.0, n=24):
    m = Mesh()
    ob = ring(m, ro, -h/2, n); ot = ring(m, ro, h/2, n)
    ib = ring(m, ri, -h/2, n); it = ring(m, ri, h/2, n)
    for i in range(n):
        j = (i + 1) % n
        m.quad(ob[i], ob[j], ot[j], ot[i])
        m.quad(it[i], it[j], ib[j], ib[i])
        m.quad(ot[i], ot[j], it[j], it[i])
        m.quad(ib[i], ib[j], ob[j], ob[i])
    return m


def torus(R=8.0, r=2.5, nm=24, nn=12):
    m = Mesh(); g = []
    for i in range(nm):
        a = 2 * math.pi * i / nm
        row = []
        for j in range(nn):
            b = 2 * math.pi * j / nn
            rr = R + r * math.cos(b)
            row.append(m.vert(rr * math.cos(a), rr * math.sin(a), r * math.sin(b)))
        g.append(row)
    for i in range(nm):
        for j in range(nn):
            i2, j2 = (i + 1) % nm, (j + 1) % nn
            m.quad(g[i][j], g[i2][j], g[i2][j2], g[i][j2])
    return m


def sphere(r=6.0, n=20, rings=12):
    m = Mesh()
    N = m.vert(0, 0, r); S = m.vert(0, 0, -r)
    lat = []
    for k in range(1, rings):
        phi = math.pi * k / rings
        z = r * math.cos(phi); rr = r * math.sin(phi)
        lat.append([m.vert(rr * math.cos(2*math.pi*i/n), rr * math.sin(2*math.pi*i/n), z)
                    for i in range(n)])
    for i in range(n):
        j = (i + 1) % n
        m.tri(N, lat[0][i], lat[0][j])
        m.tri(S, lat[-1][j], lat[-1][i])
    for k in range(len(lat) - 1):
        for i in range(n):
            j = (i + 1) % n
            m.quad(lat[k][i], lat[k+1][i], lat[k+1][j], lat[k][j])
    return m


def lathe(radii=(5.0, 3.0, 6.0, 3.0, 5.0), zs=(-10, -5, 0, 5, 10), n=20):
    m = Mesh()
    rings = [ring(m, r, z, n) for r, z in zip(radii, zs)]
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k+1]
        for i in range(n):
            j = (i + 1) % n
            m.quad(a[i], a[j], b[j], b[i])
    m.ngon(list(reversed(rings[0]))); m.ngon(rings[-1])
    return m


def chamfer_box(size=10.0, cham=1.2):
    """Box with bevelled edges: the hard-surface case. Built as a rounded cube
    by clamping a subdivided cube onto the box faces."""
    m = Mesh(); s = size / 2; c = cham
    # 6 face quads inset by the chamfer, plus 12 edge strips and 8 corner tris
    pts = {}
    def P(x, y, z):
        k = (round(x, 6), round(y, 6), round(z, 6))
        if k not in pts:
            pts[k] = m.vert(*k)
        return pts[k]
    inner = s - c
    # axis-aligned faces
    for axis in range(3):
        for sign in (-1, 1):
            quad = []
            for du, dv in ((-1,-1), (1,-1), (1,1), (-1,1)):
                co = [0, 0, 0]
                co[axis] = sign * s
                co[(axis+1) % 3] = du * inner
                co[(axis+2) % 3] = dv * inner
                quad.append(P(*co))
            if sign > 0:
                m.quad(*quad)
            else:
                m.quad(*reversed(quad))
    # edge strips along each axis
    for axis in range(3):
        u, v = (axis+1) % 3, (axis+2) % 3
        for su in (-1, 1):
            for sv in (-1, 1):
                a, b = [0,0,0], [0,0,0]
                a[axis] = -inner; b[axis] = inner
                strip = []
                for t in (0, 1):
                    base = a if t == 0 else b
                    p1 = list(base); p1[u] = su*inner; p1[v] = sv*s
                    p2 = list(base); p2[u] = su*s;     p2[v] = sv*inner
                    strip.append((P(*p1), P(*p2)))
                (q1, q2), (q3, q4) = strip
                if su*sv > 0:
                    m.quad(q1, q2, q4, q3)
                else:
                    m.quad(q1, q3, q4, q2)
    return m


def annulus(inner=2.0, outer=5.0, n=24):
    """Flat washer: two real boundaries that require a radial opening for a disk."""
    m = Mesh()
    a = ring(m, inner, 0.0, n)
    b = ring(m, outer, 0.0, n)
    for i in range(n):
        j = (i + 1) % n
        m.quad(a[i], b[i], b[j], a[j])
    return m


def conical_cap(n=48):
    """Developable open cone with an interior tip: disk topology alone is not enough.

    Without a seam from the tip to the outer boundary the LSCM proxy stretches
    the cone; exposing the angle-defect singularity produces a near-isometry.
    Two rings force the relief path to have two edges (not a cosmetic twig).
    """
    m=Mesh()
    apex=m.vert(0.0,0.0,4.0)
    outer=ring(m,3.0,0.0,n)
    inner=ring(m,1.5,2.0,n)
    for i in range(n):
        j=(i+1)%n
        m.tri(apex,inner[i],inner[j])
        m.tri(inner[i],outer[i],outer[j])
        m.tri(inner[i],outer[j],inner[j])
    return m


def compound_asset():
    """Original procedural assembly, not a customer/reference production model."""
    m = Mesh()
    for part, offset in ((cube(), (-27.0, 0.0, 0.0)),
                         (cylinder(), (0.0, 0.0, 0.0)),
                         (torus(), (28.0, 0.0, 0.0)),
                         (annulus(), (0.0, 24.0, 0.0))):
        base = len(m.v)
        dx, dy, dz = offset
        m.v.extend((x + dx, y + dy, z + dz) for x, y, z in part.v)
        m.f.extend([idx + base for idx in tri] for tri in part.f)
    return m


FIXTURES = {
    "cube": cube,
    "cylinder": cylinder,
    "hollow_tube": hollow_tube,
    "torus": torus,
    "sphere": sphere,
    "lathe": lathe,
    "chamfer_box": chamfer_box,
    "annulus": annulus,
    "compound_asset": compound_asset,
    "conical_cap": conical_cap,
}

if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for name, fn in FIXTURES.items():
        m = fn()
        p = os.path.join(OUT, name + ".obj")
        m.write(p)
        print("%-14s verts=%-6d tris=%d" % (name, len(m.v), len(m.f)))
