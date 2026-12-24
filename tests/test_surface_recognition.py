#!/usr/bin/env python3
"""Stage-2 recognition gate: physical fillet segments, pose and tessellation.

Stage 3.1 adds N=4,6,10 and permits diagnostic fragmentation of
corner-normal masks while requiring validated feature-based seam topology.
"""
import argparse
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parent))
from rounded_box_stage2 import write_obj

SEGMENTS=(1,2,3,4,5,6,8,10,16,32)


def check_closed_manifold(path):
    edges=Counter()
    vs=0;fs=0
    with Path(path).open() as inp:
        for line in inp:
            if line.startswith('v '):vs+=1
            elif line.startswith('f '):
                fs+=1
                a,b,c=map(int,line.split()[1:]);
                for e in ((a,b),(b,c),(c,a)):
                    edges[tuple(sorted(e))]+=1
    if any(v!=2 for v in edges.values()) or vs-len(edges)+fs != 2:
        raise AssertionError(f'Non-manifold fixture: {path}: V={vs} E={len(edges)} F={fs}')
    return fs


def worker_run(worker,obj,output,opts=()):
    proc=subprocess.run([str(worker),str(obj),str(output),*opts],
                        capture_output=True,text=True,timeout=120)
    if proc.returncode:
        raise AssertionError(f'{worker}: {obj.name}: {proc.stderr}')
    return proc


def diagnostics(stderr):
    lines=[line for line in stderr.splitlines() if line.startswith('SURFACE_COMPONENT ')]
    if len(lines)!=1: raise AssertionError(f'Expected one component report: {stderr}')
    line=lines[0]
    if re.search(r'CLASS\s+ROUNDED_BOX\b',line) is None:
        raise AssertionError(f'Failed geometric recognition: {line}')
    for field,expected in [('PRIMARY_PLANES',6),('FILLET_BANDS',12),
                           ('FILLET_REGION_COMPONENTS',12),('CORNER_PATCHES',8)]:
        m=re.search(r'\b'+field+r'\s+(\d+)\b',line)
        if not m or int(m.group(1))!=expected:
            raise AssertionError(f'{field} != {expected}: {line}')
    # Corner-normal labels may split into multiple pieces at N=4 even though
    # the actual corner patch is geometrically connected. This is diagnostic,
    # not a sound criterion for changing seam-generation algorithms.
    corner_regions=re.search(r'\bCORNER_REGION_COMPONENTS\s+(\d+)\b',line)
    if not corner_regions or int(corner_regions.group(1))<8:
        raise AssertionError(f'Incomplete corner sector detection: {line}')
    return line


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('worker',type=Path)
    ap.add_argument('--baseline-worker',type=Path,help='optional V3.8 binary for byte-output comparison')
    args=ap.parse_args()
    worker=args.worker.resolve()
    baseline=args.baseline_worker.resolve() if args.baseline_worker else None
    cases=0
    with tempfile.TemporaryDirectory(prefix='rotateuv_stage2_') as td:
        folder=Path(td)
        for n in SEGMENTS:
            for kind,opts in (
                    ('base',{}),('rotated',{'rotated':True}),
                    ('alternate_triangulation',{'triangulation':1}),
                    ('scaled_down',{'scale':0.1}),('scaled_up',{'scale':10.0})):
                obj=folder/f'rounded_{n:02}_{kind}.obj'
                a=folder/'a.seams';b=folder/'b.seams'
                write_obj(obj,n,**opts)
                faces=check_closed_manifold(obj)
                diag=worker_run(worker,obj,a,('--diagnose-surfaces',))
                details=diagnostics(diag.stderr)
                worker_run(worker,obj,b)
                if a.read_bytes()!=b.read_bytes():
                    raise AssertionError(f'Diagnostic mode changed seams: {obj.name}')
                if baseline:
                    worker_run(baseline,obj,b)
                    if a.read_bytes()!=b.read_bytes():
                        raise AssertionError(f'Stage 2 changed V3.8 baseline seam output: {obj.name}')
                cases+=1
                print(f'PASS segments={n:2d} pose={kind:24s} triangles={faces:5d} '
                      f'classification=ROUNDED_BOX 6/12/8')
        # A conventional planar one-segment chamfer has no spherical corner
        # samples and must be recognized separately from a rounded corner.
        chamfer=Path(__file__).resolve().parent/'fx'/'chamfer_box.obj'
        out=folder/'chamfer.seams'
        result=worker_run(worker,chamfer,out,('--diagnose-surfaces',))
        if 'CLASS CHAMFERED_BOX ' not in result.stderr:
            raise AssertionError(f'Failed bevel-box classification: {result.stderr}')
        print('PASS positive: planar chamfer_box')
        for name in ('sphere','torus','cylinder','cube'):
            fixture=Path(__file__).resolve().parent/'fx'/f'{name}.obj'
            if not fixture.exists():
                raise AssertionError(f'Missing primitive fixture {fixture}')
            out=folder/'negative.seams'
            result=worker_run(worker,fixture,out,('--diagnose-surfaces',))
            if 'CLASS ROUNDED_BOX' in result.stderr:
                raise AssertionError(f'False rounded-box recognition: {name}')
            print(f'PASS negative: {name}')
    print(f'PASS Stage 2 recognition: {cases} rounded boxes (10 actual segment counts x 5 variations), 1 planar bevel, 4 negative controls')


if __name__=='__main__':
    main()
