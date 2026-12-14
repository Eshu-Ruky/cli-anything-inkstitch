"""Whole-design evidence for P9-2m-a (engraving: bare background, trimmed rows).

`photo engrave --remove-background` on a silhouette (horse: plain surround),
the scikit-image logo (plain surround round a disc) and the cameraman
(control: sky and grass are scenery, not a surround, so the whole frame is
sewn with a warning); `--join trim` on the astronaut.  One sheet per case:
source | prediction | engine render (pull 0); summary.json has pieces,
trims and the DST's longest loose thread.

    python docs/evidence/P9-2m-a/run_evidence.py /tmp/sk/x/skimage/data
(how to get the photos: docs/evidence/P9-2m/run_evidence.py)
"""
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
CASES = [
    ("horse_bare", "horse.png", ["--remove-background", "--angle", "20"]),
    ("logo_bare", "logo.png", ["--remove-background", "--angle", "-30"]),
    ("camera_bare_refused", "camera.png", ["--remove-background"]),
    ("astronaut_join_trim", "astronaut.png", ["--join", "trim", "--angle", "30"]),
]


def cli(*args):
    out = subprocess.run(["cli-anything-inkstitch", "--json", *args],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def main(img_dir, work=Path("/tmp/p9_2m_a")):
    from cli_anything_inkstitch.engine_output import decode_machine_file
    work.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name, img, extra in CASES:
        proj = work / f"{name}.json"
        for f in (proj, work / f"{name}.svg"):
            f.unlink(missing_ok=True)
        check, pred = work / f"{name}_render.png", work / f"{name}_pred.png"
        p = cli("photo", "engrave", "--project", str(proj), "--image", str(Path(img_dir) / img),
                "--width-mm", "70", "--pull-comp-mm", "0", "--check", str(check),
                "--preview", str(pred), *extra)
        dst = work / f"{name}.dst"
        cli("--project", str(proj), "export", "file", "--format", "dst", "--out", str(dst),
            "--no-engine-check")
        m = decode_machine_file(str(dst))
        summary[name] = {k: p.get(k) for k in ("pieces", "join", "background", "subject_share",
                                               "trims_added", "needle_points", "warning")}
        summary[name]["fidelity"] = p["check"]["fidelity"]
        summary[name]["dst"] = {k: m[k] for k in ("stitches", "jumps", "trims",
                                                  "longest_thread_mm")}
        render = Image.open(check).convert("RGB")
        w, h = render.size
        prev = Image.open(pred).convert("RGB")
        pw = (prev.width - 16) // 2
        src = prev.crop((0, 0, pw, prev.height)).resize((w, h))
        prd = prev.crop((pw + 16, 0, prev.width, prev.height)).resize((w, h))
        sheet = Image.new("RGB", (w * 3 + 16, h), (128, 128, 128))
        for i, im in enumerate((src, prd, render)):
            sheet.paste(im, (i * (w + 8), 0))
        sheet.save(HERE / f"{name}.png")
        print(name, summary[name])
    (HERE / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
