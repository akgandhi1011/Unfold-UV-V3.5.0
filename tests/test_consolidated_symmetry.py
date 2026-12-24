#!/usr/bin/env python3
"""Regression gate for the consolidated, six-sector, symmetry-safe AutoSeam worker.

Test sources are procedural only. With --user-obj, an external OBJ can be
triangulated for a PRIVATE diagnostic without committing the user's geometry.
The mirror check measures PHYSICAL 3D seam-curve proximity, not matching edge
indices: an OBJ's polygon triangulation need not be reflection-symmetric.
This is an OFFLINE worker test, not 3ds Max Unwrap UVW runtime validation.
"""
import argparse
import math
from pathlib import Path
import subprocess
import sys
import tempfile

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rounded_box_stage2 import write_obj
from evaluate import read_obj, read_seams, build_charts, chart_local, chart_topology

N_VALUES = (1, 2, 3, 4, 5, 6, 8, 10, 16, 32)


def triangulate_obj(source, dest):
    """Triangulate OBJ polygons without changing geometry vertex identities."""
    verts = []
    faces = []
    for line in source.read_text(encoding='utf-8-sig').splitlines():
        cols = line.split()
        if not cols:
            continue
        if cols[0] == 'v':
            verts.append([float(x) for x in cols[1:4]])
        elif cols[0] == 'f':
            indices = []
            for token in cols[1:]:
                raw = int(token.split('/')[0])
                indices.append(raw if raw > 0 else len(verts) + raw + 1)
            for i in range(1, len(indices)-1):
                faces.append((indices[0], indices[i], indices[i+1]))
    if len(verts) < 3 or not faces:
        raise AssertionError('Private OBJ has no usable triangles')
    with dest.open('w', encoding='utf-8') as out:
        for v in verts:
            out.write('v ' + ' '.join(format(x, '.17g') for x in v) + '\n')
        for f in faces:
            out.write('f ' + ' '.join(map(str, f)) + '\n')


def execute(worker, src, seam, *flags):
    proc = subprocess.run([str(worker), str(src), str(seam), *flags],
                          text=True, capture_output=True, timeout=120)
    if proc.returncode or not seam.is_file():
        raise AssertionError(f'Worker failure on {src}: {proc.stderr}')
    return proc


def evaluate_geometry(src, seam):
    v, f = read_obj(src)
    edges = read_seams(seam)
    regions, start, dsu, _ = build_charts(v, f, edges)
    if len(regions) != 6:
        raise AssertionError(f'Expected six coherent UV regions, got {len(regions)}')
    for idx, chart in enumerate(regions):
        positions, triangles = chart_local(v, f, chart, start, dsu)
        chi, loops = chart_topology(positions, triangles)
        if (chi, loops) != (1, 1):
            raise AssertionError(f'Region {idx} invalid: chi={chi} loops={loops}')
    return v, edges


def mirror_distance(v, edges):
    """95th-percentile mirrored seam-curve distance / bounding box diagonal."""
    v = np.asarray(v, dtype=float)
    bbox = v.max(axis=0) - v.min(axis=0)
    diagonal = float(np.linalg.norm(bbox))
    if not diagonal:
        raise AssertionError('Degenerate test model')
    center = 0.5 * (v.max(axis=0) + v.min(axis=0))
    # Densify relative to smallest bbox axis, so long seams are sampled too.
    step = max(1e-9, float(np.min(bbox)) / 80)
    samples = []
    for a, b in sorted(edges):
        p, q = v[a-1], v[b-1]
        segments = max(1, int(math.ceil(float(np.linalg.norm(q-p)) / step)))
        for i in range(segments+1):
            t = i / segments
            samples.append((1.0-t)*p + t*q)
    points = np.asarray(samples)
    kdtree = cKDTree(points)
    deviations = []
    for axis in range(3):
        mirrored = points.copy()
        mirrored[:,axis] = 2*center[axis] - mirrored[:,axis]
        deviations.append(float(np.quantile(kdtree.query(mirrored)[0], .95)) / diagonal)
    return deviations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('worker', type=Path)
    parser.add_argument('--user-obj', type=Path, help='external private OBJ, never bundled into repository')
    args = parser.parse_args()
    worker = args.worker.resolve()
    version = subprocess.run([str(worker), '--version'], capture_output=True, text=True, timeout=10)
    if version.returncode or version.stdout.strip() != 'RotateUV_AutoSeam 3.8.5-consolidated':
        raise AssertionError(f'Wrong worker: {version.stdout!r}')
    forbidden = subprocess.run([str(worker), '--stage32-feature-net'], capture_output=True, text=True, timeout=10)
    if forbidden.returncode == 0 or 'retired' not in forbidden.stderr:
        raise AssertionError('Asymmetric experimental seam strategy must be unavailable')
    with tempfile.TemporaryDirectory(prefix='ruv_consolidated_') as td:
        td = Path(td)
        for n in N_VALUES:
            src = td/f'fillet_{n}.obj'
            seam = td/f'fillet_{n}.seams'
            write_obj(src, n)
            result = execute(worker, src, seam, '--verbose')
            if 'path=rounded-box-region-net' not in result.stderr:
                raise AssertionError(f'N={n}: geometry recognition path regressed')
            verts, edges = evaluate_geometry(src, seam)
            mirrored = mirror_distance(verts, edges)
            if max(mirrored) > .002:
                raise AssertionError(f'N={n}: asymmetric seam routing: {mirrored}')
            print(f'PASS fillet {n:2d}: six disk charts, {len(edges):3d} seam edges, '
                  f'max mirror q95={max(mirrored):.4%}', flush=True)
        if args.user_obj:
            src = td/'private_geometry_tri.obj'
            triangulate_obj(args.user_obj.resolve(), src)
            seam = td/'private_geometry.seams'
            result = execute(worker, src, seam, '--verbose')
            if 'path=rounded-box-region-net' not in result.stderr:
                raise AssertionError('Private rounded-box test used fallback, not six-region net')
            verts, edges = evaluate_geometry(src, seam)
            mirrored = mirror_distance(verts, edges)
            # OBJ exporter floats and quad diagonals break exact discrete symmetry;
            # compare physical curves, not impossible mirrored triangle indices.
            if max(mirrored) > .012:
                raise AssertionError(f'Private geometry physical seam symmetry failure: {mirrored}')
            print(f'PASS private geometry: six disk charts, {len(edges)} seam edges, '
                  f'max mirror q95={max(mirrored):.4%}', flush=True)
    print('PASS consolidated symmetry gate (offline, not 3ds Max)', flush=True)


if __name__ == '__main__':
    main()
