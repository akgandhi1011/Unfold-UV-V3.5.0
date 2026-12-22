#!/usr/bin/env python3
"""Explain non-disk cut-mesh charts and their surface-area contribution.

Usage: python -I tests/diagnose.py model.obj output.seams
"""
import argparse
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluate as ev


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("obj", type=Path)
    ap.add_argument("seams", type=Path)
    args = ap.parse_args()
    V, F = ev.read_obj(str(args.obj))
    seams = ev.read_seams(str(args.seams))
    charts, start, dsu, _ = ev.build_charts(V, F, seams)
    total_area, rows = 0.0, []
    for ci, comp in enumerate(charts):
        pos, tris = ev.chart_local(V, F, comp, start, dsu)
        chi, loops = ev.chart_topology(pos, tris)
        area = sum(0.5 * np.linalg.norm(np.cross(pos[b] - pos[a], pos[c] - pos[a]))
                   for a, b, c in tris)
        total_area += area
        rows.append((ci, len(tris), chi, loops, area))
    bad = [r for r in rows if (r[2], r[3]) != (1, 1)]
    bad_area = sum(r[4] for r in bad)
    print(f"{args.obj.name}: charts={len(rows)} non_disk={len(bad)} "
          f"area_share={100 * bad_area / total_area if total_area else 0:.2f}%")
    for ci, nt, chi, loops, area in sorted(bad, key=lambda r: -r[4]):
        print(f"  chart={ci:3} tris={nt:6} chi={chi:3} boundaries={loops:3} "
              f"area_share={100 * area / total_area if total_area else 0:.2f}%")


if __name__ == "__main__":
    main()
