#!/usr/bin/env python3
"""Reference implementation of the UV distortion metric, mirroring
UnfoldUV_Distortion.ms line for line.

MaxScript cannot be executed outside 3ds Max, so the .ms cannot be tested
directly here. This twin implements exactly the same math on the same inputs, so
the *algorithm* can be validated against reference geometry even though the
MAXScript bindings cannot. If this file agrees with known-good and known-bad
reference meshes, the formula in the .ms is right and only the API calls remain
to be checked inside Max.

Usage:
    python3 -I tests/distortion_reference.py mesh_with_uvs.obj [--faces N]
"""
import math
import sys


def read_obj(path):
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
    return V, VT, F


def sub(a, b):
    return (a[0]-b[0], a[1]-b[1], a[2]-b[2])


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def length(a):
    return math.sqrt(dot(a, a))


def normalize(a):
    l = length(a)
    return (a[0]/l, a[1]/l, a[2]/l) if l > 1e-15 else (0.0, 0.0, 0.0)


def singular_values(a, b, c, d):
    """Exact closed form for a 2x2 matrix [[a,b],[c,d]]; mirrors uvdSingularValues."""
    m11 = a*a + c*c
    m22 = b*b + d*d
    m12 = a*b + c*d
    tr = m11 + m22
    diff = m11 - m22
    disc = math.sqrt(max(0.0, diff*diff + 4.0*m12*m12))
    l1 = 0.5 * (tr + disc)
    l2 = 0.5 * (tr - disc)
    s1 = math.sqrt(max(0.0, l1))
    # Recover tiny s2 using |det J| / s1 to avoid catastrophic cancellation.
    s2 = abs(a*d - b*c) / s1 if s1 > 1e-30 else 0.0
    return s1, s2


def ramp(ratio, flipped):
    """Mirrors uvdRamp: blue compressed, green uniform, yellow/red stretched."""
    if flipped:
        return (255, 0, 255)
    r = max(ratio, 0.001)
    if r < 1.0:
        t = min(1.0, max(0.0, (r - 0.25) / 0.75))
        return (0, int(60 + 195*t), int(255 - 155*t))
    if r <= 2.0:
        t = r - 1.0
        return (int(255*t), 255, int(100 - 100*t))
    t = min(1.0, (r - 2.0) / 3.0)
    return (255, int(255 - 215*t), 0)


def measure(path):
    V, VT, F = read_obj(path)
    if not VT:
        return None

    # pass 1: triangle data and total areas, so the global scale divides out
    sum3d = sumuv = 0.0
    cache = []
    for cs in F:
        tris = []
        n = len(cs)
        for k in range(1, n - 1):
            A3, B3, C3 = V[cs[0][0]-1], V[cs[k][0]-1], V[cs[k+1][0]-1]
            A2, B2, C2 = VT[cs[0][1]-1], VT[cs[k][1]-1], VT[cs[k+1][1]-1]
            d1, d2 = sub(B3, A3), sub(C3, A3)
            nrm = cross(d1, d2)
            twice = length(nrm)
            if twice <= 1e-12:
                continue
            e1 = normalize(d1)
            e2 = normalize(cross((nrm[0]/twice, nrm[1]/twice, nrm[2]/twice), e1))
            a11, a21 = dot(d1, e1), dot(d1, e2)
            a12, a22 = dot(d2, e1), dot(d2, e2)
            det = a11*a22 - a12*a21
            if abs(det) <= 1e-12:
                continue
            b11, b21 = B2[0]-A2[0], B2[1]-A2[1]
            b12, b22 = C2[0]-A2[0], C2[1]-A2[1]
            uv_area = 0.5 * (b11*b22 - b21*b12)
            sum3d += 0.5 * twice
            sumuv += abs(uv_area)
            tris.append((a11, a21, a12, a22, det, b11, b21, b12, b22, 0.5*twice, uv_area))
        cache.append(tris)

    if sum3d <= 1e-12:
        return None
    # Fully collapsed UVs are bad, not "no UVs". Use scale 1 so collapse
    # remains measurable even when the entire atlas area is zero.
    inv = 1.0 / math.sqrt(sumuv / sum3d) if sumuv > 1e-12 else 1.0

    worst = 0.0
    weighted = wsum = 0.0
    flipped_faces = 0
    area_over2 = 0.0
    measured = 0
    face_stretch, face_ratio, face_flip = [], [], []

    for tris in cache:
        fworst = 0.0
        farea = fw = 0.0
        flipped = False
        for t in tris:
            det = t[4]
            i11, i12 = t[3]/det, -t[2]/det
            i21, i22 = -t[1]/det, t[0]/det
            j11 = (t[5]*i11 + t[7]*i21) * inv
            j12 = (t[5]*i12 + t[7]*i22) * inv
            j21 = (t[6]*i11 + t[8]*i21) * inv
            j22 = (t[6]*i12 + t[8]*i22) * inv
            if t[10] < 0.0:
                flipped = True
            s1, s2 = singular_values(j11, j12, j21, j22)
            tri3 = t[9]
            # Collapse has mathematically infinite stretch. Cap for reporting.
            st = 1e9 if s2 <= 1e-9 else max(s1, 1.0/s2)
            fworst = max(fworst, st)
            farea += (s1*s2) * tri3
            fw += tri3
            weighted += st * tri3
            wsum += tri3
            if st > 2.0:
                area_over2 += tri3
            worst = max(worst, st)
        if fw > 1e-12:
            face_stretch.append(fworst)
            face_ratio.append(farea / fw)
            face_flip.append(flipped)
            if flipped:
                flipped_faces += 1
            measured += 1
        else:
            face_stretch.append(1.0); face_ratio.append(1.0); face_flip.append(False)

    return dict(max_stretch=worst,
                mean_stretch=weighted/wsum if wsum else 0.0,
                flipped=flipped_faces,  # legacy key: negative UV orientation, not overlap
                reversed=flipped_faces,
                pct_over2=100.0*area_over2/wsum if wsum else 0.0,
                measured=measured,
                face_stretch=face_stretch,
                face_ratio=face_ratio,
                face_flip=face_flip)


def main():
    argv = sys.argv[1:]
    args, nshow, i = [], 0, 0
    while i < len(argv):
        if argv[i] == "--faces" and i + 1 < len(argv):
            nshow = int(argv[i + 1]); i += 2; continue
        if not argv[i].startswith("--"):
            args.append(argv[i])
        i += 1
    for path in args:
        r = measure(path)
        if r is None:
            print("%-26s no UVs" % path.split("/")[-1]); continue
        print("%-26s faces=%-6d max=%-10.4f mean=%-8.4f flipped=%-6d over2=%.1f%%"
              % (path.split("/")[-1], r["measured"], r["max_stretch"],
                 r["mean_stretch"], r["reversed"], r["pct_over2"]))
        if nshow:
            order = sorted(range(len(r["face_stretch"])),
                           key=lambda i: -r["face_stretch"][i])[:nshow]
            print("   worst faces (1-based), with the colour the viewport would show:")
            for i in order:
                print("     face %-7d stretch=%-10.3f ratio=%-8.3f rgb=%s%s"
                      % (i+1, r["face_stretch"][i], r["face_ratio"][i],
                         ramp(r["face_ratio"][i], r["face_flip"][i]),
                         "  REVERSED ORIENTATION (not necessarily overlap)" if r["face_flip"][i] else ""))


if __name__ == "__main__":
    main()
