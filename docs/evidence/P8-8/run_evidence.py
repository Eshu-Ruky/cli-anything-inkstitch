"""Whole-design evidence for P8-8 (photo stitch) and P8-9 (thread painting).

Runs `photo stitch` / `photo paint` through the CLI on sample photos, with
--check (the engine's plan, rendered as 0.37 mm thread on fabric), and
writes one sheet per case: source | predicted thread mix | engine render,
plus summary.json (regions, stitches, measured coverage per level,
Delta-E fidelity, DST jumps/trims/longest loose thread).

The photos are scikit-image's sample data (public domain / CC0:
camera.png, astronaut.png, chelsea.png), not committed:

    pip download scikit-image --no-deps -d /tmp/sk && python -m zipfile -e /tmp/sk/*.whl /tmp/sk/x
    python docs/evidence/P8-8/run_evidence.py /tmp/sk/x/skimage/data
"""
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
CASES = [  # (evidence dir, name, command, image, extra args)
    ("P8-8", "camera_gray", "stitch", "camera.png", ["--gray"]),
    ("P8-8", "chelsea_color6", "stitch", "chelsea.png", ["--thread-count", "6"]),
    ("P8-8", "astronaut_color8", "stitch", "astronaut.png", ["--thread-count", "8"]),
    ("P8-9", "astronaut_paint6", "paint", "astronaut.png", ["--thread-count", "6"]),
    ("P8-9", "astronaut_paint6_fixed", "paint", "astronaut.png",
     ["--thread-count", "6", "--fixed-angle"]),
    ("P8-9", "chelsea_paint4", "paint", "chelsea.png", ["--thread-count", "4"]),
]


def cli(*args):
    out = subprocess.run(["cli-anything-inkstitch", "--json", *args],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def main(img_dir, work=Path("/tmp/p8_photo")):
    from cli_anything_inkstitch.engine_output import decode_machine_file
    work.mkdir(parents=True, exist_ok=True)
    summary = {}
    for evid, name, cmd, img, extra in CASES:
        proj = work / f"{name}.json"
        for f in (proj, work / f"{name}.svg"):
            f.unlink(missing_ok=True)
        check = work / f"{name}_render.png"
        pred = work / f"{name}_pred.png"
        p = cli("photo", cmd, "--project", str(proj), "--image", str(Path(img_dir) / img),
                "--width-mm", "80", "--check", str(check), "--preview", str(pred), *extra)
        dst = work / f"{name}.dst"
        cli("--project", str(proj), "export", "file", "--format", "dst", "--out", str(dst),
            "--no-engine-check")
        machine = decode_machine_file(str(dst))
        render = Image.open(check).convert("RGB")
        w, h = render.size
        prev = Image.open(pred).convert("RGB")       # source | prediction, 2x
        pw = (prev.width - 16) // 2
        src = prev.crop((0, 0, pw, prev.height)).resize((w, h))
        prd = prev.crop((pw + 16, 0, prev.width, prev.height)).resize((w, h), Image.NEAREST)
        sheet = Image.new("RGB", (3 * w + 16, h + 22), (255, 255, 255))
        for i, im in enumerate((src, prd, render)):
            sheet.paste(im, (i * (w + 8), 22))
        ImageDraw.Draw(sheet).text(
            (4, 4), f"{name}: source | predicted thread mix | engine plan render "
            f"(dE render/prediction {p['check']['fidelity']['render_vs_prediction']})",
            fill=(0, 0, 0))
        sheet.save(HERE.parent / evid / f"{name}.png", optimize=True)
        summary[name] = {
            "command": f"photo {cmd} {' '.join(extra)}",
            "threads": [t["color"] for t in p["threads"]],
            "regions": p["regions"], "specks_merged": p["specks_merged"],
            "trims_added": p.get("trims_added"),
            "stitches": machine["stitches"], "jumps": machine["jumps"],
            "trims": machine["trims"], "longest_thread_mm": machine["longest_thread_mm"],
            "fidelity": p["check"]["fidelity"], "levels": p["check"]["levels"],
        }
        print(name, json.dumps(summary[name]["fidelity"]), machine["stitches"])
    for evid in ("P8-8", "P8-9"):
        (HERE.parent / evid / "summary.json").write_text(json.dumps(
            {k: v for k, v in summary.items() if any(c[0] == evid and c[1] == k for c in CASES)},
            indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
