"""P7-2 / P7-3 evidence: `tools auto-overlap` and `tools auto-knockout` on
vector art, judged by where the engine puts the needle.

Run from the repo root:  python docs/evidence/P7-2/make_evidence.py
Needs the Ink/Stitch binary. Writes PNGs and summary.json here and in
../P7-3/.

Designs (px-unit documents, 96 px/in, so the engine's correction is identity):
  landscape -- sky, hills and a lake drawn edge to edge on curved seams, as
               flat vector art arrives (no overlap anywhere), sun on the sky.
  summit    -- the SUMMIT cap logo's art without its lettering: sun behind
               the mountain, snow caps on it, a rule under it (stacked).
  round_patch -- tests/fixtures/reference/round_patch.svg: a fill running
               ~1 mm under its satin border.

Measurements (each checked against a control whose answer is known):
  penetration -- for each colour, how far its needle points reach past its
               ORIGINAL art edge into the shapes sewn after it. Control: the
               untouched design, whose fill rows end at the art edge (pull
               compensation 0), must read ~0.
  hidden_stitches -- needle points of a colour inside the area covered by
               later covering elements (eroded by 0.5 mm). Control: before the
               knockout this must be large where we know shapes stack.
  render diff -- share of 0.5 mm cells whose showing colour (most common
               pixel of the whole-design needle render) changes with a knockout:
               what shows must not change. Controls: the same plan rendered
               twice reads 0; the plan with its last colour block dropped must
               read clearly above the knockout's figure.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

from click.testing import CliRunner
from PIL import Image, ImageDraw
from shapely.geometry import Point
from shapely.ops import unary_union

from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import overlap as ov

HERE = Path(__file__).parent
KO = HERE.parent / "P7-3"
REPO = HERE.parents[2]
PX = 96 / 25.4

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'


def doc(w_mm, h_mm, body):
    w, h = w_mm * PX, h_mm * PX
    return (f'<svg {NS} width="{w:.3f}" height="{h:.3f}" viewBox="0 0 {w:.3f} {h:.3f}">'
            f'<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
            f'<g transform="scale({PX:.6f})">{body}</g></svg>')


# seams as cubics (mm); the lower shape repeats the seam reversed, exactly
SEAM = "C 15,14 25,28 40,20 C 48,16 54,18 60,22"
SEAM_REV = "C 54,18 48,16 40,20 C 25,28 15,14 0,22"
LAKE = "M 30,40 C 32,33 44,31 50,34 C 54,36 56,38 57,40 Z"
LANDSCAPE = doc(60, 40, f"""
<path id="sky" d="M 0,0 L 60,0 L 60,22 {SEAM_REV} Z" fill="#8ec6ea" inkstitch:angle="0"/>
<path id="hill" d="M 0,22 {SEAM} L 60,40 L 57,40 C 56,38 54,36 50,34 C 44,31 32,33 30,40 L 0,40 Z"
      fill="#3f8f3a" inkstitch:angle="60"/>
<path id="lake" d="{LAKE}" fill="#1f4fa8" inkstitch:angle="-30"/>
<path id="sun" d="M 7,9 A 5,5 0 1 0 17,9 A 5,5 0 1 0 7,9 Z" fill="#f2c230" inkstitch:angle="90"/>
""")

SUMMIT = doc(85, 45, """
<path id="sun" d="M 55,14 A 11,11 0 1 0 77,14 A 11,11 0 1 0 55,14 Z" fill="#f08a24" inkstitch:angle="-60"/>
<path id="mountain" d="M 3,33 L 28,8 L 41,21 L 53,11 L 76,33 Z" fill="#1f3a68" inkstitch:angle="15"/>
<path id="snow1" d="M 28,8 L 33.5,13.6 L 30.2,12.5 L 27.7,14.7 L 25.4,12.2 L 23.1,13.3 Z" fill="#ffffff" inkstitch:angle="60"/>
<path id="snow2" d="M 53,11 L 58.8,15.9 L 55.9,15.1 L 53.3,17.0 L 51,15.1 L 49,15.4 Z" fill="#ffffff" inkstitch:angle="60"/>
<path id="rule" d="M 3,35 L 82,35 L 82,37 L 3,37 Z" fill="#1f3a68" inkstitch:angle="0"/>
""")


def cli(*a):
    r = CliRunner().invoke(root, ["--json", *a])
    assert r.exit_code == 0, r.output
    return json.loads(r.stdout) if r.stdout.strip().startswith("{") else r.stdout


def project(tmp, name, text):
    svg = tmp / f"{name}.svg"
    svg.write_text(text, encoding="utf-8")
    p = str(tmp / f"{name}.json")
    cli("document", "open", "--project", p, "--svg", str(svg))
    return p, svg


def plan(p):
    return extract_stitch_blocks(stitch_plan_svg(p))["blocks"]


def items_mm(svg_text):
    """Art areas in mm, by id (user unit here is px)."""
    from lxml import etree
    from shapely import affinity
    r = etree.fromstring(svg_text.encode())
    return {it.id: (it, affinity.scale(it.area, 1 / PX, 1 / PX, origin=(0, 0)))
            for it in ov.collect(r)}


def _rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def block_for(blocks, color):
    """The plan block sewn in this art colour (the engine's thread colour can be off by
    one in a channel: #3f8f3a comes back #3F8F39), nearest within 6 per channel."""
    c = _rgb(color)
    best = min(blocks, key=lambda b: sum(abs(x - y) for x, y in zip(_rgb(b["color"]), c)),
               default=None)
    if best is None or max(abs(x - y) for x, y in zip(_rgb(best["color"]), c)) > 6:
        return None
    return best


def pts_mm(block):
    return [(x / PX, y / PX) for path in block["paths"] for x, y in path]


def penetration(blocks, art, order):
    """mm the needle reaches past each colour's original art edge, into later shapes."""
    out = {}
    for i, name in enumerate(order):
        it, area = art[name]
        later = unary_union([art[n][1] for n in order[i + 1:]]) if i + 1 < len(order) else None
        blk = block_for(blocks, it.color)
        d = [area.exterior.distance(Point(q)) for q in pts_mm(blk)
             if later is not None and not area.contains(Point(q)) and later.contains(Point(q))]
        d.sort()
        out[name] = {"points_past_edge": len(d),
                     "max_mm": round(d[-1], 3) if d else 0.0,
                     "p90_mm": round(d[int(0.9 * (len(d) - 1))], 3) if d else 0.0}
    return out


def outline(im, areas, scale=12):
    """The original art edges, 1 px black, over a render."""
    d = ImageDraw.Draw(im)
    for a in areas:
        for ring in [a.exterior, *a.interiors]:
            d.line([(x * scale, y * scale) for x, y in ring.coords], fill="black", width=1)
    return im


def render(blocks, size_mm, path, scale=12, only=None):
    """Needle path, thread 0.37 mm wide in its colour, in sew order, whole design."""
    w, h = (round(v * scale) for v in size_mm)
    im = Image.new("RGB", (w, h), "white")
    dr = ImageDraw.Draw(im)
    lw = max(1, round(0.37 * scale))
    for b in blocks:
        if only and not any(block_for([b], c) for c in only):
            continue
        col = b["color"] if min(_rgb(b["color"])) < 240 else "#d0d0d0"
        for p in b["paths"]:
            dr.line([(x / PX * scale, y / PX * scale) for x, y in p], fill=col, width=lw)
    if path:
        im.save(path)
    return im


def side_by_side(a, b, path, labels):
    gap = 20
    im = Image.new("RGB", (a.width + b.width + gap, max(a.height, b.height) + 24), "white")
    im.paste(a, (0, 24))
    im.paste(b, (a.width + gap, 24))
    d = ImageDraw.Draw(im)
    d.text((4, 4), labels[0], fill="black")
    d.text((a.width + gap + 4, 4), labels[1], fill="black")
    im.save(path)


def cell_colours(im, scale=12, cell_mm=0.5):
    """What shows in each 0.5 mm cell: its most common pixel colour (white = fabric)."""
    n = max(1, round(cell_mm * scale))
    px = im.load()
    out = {}
    for cy in range(0, im.height - n + 1, n):
        for cx in range(0, im.width - n + 1, n):
            seen = {}
            for y in range(cy, cy + n):
                for x in range(cx, cx + n):
                    seen[px[x, y]] = seen.get(px[x, y], 0) + 1
            out[(cx, cy)] = max(seen, key=seen.get)
    return out


def diff_share(a, b):
    """Share of thread cells (in either render) whose showing colour changed."""
    ca, cb = cell_colours(a), cell_colours(b)
    white = (255, 255, 255)
    cells = [k for k in ca if ca[k] != white or cb[k] != white]
    return sum(ca[k] != cb[k] for k in cells) / len(cells) if cells else 0.0


def count(blocks):
    return sum(len(p) for b in blocks for p in b["paths"])


def hidden_points(blocks, art, order, erode=0.5):
    out = {}
    for i, name in enumerate(order):
        it, area = art[name]
        cov = [art[n][1] for n in order[i + 1:] if art[n][0].covers]
        if not cov:
            continue
        hidden = unary_union(cov).buffer(-erode)
        blk = block_for(blocks, it.color)
        if blk is None:
            out[name] = 0
            continue
        out[name] = sum(hidden.contains(Point(q)) for q in pts_mm(blk))
    return out


def main():
    KO.mkdir(exist_ok=True)
    summary = {}
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)

        # ---- P7-2 overlap on butted art --------------------------------------------------
        p, svg = project(tmp, "landscape", LANDSCAPE)
        art = items_mm(LANDSCAPE)
        order = ["sky", "hill", "lake", "sun"]
        before = plan(p)
        control = penetration(before, art, order)
        res = cli("tools", "auto-overlap", "--project", p)
        after = plan(p)
        summary["landscape_overlap"] = {
            "changes": res["changes"],
            "control_before": control,
            "after": penetration(after, art, order),
            "stitches_before": count(before), "stitches_after": count(after)}
        a = render(before, (60, 40), None)
        b = render(after, (60, 40), None)
        side_by_side(a, b, HERE / "landscape_before_after.png",
                     ("as drawn (edge to edge)", "after tools auto-overlap"))
        # the shapes sewn under others alone, with the art's edges drawn over them
        lower = [art[n][0].color for n in ("sky", "hill")]
        edges = [art[n][1] for n in order]
        side_by_side(outline(render(before, (60, 40), None, only=lower), edges),
                     outline(render(after, (60, 40), None, only=lower), edges),
                     HERE / "landscape_lower_layers.png",
                     ("sky + hill only, as drawn (black: art edges)",
                      "sky + hill only, after auto-overlap"))
        # zoom is only a companion to the whole view: the sky/hill seam at its dip
        za = outline(render(before, (60, 40), None, only=lower), edges)
        zb = outline(render(after, (60, 40), None, only=lower), edges)
        za = za.crop((330, 260, 570, 420)).resize((720, 480), Image.NEAREST)
        zb = zb.crop((330, 260, 570, 420)).resize((720, 480), Image.NEAREST)
        side_by_side(za, zb, HERE / "landscape_seam_zoom.png", ("hill/lake seam, before", "hill/lake seam, after"))
        shutil.copy(svg, HERE / "landscape_after.svg")

        # ---- P7-3 knockout on stacked art --------------------------------------------------
        for name, text, size in (("summit", SUMMIT, (85, 45)),
                                 ("round_patch", (REPO / "tests/fixtures/reference/round_patch.svg")
                                  .read_text(encoding="utf-8"), (85, 85))):
            p, svg = project(tmp, name, text)
            art = items_mm(text)
            order = list(art)
            before = plan(p)
            hid_before = hidden_points(before, art, order)
            res = cli("tools", "auto-knockout", "--project", p)
            after = plan(p)
            hid_after = hidden_points(after, art, order)
            ra, rb = render(before, size, None), render(after, size, None)
            control = diff_share(ra, render(before, size, None))
            # positive control: the same plan without its last colour block must read as changed
            pos_control = diff_share(ra, render(before[:-1], size, None))
            side_by_side(ra, rb, KO / f"{name}_before_after.png",
                         ("before", "after tools auto-knockout"))
            under = {art[n][0].color for n in order[:-1]}
            side_by_side(render(before, size, None, only=under),
                         render(after, size, None, only=under),
                         KO / f"{name}_lower_layers.png",
                         ("lower layers only, before", "lower layers only, after"))
            summary[f"{name}_knockout"] = {
                "changes": res["changes"], "not_worth_it": res.get("not_worth_it", []),
                "skipped": res.get("skipped", []),
                "hidden_points_before": hid_before, "hidden_points_after": hid_after,
                "stitches_before": count(before), "stitches_after": count(after),
                "render_diff_share": round(diff_share(ra, rb), 4),
                "render_diff_control_same": control,
                "render_diff_control_last_block_dropped": round(pos_control, 4)}
            shutil.copy(svg, KO / f"{name}_after.svg")

    (HERE / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
