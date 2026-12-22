#!/usr/bin/env python3
"""Offline distortion regression: collapsed UVs never hide, mirrored UVs
never get mislabeled as proven overlaps. No 3ds Max runtime required.
"""
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import distortion_reference as dr


def check(name, body, predicate):
    with tempfile.TemporaryDirectory(prefix="ruv-disto-") as folder:
        mesh = Path(folder) / (name + ".obj")
        mesh.write_text(body, encoding="utf-8")
        result = dr.measure(mesh)
        assert result is not None and predicate(result), f"{name}: {result}"
        print("PASS:", name, "faces", result["measured"],
              "max", result["max_stretch"], "reversed", result["reversed"])


if __name__ == "__main__":
    # Geometry 2 disjoint planar triangles; second UV area collapses to point.
    check("mixed_collapsed", """v 0 0 0
v 1 0 0
v 0 1 0
v 2 0 0
v 3 0 0
v 2 1 0
vt 0 0
vt 1 0
vt 0 1
vt 0 0
f 1/1 2/2 3/3
f 4/4 5/4 6/4
""", lambda r: r["measured"] == 2 and r["max_stretch"] >= 1e8
       and r["face_ratio"][1] == 0 and r["face_stretch"][1] >= 1e8)
    check("fully_collapsed", """v 0 0 0
v 1 0 0
v 0 1 0
vt 0 0
f 1/1 2/1 3/1
""", lambda r: r["measured"] == 1 and r["max_stretch"] >= 1e8)
    check("perfect_flat", """v 0 0 0
v 1 0 0
v 0 1 0
vt 0 0
vt 1 0
vt 0 1
f 1/1 2/2 3/3
""", lambda r: r["measured"] == 1 and abs(r["max_stretch"]-1) < 1e-9 and r["reversed"] == 0)
    # Mirroring creates a negative orientation, but no UV overlap.
    check("mirrored_flat", """v 0 0 0
v 1 0 0
v 0 1 0
vt 0 0
vt -1 0
vt 0 1
f 1/1 2/2 3/3
""", lambda r: r["measured"] == 1 and abs(r["max_stretch"]-1) < 1e-9 and r["reversed"] == 1)
    print("PASS: distortion evaluator regression (collapsed + mirrored + exact flat)")
