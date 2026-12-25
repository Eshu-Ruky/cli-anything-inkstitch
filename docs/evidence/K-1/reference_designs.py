"""K-1: the reference designs with a fabric applied, fill underlay inset off and on.

    python docs/evidence/K-1/reference_designs.py

Per design: stitches, trims and longest thread of the exported DST.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
REF = ROOT / "tests" / "fixtures" / "reference"


def cli(*a):
    r = subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "--json", *map(str, a)],
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise RuntimeError(r.stdout + r.stderr)
    return json.loads(r.stdout)


def one(job):
    name, fabric, inset = job
    with tempfile.TemporaryDirectory() as t:
        svg, proj = Path(t) / "d.svg", Path(t) / "p.json"
        shutil.copy(REF / f"{name}.svg", svg)
        cli("document", "open", "--project", proj, "--svg", svg)
        cli("document", "set-fabric", fabric, "--project", proj)
        text = svg.read_text()
        n = len(re.findall(r'inkstitch:fill_underlay_inset_mm="', text))
        if not inset:
            svg.write_text(re.sub(r'\s*inkstitch:fill_underlay_inset_mm="[^"]*"', "", text))
            cli("document", "open", "--project", proj, "--svg", svg, "--force")
        dst = Path(t) / "o.dst"
        cli("export", "file", "--project", proj, "--format", "dst", "--out", dst, "--no-engine-check")
        d = cli("validate", "decode", dst)
        return job, n, d


if __name__ == "__main__":
    jobs = [(p.stem, f, i) for p in sorted(REF.glob("*.svg")) for f in ("cap", "knit") for i in (0, 1)]
    with ThreadPoolExecutor(4) as ex:
        for (name, fabric, inset), n, d in ex.map(one, jobs):
            print(f"{name:18}{fabric:5} inset {'0.4' if inset else 'off'}  fills {n}  "
                  + "  ".join(f"{k} {d.get(k)}" for k in ("stitches", "stitch_count", "trims", "jumps", "longest_thread_mm") if k in d))
