#!/usr/bin/env python3
"""Offline A/B V3.8 comparison on a local TRIANGULATED OBJ (never uploaded).

python -I tests/compare_curvature.py worker /path/to/private_triangulated.obj
Runs both with and without the V3.8 curvature-relief pass using one binary.
Actual 3ds Max Unfold3D may differ from this two-pin LSCM proxy.
"""
import sys
import subprocess
import tempfile
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from evaluate import evaluate


def metrics(r):
    total_area=sum(x.get('area3d') or 0 for x in r['rows'])
    mean=(sum((x.get('area3d') or 0)*(x.get('mean_stretch') or 0)
             for x in r['rows'])/total_area) if total_area else float('nan')
    return {'seams':r['seams'],'charts':r['charts'],
            'non_disk':sum(not x['disk'] for x in r['rows']),
            'flips':sum(x['flips'] or 0 for x in r['rows']),
            'max_LSCM_stretch':max((x['max_stretch'] or 0 for x in r['rows']),default=0),
            'mean_LSCM_stretch':mean}


def main():
    if len(sys.argv)!=3:
        print('Usage: python -I tests/compare_curvature.py <worker> <private_tri.obj>')
        return 2
    worker=Path(sys.argv[1]).resolve();obj=Path(sys.argv[2]).resolve()
    if not worker.is_file() or not obj.is_file():
        print('Worker or OBJ missing',file=sys.stderr);return 2
    with tempfile.TemporaryDirectory(prefix='ruv ab ') as td:
        for label,opts in [('V3.7-equivalent',['--no-curvature-relief']),('V3.8',[])]:
            out=Path(td)/(label+'.seams')
            p=subprocess.run([str(worker),str(obj),str(out),*opts],capture_output=True,text=True,timeout=120)
            if p.returncode:
                raise RuntimeError(f'{label} failed: {p.stderr}')
            print(label,metrics(evaluate(str(obj),str(out))))
    return 0


if __name__=='__main__':sys.exit(main())
