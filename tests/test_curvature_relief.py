#!/usr/bin/env python3
"""Quality gate for V3.8's curvature-relief seam operation.

Checks a developable conical cap where an uncut disk has concentrated angular
curvature at its tip. A short slit should substantially reduce offline LSCM
stretch while preserving one disk chart and zero flips. --no-curvature-relief
must restore the old V3.7 seam plan so regression comparisons remain honest.
"""
from pathlib import Path
import sys
import subprocess
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from evaluate import evaluate, read_seams


def run(worker, obj, out, old=False):
    args=[str(worker), str(obj), str(out)]
    if old:
        args.append('--no-curvature-relief')
    p=subprocess.run(args, capture_output=True, text=True, timeout=90)
    if p.returncode:
        raise AssertionError(f"worker exit={p.returncode}: {p.stderr}")
    return evaluate(str(obj),str(out))


def summary(r):
    return {'seams':r['seams'], 'charts':r['charts'],
            'non_disk':sum(not x['disk'] for x in r['rows']),
            'flips':sum(x['flips'] or 0 for x in r['rows']),
            'max_stretch':max((x['max_stretch'] or 0 for x in r['rows']),default=0)}


def main():
    if len(sys.argv)!=2:
        print('Usage: python -I tests/test_curvature_relief.py <worker>',file=sys.stderr)
        return 2
    worker=Path(sys.argv[1]).resolve()
    obj=Path(__file__).resolve().parent/'fx/conical_cap.obj'
    if not obj.exists():
        raise AssertionError('Generate fixtures with python -I tests/fixtures.py first')
    with tempfile.TemporaryDirectory(prefix='ruv cone ') as td:
        a=Path(td)/'old.seams';b=Path(td)/'new.seams'
        old=summary(run(worker,obj,a,old=True))
        new=summary(run(worker,obj,b))
        print('V3.7-equivalent cone (optimizer disabled):',old)
        print('V3.8 cone (optimizer enabled):        ',new)
        assert old['seams']==0 and old['charts']==1 and old['non_disk']==0,old
        assert new['seams']==2 and new['charts']==1 and new['non_disk']==0,new
        assert new['flips']==0 and new['max_stretch']<1.05,new
        assert old['max_stretch']>1.4 and old['max_stretch']>new['max_stretch']+0.3,(old,new)
    print('PASS: V3.8 curvature relief improves the cone and preserves disk topology')
    return 0


if __name__=='__main__':
    sys.exit(main())
