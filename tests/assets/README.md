# tests/assets/ — your own production meshes

The seven primitives in `tests/fixtures.py` prove the planner handles canonical
shapes. They do **not** prove it handles your production work: the asset that
exposed the 5 non-disk charts fixed in V3.5 was a real model, and no primitive
caught that defect.

Drop any number of triangulated `.obj` files here and CI will gate on them too.

```
tests/assets/
  turret.obj
  crate.obj
```

Each is required to produce **zero non-disk charts**. Stretch is reported but
not asserted, because it depends on the shape rather than on a bug.

`.obj` files here are gitignored by default, so proprietary geometry does not
land in a public repo. For a private repo, remove the `tests/assets/*.obj` line
from `.gitignore` to commit them and gate on every push.

To run locally:

```
python3 -I tests/evaluate.py tests/assets/turret.obj tests/assets/turret.seams
python3 -I tests/diagnose.py tests/assets/turret.obj tests/assets/turret.seams
```

`diagnose.py` is the one to reach for when a gate fails: it names each broken
chart, its size, and its share of surface area, so a 2-triangle annulus is not
confused with a 2,000-triangle one.
