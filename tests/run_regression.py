#!/usr/bin/env python3
"""Portable AutoSeam regression checks. Requires numpy and scipy.

Usage:
    python -I tests/fixtures.py
    python -I tests/run_regression.py path/to/RotateUV_AutoSeam.exe
    python -I tests/run_regression.py ./worker --asset /path/triangulated.obj

The optional asset remains local: it is never copied into or uploaded with CI.
"""
import argparse
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evaluate as ev

HERE = Path(__file__).resolve().parent
EXPECTED_SEAMS = {
    "cube": 10,
    "cylinder": 49,
    "hollow_tube": 100,
    "torus": 36,
    "sphere": 12,
    "lathe": 104,
    "chamfer_box": 7,
    "annulus": 1,
    "compound_asset": 96,
    "conical_cap": 2,
}
EXPECTED_CHARTS = {
    "cube": 4, "cylinder": 3, "hollow_tube": 4,
    "torus": 1, "sphere": 1, "lathe": 6, "chamfer_box": 1,
    "annulus": 1, "compound_asset": 9, "conical_cap": 1,
}


def call_worker(worker, mesh, seam):
    proc = subprocess.run([str(worker), str(mesh), str(seam)],
                          capture_output=True, text=True, timeout=120)
    if proc.returncode:
        raise AssertionError(f"worker failed on {mesh.name} (exit={proc.returncode}): {proc.stderr.strip()}")
    if not seam.is_file():
        raise AssertionError(f"worker did not write {seam}")
    return seam.read_bytes()


def check_protocol(mesh, seam):
    lines = seam.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "RUVSEAM 1" or lines[-1] != "END":
        raise AssertionError("Bad RUVSEAM 1 header/trailer")
    header = {}
    edges = []
    for line in lines[1:-1]:
        cells = line.split()
        key = cells[0]
        if key == "SEAM":
            if len(cells) != 3 or not all(re.fullmatch(r"[0-9]+", x) for x in cells[1:]):
                raise AssertionError("Bad SEAM record")
            a, b = map(int, cells[1:]); edges.append((a, b))
        else:
            if key in header:
                raise AssertionError(f"Duplicate header: {key}")
            header[key] = " ".join(cells[1:])
    for key in ("COMPONENTS", "FAILED_COMPONENTS", "UNMATCHED_TRIANGLES", "POLICY", "SEAMS"):
        if key not in header:
            raise AssertionError(f"Missing protocol field {key}")
    if header["POLICY"] != "PROFESSIONAL_MINIMAL_SEAMS":
        raise AssertionError("Policy changed")
    if header["FAILED_COMPONENTS"] != "0" or header["UNMATCHED_TRIANGLES"] != "0":
        raise AssertionError("Worker reports unprocessed geometry")
    if int(header["SEAMS"]) != len(edges):
        raise AssertionError("Declared seam count differs from output")
    if edges != sorted(set(edges)) or any(a >= b for a, b in edges):
        raise AssertionError("Output seams are duplicate, out of order, or not normalized")
    V, F = ev.read_obj(mesh)
    edge_faces = {}
    for f in F:
        for a, b in zip(f, f[1:] + f[:1]):
            k = (min(a, b), max(a, b))
            edge_faces[k] = edge_faces.get(k, 0) + 1
    for edge in edges:
        if edge not in edge_faces:
            raise AssertionError(f"Nonexistent edge in output: {edge}")
        if edge_faces[edge] == 1:
            raise AssertionError(f"True mesh boundary emitted as seam: {edge}")
    return int(header["COMPONENTS"]), len(edges)


def grade(mesh, seam):
    res = ev.evaluate(str(mesh), str(seam))
    nd = sum(not x["disk"] for x in res["rows"])
    flips = sum(x["flips"] or 0 for x in res["rows"])
    stretch = max((x["max_stretch"] or 0 for x in res["rows"]), default=0)
    unsolved = sum(x["disk"] and x["max_stretch"] is None for x in res["rows"])
    return dict(seams=res["seams"], charts=res["charts"], non_disk=nd,
                flips=flips, stretch=stretch, unsolved=unsolved)


def invalid_input_tests(worker, folder):
    cases = {
        "out_of_range": "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 4\n",
        "zero_index": "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 0 2 3\n",
        "negative_out_of_range": "v 0 0 0\nv 1 0 0\nv 0 1 0\nf -4 -2 -1\n",
        "repeated": "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 1 3\n",
        "collinear": "v 0 0 0\nv 1 0 0\nv 2 0 0\nf 1 2 3\n",
        "nan": "v nan 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n",
        "quad": "v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\n",
        "bad_uv": "v 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nf 1/2 2/1 3/1\n",
        "junk_vertex": "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1oops 2 3\n",
        "junk_uv": "v 0 0 0\nv 1 0 0\nv 0 1 0\nvt 0 0\nf 1/1oops 2/1 3/1\n",
    }
    for label, body in cases.items():
        inp, out = folder / f"invalid_{label}.obj", folder / f"invalid_{label}.seams"
        inp.write_text(body)
        proc = subprocess.run([str(worker), str(inp), str(out)], capture_output=True, text=True, timeout=20)
        if proc.returncode == 0 or out.exists():
            raise AssertionError(f"Invalid OBJ unexpectedly succeeded: {label}")
    valid = folder / "relative_indices.obj"
    valid.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf -3 -2 -1\n")
    call_worker(worker, valid, folder / "relative_indices.seams")
    print(f"PASS | {len(cases)} malformed OBJ cases rejected; negative OBJ vertex indices accepted")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("worker", type=Path, help="compiled AutoSeam executable")
    ap.add_argument("--asset", type=Path, help="optional private triangulated OBJ (kept local)")
    args = ap.parse_args()
    worker = args.worker.resolve()
    if not worker.is_file():
        ap.error(f"Worker not found: {worker}")
    version = subprocess.run([str(worker), "--version"], capture_output=True, text=True, timeout=15)
    if version.returncode or not re.fullmatch(r"RotateUV_AutoSeam 3\.8\.5-consolidated\s*", version.stdout):
        raise AssertionError(f"Bad worker version: {version.stdout!r} / {version.stderr!r}")

    with tempfile.TemporaryDirectory(prefix="ruv regression ") as td:
        outdir = Path(td)
        for name, expected in EXPECTED_SEAMS.items():
            obj = HERE / "fx" / (name + ".obj")
            if not obj.is_file():
                raise AssertionError(f"Missing fixture {obj}; run python -I tests/fixtures.py first")
            seam = outdir / (name + ".seams")
            first = call_worker(worker, obj, seam)
            second = call_worker(worker, obj, seam)
            if first != second:
                raise AssertionError(f"Non-deterministic output: {name}")
            _, count = check_protocol(obj, seam)
            r = grade(obj, seam)
            print(f"{name:15} seams={count:3} charts={r['charts']:2} non_disk={r['non_disk']} "
                  f"flips={r['flips']} LSCM_stretch={r['stretch']:.4f}")
            if count != expected or r["charts"] != EXPECTED_CHARTS[name]:
                raise AssertionError(f"Primitive seam/chart baseline changed: {name}")
            if r["non_disk"] or r["flips"] or r["unsolved"] or not math.isfinite(r["stretch"]):
                raise AssertionError(f"Unusable seam plan: {name}: {r}")
        invalid_input_tests(worker, outdir)
        if args.asset:
            obj = args.asset.resolve()
            if not obj.is_file():
                raise AssertionError(f"Private asset not found: {obj}")
            seam = outdir / "external_asset.seams"
            call_worker(worker, obj, seam)
            check_protocol(obj, seam)
            r = grade(obj, seam)
            print(f"PRIVATE ASSET: {obj.name}: {r}")
            if r["non_disk"]:
                raise AssertionError(f"Private asset has {r['non_disk']} non-disk charts")
    print("PASS: all Stage 3 worker protocol, quality and input-safety regression checks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
