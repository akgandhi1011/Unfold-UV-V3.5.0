#!/usr/bin/env python3
"""Stage 3 segment-independent seam NETWORK regression for rounded boxes.

All 80 variants are checked for: the dedicated planning path, RUVSEAM 1
protocol, six disk charts, an unfragmented seam network, and pose/mesh
invariance. Offline LSCM is checked on 12 base objects (7 cubes, 5 rectangular
boxes). Geometric seam curves are compared in physical space, not by edge count.

The 1-segment chamfer has no mid-fillet mesh edge, so its seam can differ more
from a 32-segment model; it still must retain six charts and zero fragments.
These are offline tests, not proof of native 3ds Max Unfold3D performance.
"""
import argparse
from collections import Counter
from pathlib import Path
import math
import random
import subprocess
import sys
import tempfile
import time

import numpy as np
from scipy.spatial import cKDTree

sys.path.insert(0,str(Path(__file__).resolve().parent))
from rounded_box_stage2 import write_obj
from test_surface_recognition import check_closed_manifold, diagnostics
from run_regression import check_protocol, grade
from evaluate import read_obj, read_seams, build_charts, chart_local, chart_topology

SEGMENTS=(1,2,3,4,5,6,8,10,16,32)
VARIANTS=(('base',{}), ('rotated',{'rotated':True}),
          ('alternate_tri',{'triangulation':1}), ('scale_0p1',{'scale':0.1}),
          ('scale_10',{'scale':10.0}), ('mirrored',{'mirrored':True}),
          ('rectangular',{'half':(6.0,4.0,3.0)}),
          ('face_shuffled',{}))


def run(worker,obj,out,*flags):
    start=time.perf_counter()
    p=subprocess.run([str(worker),str(obj),str(out),*flags],
                     capture_output=True,text=True,timeout=120)
    elapsed=time.perf_counter()-start
    if p.returncode or not out.is_file():
        raise AssertionError(f'{obj.name}: worker failed: {p.stderr}')
    return p,elapsed


def seam_length(v,seams):
    return sum(float(np.linalg.norm(v[a-1]-v[b-1])) for a,b in seams)


def sample_seam_curve(vertices,seams,step=0.08):
    # Equally spaced points along actual 3-D edge segments, so counts can
    # grow with tessellation without causing a false regression.
    points=[]
    for a,b in sorted(seams):
        pa,pb=vertices[a-1],vertices[b-1]
        steps=max(1,int(math.ceil(float(np.linalg.norm(pb-pa))/step)))
        for j in range(steps+1):
            t=j/steps
            points.append((1.0-t)*pa+t*pb)
    return np.array(points,dtype=float)


def check_chart_topology(v,faces,seams):
    charts,start,dsu,_=build_charts(v,faces,seams)
    if len(charts)!=6:
        raise AssertionError(f'Expected 6 contiguous UV regions; got {len(charts)}')
    for idx,comp in enumerate(charts):
        pos,tris=chart_local(v,faces,comp,start,dsu)
        chi,loops=chart_topology(pos,tris)
        if chi!=1 or loops!=1:
            raise AssertionError(f'Chart {idx} is not a disk: chi={chi} loops={loops}')


def check_seam_graph(seams,n):
    deg=Counter()
    for a,b in seams:deg[a]+=1;deg[b]+=1
    hist=Counter(deg.values())
    # Six islands of a subdivided rounded box are bounded by 12 physical
    # fillet-centre curves meeting at the 8 corners. Only degrees 2 and 3
    # are expected; a degree-1 twig indicates unnecessary fragmentation.
    if set(hist)!={2,3} or hist[3]!=8 or hist[2]!=8*n:
        raise AssertionError(f'Fragmented seam network for N={n}: {hist}')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('worker',type=Path)
    parser.add_argument('--baseline-worker',type=Path,help='optional Stage 2 binary to check old routing unchanged')
    args=parser.parse_args()
    worker=args.worker.resolve()
    if not worker.is_file():parser.error(f'worker not found: {worker}')
    ver=subprocess.run([str(worker),'--version'],capture_output=True,text=True,timeout=10)
    if ver.returncode or ver.stdout.strip()!='RotateUV_AutoSeam 3.8.5-consolidated':
        raise AssertionError(f'Wrong Stage 3 version: {ver.stdout.strip()}')
    baseline=args.baseline_worker.resolve() if args.baseline_worker else None

    results={};reference={};times=[]
    with tempfile.TemporaryDirectory(prefix='rotateuv_stage3_') as td:
        td=Path(td)
        for n in SEGMENTS:
            for kind,kw in VARIANTS:
                obj=td/f'rounded_{n:02}_{kind}.obj'
                outfile=td/f'rounded_{n:02}_{kind}.seams'
                write_obj(obj,n,**kw)
                if kind=='face_shuffled':
                    lines=obj.read_text().splitlines()
                    vertices=[line for line in lines if line.startswith('v ')]
                    faces=[line for line in lines if line.startswith('f ')]
                    random.Random(55).shuffle(faces)
                    obj.write_text('\n'.join(vertices+faces)+'\n')
                check_closed_manifold(obj)
                p,elapsed=run(worker,obj,outfile,'--verbose','--diagnose-surfaces')
                times.append(elapsed)
                diagnostics(p.stderr)
                if 'path=rounded-box-region-net' not in p.stderr:
                    raise AssertionError(f'Stage 3 route not selected: N={n}, {kind}')
                check_protocol(obj,outfile)
                seams=read_seams(outfile)
                v,faces=read_obj(obj)
                check_chart_topology(v,faces,seams)
                check_seam_graph(seams,n)
                physical_length=seam_length(v,seams)
                results[n,kind]=(seams,physical_length)
                if kind=='base':
                    reference[n]=(v,seams)
                else:
                    orig,orig_length=results[n,'base']
                    if kind!='rectangular':
                        # Same vertex identities under rigid transformation,
                        # a changed triangle diagonal, mirroring and scaling.
                        if seams!=orig:
                            raise AssertionError(f'Pose/triangulation changed seam layout: N={n} {kind}')
                        scale=0.1 if kind=='scale_0p1' else 10.0 if kind=='scale_10' else 1.0
                        if abs(physical_length/scale-orig_length)>1e-5*max(1.0,orig_length):
                            raise AssertionError(f'Physical seam length changed: N={n} {kind}')
                print(f'PASS N={n:2d} variant={kind:14s} seams={len(seams):3d} charts=6 '
                      f'length={physical_length:.5f} worker_s={elapsed:.3f}',flush=True)

                if kind in ('base','rectangular') and (kind=='base' or n in (1,3,8,16,32)):
                    quality=grade(obj,outfile)
                    # Offline LSCM proxy only; actual Unfold3D is not available.
                    if quality['non_disk'] or quality['flips'] or quality['unsolved']:
                        raise AssertionError(f'Failed offline parameterization: N={n} {kind}: {quality}')
                    if quality['stretch']>1.50:
                        raise AssertionError(f'Excessive offline LSCM stretch: N={n} {kind}: {quality}')
                    print(f'  LSCM N={n:2d} {kind:13s} max_stretch={quality["stretch"]:.4f} '
                          f'flips={quality["flips"]}',flush=True)

        # A 3-D feature curve should be stable under tessellation. Compare
        # densely sampled seam curves, not total numbers of selected edges.
        v32,seams32=reference[32]
        dense32=sample_seam_curve(v32,seams32)
        tree32=cKDTree(dense32)
        normalized_lengths=[]
        for n in SEGMENTS:
            v,s=reference[n]
            normalized_lengths.append(results[n,'base'][1]/10.0)
            pts=sample_seam_curve(v,s)
            d1=tree32.query(pts)[0]
            d2=cKDTree(pts).query(dense32)[0]
            # Normalized by the (unrotated) physical full width of the box.
            error=float(np.quantile(np.concatenate([d1,d2]),0.95))/10.0
            tol=0.10 if n==1 else 0.05
            if error>tol:
                raise AssertionError(f'Geometric seam curve drift N={n}: {error:.4%} > {tol:.1%}')
            print(f'SPATIAL N={n:2d} 95%-curve-distance/box-width={error:.3%}',flush=True)
        if max(normalized_lengths)/min(normalized_lengths)>1.10:
            raise AssertionError(f'Seam physical lengths drift >10%: {normalized_lengths}')

        # Runtime A/B test on problematic N=32; the disabled flag MUST
        # reproduce exact Stage 2/V3.8 behaviour, and must be worse.
        obj=td/'rounded_32_base.obj'
        old=td/'old.seams';new=td/'new.seams'
        run(worker,obj,new)
        run(worker,obj,old,'--no-rounded-box-seams')
        qold=grade(obj,old)
        qnew=grade(obj,new)
        if qold['charts']>=6 or qnew['stretch']>=qold['stretch'] or qnew['flips']!=0:
            raise AssertionError(f'Stage 3 failed to improve N=32: before={qold}, after={qnew}')
        if baseline:
            baseline_out=td/'baseline.seams'
            run(baseline,obj,baseline_out)
            if old.read_bytes()!=baseline_out.read_bytes():
                raise AssertionError('Stage-3 disabled path differs from Stage 2 baseline')
        print(f'AB N=32 Stage2={qold} Stage3={qnew}',flush=True)

    print(f'PASS Stage 3: {len(results)} test meshes (10 segment counts x 8 variants); '
          f'all 6-chart disk layouts, clean seam graphs, exact pose/triangulation invariance; '
          f'worker max {max(times):.3f}s',flush=True)
    return 0

if __name__=='__main__':
    sys.exit(main())
