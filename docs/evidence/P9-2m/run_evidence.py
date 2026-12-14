"""Whole-design evidence for P9-2m (engraving-style photo stitch).

Runs `photo engrave` through the CLI on sample photos with --check (the
engine's plan rendered as 0.37 mm thread on fabric) and writes one sheet
per case: source | predicted thread-on-fabric | engine render | engine
render seen from arm's length (linear-light blur, one row pitch), plus
summary.json (rows, stitches, Delta-E, DST jumps/trims/longest thread).
Each case runs at pull 0 (so the render can be held to the tone model)
and at the default pull (what is sewn).

Photos: scikit-image sample data (public domain / CC0), not committed:

    pip download scikit-image --no-deps -d /tmp/sk && python -m zipfile -e /tmp/sk/*.whl /tmp/sk/x
    python docs/evidence/P9-2m/run_evidence.py /tmp/sk/x/skimage/data
"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

HERE = Path(__file__).resolve().parent
CASES = [  # (name, image, width mm, extra args)
    ("camera_rows0", "camera.png", 80, []),
    ("astronaut_rows30", "astronaut.png", 70, ["--angle", "30"]),
    ("astronaut_navy_white", "astronaut.png", 70, ["--angle", "-30", "--fabric", "#1d2238"]),
    ("chelsea_pitch1", "chelsea.png", 80, ["--pitch-mm", "1.0", "--angle", "15"]),
]


def cli(*args):
    out = subprocess.run(["cli-anything-inkstitch", "--json", *args],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def main(img_dir, work=Path("/tmp/p9_2m")):
    from cli_anything_inkstitch.engine_output import decode_machine_file
    from cli_anything_inkstitch.trace import photo_stitch as ps
    work.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name, img, width, extra in CASES:
        for pull in ("0", None):
            tag = name + ("_pull0" if pull == "0" else "")
            proj = work / f"{tag}.json"
            for f in (proj, work / f"{tag}.svg"):
                f.unlink(missing_ok=True)
            check, pred = work / f"{tag}_render.png", work / f"{tag}_pred.png"
            args = ["photo", "engrave", "--project", str(proj), "--image",
                    str(Path(img_dir) / img), "--width-mm", str(width),
                    "--check", str(check), "--preview", str(pred), *extra]
            if pull is not None:
                args += ["--pull-comp-mm", pull]
            p = cli(*args)
            dst = work / f"{tag}.dst"
            cli("--project", str(proj), "export", "file", "--format", "dst", "--out", str(dst),
                "--no-engine-check")
            m = decode_machine_file(str(dst))
            summary[tag] = {k: p[k] for k in ("rows", "row_pitch_mm", "angle", "needle_points",
                                              "longest_stitch_mm", "row_share", "thread", "fabric")}
            summary[tag]["check"] = p["check"]
            summary[tag]["dst"] = {k: m[k] for k in ("stitches", "jumps", "trims",
                                                     "longest_thread_mm")}
            render = Image.open(check).convert("RGB")
            w, h = render.size
            prev = Image.open(pred).convert("RGB")
            pw = (prev.width - 16) // 2
            src = prev.crop((0, 0, pw, prev.height)).resize((w, h))
            prd = prev.crop((pw + 16, 0, prev.width, prev.height)).resize((w, h))
            sig = 8 * p["row_pitch_mm"] / 2          # render is 8 px/mm
            lin = gaussian_filter(ps._to_linear(np.asarray(render)), (sig, sig, 0))
            far = Image.fromarray(ps._to_srgb8(lin), "RGB")
            sheet = Image.new("RGB", (w * 4 + 24, h), (128, 128, 128))
            for i, im in enumerate((src, prd, render, far)):
                sheet.paste(im, (i * (w + 8), 0))
            sheet.save(HERE / f"{tag}.png")
            print(tag, summary[tag]["check"]["fidelity"], summary[tag]["dst"])
    (HERE / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    main(sys.argv[1])
