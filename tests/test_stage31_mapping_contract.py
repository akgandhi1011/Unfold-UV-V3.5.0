#!/usr/bin/env python3
"""Offline Stage 3.1 seam-ID to editable-face-edge contract.

This is NOT an Autodesk 3ds Max UVW runtime test. The UVW face topology is
simulated from input polygon boundaries.  This verifies the worker's RUVSEAM
output is representable by actual polygon edges rather than triangle diagonals.

Usage:
  python stage31_mapping_contract.py /path/to/RotateUV_AutoSeam [--obj-zip /path/to/10.zip]
"""
import argparse
from pathlib import Path
import random
import subprocess
import tempfile
import zipfile
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))


def source_obj(txt):
    verts=[];polys=[]
    for line in txt.splitlines():
        t=line.strip().split()
        if not t:continue
        if t[0]=='v':verts.append([float(k) for k in t[1:4]])
        elif t[0]=='f':
            poly=[]
            for s in t[1:]:
                i=int(s.split('/')[0]);poly.append(i if i>0 else len(verts)+i+1)
            polys.append(poly)
    return verts,polys


def pairs(polys):
    return {(min(a,b),max(a,b)) for f in polys for a,b in zip(f,f[1:]+f[:1])}


def tri_obj(v,polys):
    lines=['v %.10g %.10g %.10g'%tuple(p) for p in v]
    for f in polys:
        for k in range(1,len(f)-1):lines.append('f %d %d %d'%(f[0],f[k],f[k+1]))
    return '\n'.join(lines)+'\n'


def get_seams(worker,obj,output):
    proc=subprocess.run([str(worker),str(obj),str(output),'--verbose','--diagnose-surfaces'],capture_output=True,text=True,timeout=120)
    if proc.returncode:raise AssertionError(f'Worker failure {proc.returncode}: {proc.stderr}')
    seam=set()
    for line in output.read_text().splitlines():
        words=line.split()
        if words and words[0]=='SEAM':
            if len(words)!=3:raise AssertionError('Malformed seam')
            a,b=map(int,words[1:]);seam.add((min(a,b),max(a,b)))
    if not seam:raise AssertionError('No seam edges')
    if 'path=rounded-box-region-net' not in proc.stderr:raise AssertionError('Rounded-box recognition route not used')
    return seam


def evaluate(name,src,worker,d):
    v,poly=source_obj(src)
    obj=d/f'{name}.obj';out=d/f'{name}.seams'
    obj.write_text(tri_obj(v,poly))
    seam=get_seams(worker,obj,out)
    valid=pairs(poly)
    hits=seam.intersection(valid)
    if hits!=seam:raise AssertionError(f'{name}: {len(seam-hits)} of {len(seam)} cuts are not polygon edges')
    # Fault injection: a UVW modifier with unrelated geom-vertex numbering
    # must never be treated as 100% accurately mapped from worker indices.
    perm=list(range(1,len(v)+1))
    random.Random(13579).shuffle(perm)
    shuffled_uv_faces=[[perm[i-1] for i in f] for f in poly]
    false_hits=seam.intersection(pairs(shuffled_uv_faces))
    if len(false_hits)>=len(seam):raise AssertionError(f'{name}: reindexed UV geometry did not trigger mismatch')
    print(f'PASS {name:13s}: V={len(v):4d} polys={len(poly):4d} cut_edges={len(seam):3d} '
          f'polygons_match={len(hits)}/{len(seam)} reindexed_uv_match={len(false_hits)}/{len(seam)}')


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('worker',type=Path)
    ap.add_argument('--obj-zip',type=Path,default=None)
    args=ap.parse_args()
    worker=args.worker.resolve()
    with tempfile.TemporaryDirectory(prefix='ruv_stage31_') as tmp:
        d=Path(tmp)
        if args.obj_zip:
            with zipfile.ZipFile(args.obj_zip) as z:
                for name in ('1','3','6','8','10','16'):
                    evaluate('user_'+name,z.read(name+'.obj').decode('utf-8'),worker,d)
        else:
            from rounded_box_stage2 import write_obj
            for n in (1,2,3,4,5,6,8,10,16,32):
                obj=d/f'fixture_{n}.obj'
                write_obj(obj,n)
                evaluate(f'procedural_{n}',obj.read_text(),worker,d)
    print('PASS: offline correspondence tests; 3ds Max UVW bindings still require interactive verification.')
if __name__=='__main__':sys.exit(main())
