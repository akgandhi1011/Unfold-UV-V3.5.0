#!/usr/bin/env python3
"""Compare compiled workers on generated fixtures (and optional private assets).

Usage: python -I tests/sweep.py worker_v35 worker_v36 [--mesh-dir tests/fx]
No hard-coded developer paths. Does not ship private customer meshes.
"""
import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_regression import grade


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workers", type=Path, nargs="+", help="two or more worker executables")
    parser.add_argument("--mesh-dir", type=Path, default=Path(__file__).resolve().parent / "fx")
    args = parser.parse_args()
    workers = [w.resolve() for w in args.workers]
    meshes = sorted(args.mesh_dir.glob("*.obj"))
    if not meshes:
        parser.error("No OBJs found; run python -I tests/fixtures.py or supply --mesh-dir")
    print("mesh".ljust(22) + " | " + " | ".join(w.name[:34].ljust(34) for w in workers))
    with tempfile.TemporaryDirectory(prefix="ruv_sweep_") as tmp:
        for mesh in meshes:
            cols = []
            for j, worker in enumerate(workers):
                seam = Path(tmp) / f"s{j}.seams"
                p = subprocess.run([str(worker), str(mesh), str(seam)],
                                   capture_output=True, text=True, timeout=120)
                if p.returncode:
                    cols.append(f"FAILED {p.returncode}".ljust(34))
                    continue
                x = grade(mesh, seam)
                cols.append((f"sm={x['seams']} ch={x['charts']} "
                             f"nd={x['non_disk']} fl={x['flips']} "
                             f"st={x['stretch']:.2f}").ljust(34))
            print(mesh.name[:22].ljust(22) + " | " + " | ".join(cols))


if __name__ == "__main__":
    main()
