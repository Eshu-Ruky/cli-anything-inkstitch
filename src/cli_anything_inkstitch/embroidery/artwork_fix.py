"""Fix what the artwork comparison found, and compare again (`artwork fix`).

The loop works on a private copy of the project and hands back the best
version it reached; the caller writes that to the real project as one undo
step. Each round draws the engine's plan, scores it (artwork_check), and lets
every fixer below answer the spots it understands:

* thread between shapes: `trim_after` on the shape sewn before it (engine
  reader: lib/elements/element.py EmbroideryElement.trim_after), only where
  the thread lies in sight. A hidden one is left: each trim costs time.
* wrong colour: the element takes the artwork's colour.
* rows or satin stitches too far apart: the fabric's own spacing.
* a hole sewn shut: half the pull compensation on the shapes around it.
* artwork nothing is sewn on: that piece is traced from the artwork and added
  as a fill, or as a small satin when it is a dot (the engine only runs a line
  around a fill under 20 px²: lib/elements/fill_stitch.py SmallShapeWarning).

A round that does not raise the score is taken back, and its fixers are not
tried again together. What no fixer understands (an extra shape, a design
drawn in the wrong place) stays in the report for a person: the loop never
deletes a shape the artwork does not have, since it may be there on purpose.
"""

from __future__ import annotations

import copy
import importlib
import importlib.util
import json
import math
import shlex
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from cli_anything_inkstitch.embroidery import artwork_check as ac

TRIES = 4
SEEN_MM = 0.5                 # thread in sight for less than this is not worth a trim
SPARSE = 1.1                  # spacing over the fabric's by this factor is why cloth shows
CLOSER = 0.9                  # a step closer than the fabric's own spacing
CLOSEST = 0.8                 # and never under this share of it (pucker.CLOSE_ROWS)
MIN_COMP_MM = 0.05
OWN_SHARE = 0.5               # of an element in the wrong colour, before it is recoloured
NARROW_MM = 1.5               # a piece no wider than this gets no underlay
SMALL_FILL_MM2 = 20 / (96 / 25.4) ** 2      # fill_stitch.py: shape.area < 20 (px²)
# Checks of other parts of the CLI that can veto a pass: module, function. Each
# takes the project file, writes nothing, and returns {"applies", "ok",
# "columns": [{"id"}], "findings": [{"severity", "object", "check", "message",
# "at", "fix": {"command", "auto", "note"}}]}. `columns` are shapes the fixers
# here must leave alone. A module that is not there is skipped.
OUTSIDE_CHECKS = {"puff": ("cli_anything_inkstitch.embroidery.puff_check", "check_puff")}
INK = "{http://inkstitch.org/namespace}"


@dataclass
class Look:
    """One look at the design: its plan and how that compares."""
    result: ac.Result
    root: object
    uu: float
    raw_blocks: list                      # the plan, user units
    threads: list = field(default_factory=list)   # [{"after": id, "a": mm, "b": mm}]
    protected: frozenset = frozenset()    # ids whose stitching settings are not ours
    skip: frozenset = frozenset()         # places a new piece was tried and made it worse
    one_piece: bool = False               # add one piece this round, not all

    @property
    def score(self) -> float:
        return self.result.payload["score"]


def look(project_file: str, art: ac.Art, options: dict) -> Look:
    from lxml import etree

    from cli_anything_inkstitch import plan_audit as pa
    from cli_anything_inkstitch.artifact.design_model import _uu_per_mm, extract_stitch_blocks
    from cli_anything_inkstitch.artifact.engine_gate import parse_csv_stream
    from cli_anything_inkstitch.lint import _engine_plans
    from cli_anything_inkstitch.project import ProjectFile
    plan, csv, seg = _engine_plans(project_file)
    root = etree.parse(ProjectFile.load(project_file).svg_path).getroot()
    uu = _uu_per_mm(root)
    blocks = extract_stitch_blocks(plan)["blocks"]
    seg_blocks = extract_stitch_blocks(seg)["blocks"]
    leaves = pa.leaf_footprints(root, uu)
    owner = pa.assign_sections(seg_blocks, leaves, uu)

    def at(p):
        return (p[0] / uu, p[1] / uu)
    threads = []
    # thread the engine sews straight through, under collapse_len
    for c in pa.connectors(blocks, seg_blocks, uu):
        j = owner[c["k"]]
        if j is not None and leaves[j]["id"]:
            threads.append({"after": leaves[j]["id"], "a": at(c["a"]), "b": at(c["b"])})
    # needle-up moves with the thread uncut
    stream = parse_csv_stream(csv)
    uncut = pa.untrimmed_after(blocks, stream, seg_blocks, leaves, owner, uu)
    if uncut is not None:
        gaps = [g for m, g in zip(pa.stream_moves(stream), pa.plan_gaps(blocks)) if not m["cut"]]
        for u, g in zip(uncut, gaps):
            threads.append({"after": u["after"], "a": at(g["a"]), "b": at(g["b"]), "jump": True})
    drawn = ac.plan_blocks_mm(blocks, root, uu,
                              loose=[(t["a"], t["b"]) for t in threads if t.get("jump")])
    result = ac.compare(art, drawn, page_origin_mm=ac.page_origin(art, root), **options)
    return Look(result, root, uu, blocks, threads)


# ---- fixers: (look, tree, fabric) -> [change]. They edit the tree. -----------

def _px(images, p):
    x0, y0 = images["origin"]
    return int((p[0] - x0) / images["res"]), int((p[1] - y0) / images["res"])


def _seen_mm(images, a, b) -> float:
    """How much of the thread a-b lies in an "extra" spot, mm."""
    n = max(2, int(math.dist(a, b) / images["res"]))
    mask, hit = images["extra"], 0
    for i in range(n + 1):
        x, y = _px(images, (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n))
        hit += bool(0 <= y < mask.shape[0] and 0 <= x < mask.shape[1] and mask[y, x])
    return hit / (n + 1) * math.dist(a, b)


def fix_trims(view: Look, tree, fabric: str) -> list[dict]:
    from cli_anything_inkstitch.svg.attrs import engine_bool
    by_id = _by_id(tree)
    out = []
    for t in view.threads:
        elem = by_id.get(t["after"])
        if elem is None or engine_bool(elem.get(INK + "trim_after")):
            continue
        seen = _seen_mm(view.result.images, t["a"], t["b"])
        if seen >= SEEN_MM:
            out.append(_change(elem, "extra", {"trim_after": "True"},
                               f"cut the thread after it ({seen:.1f} mm was in sight)"))
    return out


def _mask_of(area, images, uu):
    """A shapely area (user units) on the comparison's pixel grid."""
    import numpy as np
    from PIL import Image, ImageDraw
    h, w = images["want"].shape
    im = Image.new("1", (w, h), 0)
    d = ImageDraw.Draw(im)
    for g in getattr(area, "geoms", [area]):
        if g.geom_type != "Polygon":
            continue
        d.polygon([_px(images, (x / uu, y / uu)) for x, y in g.exterior.coords], fill=1)
        for hole in g.interiors:
            d.polygon([_px(images, (x / uu, y / uu)) for x, y in hole.coords], fill=0)
    return np.array(im, dtype=bool)


def _leaves(view: Look, tree):
    from cli_anything_inkstitch import plan_audit as pa
    return [lf for lf in pa.leaf_footprints(tree.getroot(), view.uu) if lf["id"]]


def _spots(view: Look, kind: str):
    return [(sp, m) for sp, m in zip(view.result.payload["spots"], view.result.images["masks"])
            if sp["kind"] == kind]


def _full(images, mask):
    import numpy as np
    sl, part = mask
    out = np.zeros_like(images["want"])
    out[sl] = part
    return out


def _rgb(hex_color):
    from cli_anything_inkstitch.trace.image_import import _parse_hex
    return _parse_hex(hex_color)


def _delta(a, b) -> float:
    import numpy as np

    from cli_anything_inkstitch.trace.image_import import srgb_to_lab
    return float(np.linalg.norm(srgb_to_lab(np.array(_rgb(a))) - srgb_to_lab(np.array(_rgb(b)))))


def _thread_for(color: str, tree) -> str:
    """The artwork's colour, or a thread the design already uses that looks the same."""
    from cli_anything_inkstitch.embroidery.simplify import element_colors
    near = sorted((_delta(color, c), c) for c in element_colors(tree.getroot()))
    return near[0][1] if near and near[0][0] < ac.BACKGROUND_DELTA_E else color


def fix_colors(view: Look, tree, fabric: str) -> list[dict]:
    from cli_anything_inkstitch.artifact.design_edit import _set_paint
    images, out, done = view.result.images, [], set()
    spots = _spots(view, "color")
    if not spots:
        return []
    top = images["lut"][images["index"]]
    leaves = _leaves(view, tree)
    for sp, m in spots:
        wrong = _full(images, m)
        for lf in leaves:
            if lf["id"] in done or not lf["solid"]:
                continue
            fill = lf["kind"] not in ("satin_column", "e_stitch", "s_stitch")
            own = _paint_of(lf["elem"], "fill" if fill else "stroke")
            if own is None or _delta(own, sp["thread_color"]) > ac.BACKGROUND_DELTA_E:
                continue
            shape = _mask_of(lf["area"], images, view.uu)
            # what of it is on top, and how much of that is this spot
            shown = shape & (abs(top.astype(int) - _rgb(sp["thread_color"])).max(axis=-1) < 8)
            if shown.sum() == 0 or (shown & wrong).sum() < OWN_SHARE * shown.sum():
                continue
            color = _thread_for(sp["art_color"], tree)
            if color == own:
                continue
            _set_paint(lf["elem"], *((color, "none") if fill else ("none", color)))
            done.add(lf["id"])
            out.append(_change(lf["elem"], "color", {}, f"thread {own} → {color}", color=color))
    return out


def _paint_of(elem, prop: str) -> str | None:
    from cli_anything_inkstitch.embroidery.simplify import norm_hex
    from cli_anything_inkstitch.svg.units import _inherited_style
    return norm_hex(_inherited_style(elem, prop))


def fix_spacing(view: Look, tree, fabric: str) -> list[dict]:
    """Cloth showing inside a shape: its stitches go to its fabric's spacing,
    or a little closer when they are there already."""
    from cli_anything_inkstitch.embroidery import fabric as fb
    from cli_anything_inkstitch.embroidery.fabric_presets import FABRICS
    images, out, done = view.result.images, [], set()
    spots = _spots(view, "missing")
    leaves = _leaves(view, tree) if spots else []
    for _sp, m in spots:
        hole = _full(images, m)
        for lf in leaves:
            if lf["id"] in done or lf["id"] in view.protected or not lf["solid"]:
                continue
            if lf["kind"] == "satin_column":
                name, usual = "zigzag_spacing_mm", FABRICS[fabric]["spacing_mm"] or 0.4
            else:
                name = "row_spacing_mm"
                usual = float(fb.FILL_FABRICS.get(fabric, {}).get(name, 0.25))
            try:
                # satin_column.py zigzag_spacing, fill_stitch.py row_spacing: engine defaults
                have = float(lf["elem"].get(INK + name)
                             or (0.4 if name == "zigzag_spacing_mm" else 0.25))
            except ValueError:
                continue
            want = round(usual if have > SPARSE * usual else have * CLOSER, 3)
            if want < CLOSEST * usual:
                continue
            if (_mask_of(lf["area"], images, view.uu) & hole).sum() < 0.8 * hole.sum():
                continue
            done.add(lf["id"])
            out.append(_change(lf["elem"], "missing", {name: f"{want:g}"},
                               f"stitches {have:g} mm apart → {want:g} mm"))
    return out


def fix_holes(view: Look, tree, fabric: str) -> list[dict]:
    images, out, done = view.result.images, [], set()
    spots = [(sp, m) for sp, m in _spots(view, "extra") if sp.get("closed_hole")]
    leaves = _leaves(view, tree) if spots else []
    for _sp, m in spots:
        near = ac._dist(_full(images, m)) * images["res"] <= 0.5
        for lf in leaves:
            elem = lf["elem"]
            if lf["id"] in done or lf["id"] in view.protected or not lf["solid"] \
                    or not (_mask_of(lf["area"], images, view.uu) & near).any():
                continue
            try:
                have = max(float(v) for v in (elem.get(INK + "pull_compensation_mm") or "0").split())
            except ValueError:
                continue
            if have < 2 * MIN_COMP_MM:
                continue
            done.add(lf["id"])
            out.append(_change(elem, "extra", {"pull_compensation_mm": f"{round(have / 2, 2):g}"},
                               f"it closed a hole: pull compensation {have:g} → {round(have / 2, 2):g} mm"))
    return out


def fix_missing(view: Look, tree, fabric: str) -> list[dict]:
    """Add the pieces of artwork nothing is sewn on."""
    import numpy as np
    from lxml import etree
    from scipy.ndimage import binary_dilation, label
    from shapely.geometry import LineString, MultiLineString

    from cli_anything_inkstitch.embroidery import fabric as fb
    from cli_anything_inkstitch.svg.attrs import SVG_NS
    from cli_anything_inkstitch.trace.image_import import srgb_to_lab
    images, out = view.result.images, []
    spots = _spots(view, "missing")
    if not spots:
        return []
    res, (x0, y0), uu = images["res"], images["origin"], view.uu
    want, lab = images["want"], srgb_to_lab(images["rgb"])
    leaves = _leaves(view, tree)
    used = np.zeros_like(want)
    root = tree.getroot()
    ids = set(_by_id(tree))
    for sp, m in spots:
        hole = _full(images, m)
        if (hole & used).any() or _place_of(sp) in view.skip:
            continue
        color = "#%02x%02x%02x" % tuple(int(v) for v in np.median(images["rgb"][hole], axis=0))
        same = want & (np.linalg.norm(lab - srgb_to_lab(np.array(_rgb(color))), axis=-1)
                       < ac.COLOR_DELTA_E)
        parts, _n = label(same, structure=np.ones((3, 3)))
        found = parts[hole]
        shape = np.isin(parts, [v for v in np.unique(found) if v]) if found.any() else hole
        # a shape only outlined by a line of running stitch is sewn anew
        box = _outline(shape, images)
        lines = [lf for lf in leaves if not lf["solid"] and not lf["travel"]
                 and lf["elem"].getparent() is not None
                 and _length_in(lf, box, uu, LineString, MultiLineString) > 0.9]
        if not lines and hole.sum() < 0.5 * shape.sum():
            # mostly there: only the bare piece, tucked under its neighbours a little
            shape = binary_dilation(hole, iterations=max(1, round(0.3 / res))) & same
        used |= shape
        thread = _thread_for(color, tree)
        pieces = _trace(shape, res, x0, y0, uu)
        if not pieces:
            continue
        for lf in lines:
            lf["elem"].getparent().remove(lf["elem"])
        after = _last_of(tree, thread)
        host = _top(after, root) if after is not None else None
        at = root.index(host) + 1 if host is not None else len(root)
        if after is not None:
            after.set(INK + "trim_after", "True")
        new = []
        for d, mm2, dot in pieces:
            n = 1
            while f"art_fix_{n}" in ids:
                n += 1
            ids.add(f"art_fix_{n}")
            el = etree.Element(f"{{{SVG_NS}}}path", id=f"art_fix_{n}")
            el.set("d", dot or d)
            if dot:
                el.set("style", f"fill:none;stroke:{thread};stroke-width:0.1")
                el.set(INK + "satin_column", "True")
            else:
                el.set("style", f"fill:{thread};stroke:none")
                area = fb._fill_geometry(el)
                size = (0.0, 0.0) if area is None else \
                    ((area.bounds[2] - area.bounds[0]) / uu, (area.bounds[3] - area.bounds[1]) / uu)
                inset = fb.underlay_inset_for(area, 1 / uu) if area is not None else None
                for k, v in fb.recalc_fill({}, fabric, fabric, size_mm=size,
                                           inset_mm=inset)["set"].items():
                    if v is not None:
                        el.set(INK + k, v)
                if area is not None and area.buffer(-NARROW_MM / 2 * uu).is_empty:
                    # no room for one: it only stacks needle holes
                    el.set(INK + "fill_underlay", "False")
            el.set(INK + "trim_after", "True")
            new.append(el)
        for k, el in enumerate(new):
            root.insert(at + k, el)
        out.append({"element": ", ".join(e.get("id") for e in new), "element_kind": "fill",
                    "mistake": "missing", "set": {}, "color": thread, "place_mm": _place_of(sp),
                    "did": f"sewed the {sp['area_mm2']:g} mm² of artwork left bare at "
                           f"({(sp['bbox_mm'][0] + sp['bbox_mm'][2]) / 2:.1f}, "
                           f"{(sp['bbox_mm'][1] + sp['bbox_mm'][3]) / 2:.1f}) mm"
                           + (f", in place of {', '.join(lf['id'] for lf in lines)}" if lines else "")})
        if view.one_piece:
            break
    return out


def _place_of(spot) -> tuple:
    a, b, c, d = spot["bbox_mm"]
    return round((a + c) / 2, 1), round((b + d) / 2, 1)


def _outline(mask, images):
    """A mask as a shapely area in mm, half a millimetre fat."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    from cli_anything_inkstitch.trace.image_import import iso_contours
    import numpy as np
    x0, y0 = images["origin"]
    res = images["res"]
    rings = iso_contours(np.pad(mask, 1).astype(float))
    return unary_union([Polygon([(x0 + (x - 1) * res, y0 + (y - 1) * res) for x, y in r]).buffer(0.5)
                        for r in rings if len(r) >= 4])


def _length_in(leaf, area, uu, LineString, MultiLineString) -> float:
    """Share of a line element that runs inside `area` (mm)."""
    from cli_anything_inkstitch.embroidery.branching import _subpaths_root
    subs = [[(x / uu, y / uu) for x, y in s] for s in _subpaths_root(leaf["elem"], 0.3 * uu)
            if len(s) >= 2]
    if not subs:
        return 0.0
    line = MultiLineString([LineString(s) for s in subs])
    return line.intersection(area).length / line.length if line.length else 0.0


def _trace(mask, res, x0, y0, uu):
    """[(path d in root user units, mm², satin d or None)] of a mask."""
    import numpy as np
    from PIL import Image
    from shapely.geometry import Polygon

    from cli_anything_inkstitch.svg.geometry import transform_d
    from cli_anything_inkstitch.svg.path import flatten_path, split_subpaths
    from cli_anything_inkstitch.trace import image_import as ii
    index = Image.fromarray(np.where(mask, 0, 1).astype(np.uint8), "L")
    traced = ii.trace_layers(index, [(0, 0, 0), None], 1)
    k = res * uu
    out = []
    for d, _t in traced.layers[0].paths if traced.layers else []:
        d = transform_d(d, (k, 0, 0, k, x0 * uu, y0 * uu))
        d, _b, _a = ii.simplify_d(d, ii.SIMPLIFY_MM * uu)
        rings = [flatten_path(s) for s in split_subpaths(d)]
        if not rings or len(rings[0]) < 4:
            continue
        shape = Polygon([(x / uu, y / uu) for x, y in rings[0]]).buffer(0)
        if shape.area < ac.MIN_SPOT_MM2 / 2:
            continue
        dot = _dot(shape, uu) if len(rings) == 1 and shape.area < 2 * SMALL_FILL_MM2 else None
        out.append((d, shape.area, dot))
    return out


def _dot(shape, uu) -> str | None:
    """A small round shape as a satin (the planner's own ball dot), or None."""
    from cli_anything_inkstitch.trace.glyph_columns import ball_dot
    c = ball_dot(None, area=shape)
    if c is None:
        return None

    def sub(pts):
        return "M " + " L ".join(f"{x * uu:.3f},{y * uu:.3f}" for x, y in pts)
    mid = len(c.left) // 2
    return " ".join([sub(c.left), sub(c.right), sub([c.left[mid], c.right[mid]])])


def _last_of(tree, color: str):
    """The last shape sewn in this thread: a new one joins it, so the machine
    does not stop for one more colour change."""
    from cli_anything_inkstitch.svg.elements import design_elements
    last = None
    for el in design_elements(tree):
        if color in (_paint_of(el, "fill"), _paint_of(el, "stroke")):
            last = el
    return last


def _top(elem, root):
    while elem.getparent() is not root:
        elem = elem.getparent()
    return elem


def _by_id(tree) -> dict:
    return {e.get("id"): e for e in tree.getroot().iter()
            if isinstance(e.tag, str) and e.get("id")}


def _change(elem, mistake: str, values: dict, did: str, **extra) -> dict:
    """Write the settings and record what was there before (for the log)."""
    from lxml import etree

    from cli_anything_inkstitch.svg.elements import classify, engine_kind
    before = {etree.QName(k).localname: v for k, v in elem.attrib.items() if k.startswith(INK)}
    for k, v in values.items():
        elem.set(INK + k, v)
    return {"element": elem.get("id"), "element_kind": engine_kind(elem, classify(elem)),
            "mistake": mistake, "set": values, "did": did, "settings_before": before, **extra}


FIXERS = {"trims": fix_trims, "colors": fix_colors, "spacing": fix_spacing,
          "holes": fix_holes, "missing": fix_missing}


# ---- the loop ----------------------------------------------------------------

def _risk(view: Look, fabric):
    from cli_anything_inkstitch.embroidery.pucker import risks
    return risks(view.root, view.raw_blocks, view.uu, fabric, skip=view.protected)


def outside_checks(project_file: str) -> dict:
    """{name: payload} of the OUTSIDE_CHECKS that apply to this design."""
    out = {}
    for name, (module, func) in OUTSIDE_CHECKS.items():
        if importlib.util.find_spec(module) is None:
            continue
        payload = getattr(importlib.import_module(module), func)(project_file)
        if payload.get("applies"):
            out[name] = payload
    return out


def _errors(checks: dict) -> int:
    return sum(f["severity"] == "error" for c in checks.values() for f in c["findings"])


def protected_ids(checks: dict) -> frozenset:
    """The columns of the outside checks, and the end caps `tools puff` made
    for them: close spacing and no underlay are on purpose there."""
    from cli_anything_inkstitch.cap import CAP_SUFFIX
    ids = frozenset(c["id"] for p in checks.values() for c in p.get("columns", []) if c.get("id"))
    return ids | {f"{i}{CAP_SUFFIX}{end}" for i in ids for end in ("start", "end")}


def _run_command(command: str, project_file: str) -> bool:
    done = subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "--json", "--project",
                           project_file, *shlex.split(command)],
                          stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if done.returncode:
        return False
    try:
        return "error" not in json.loads(done.stdout or "{}")
    except ValueError:
        return False


def _worse(new: dict, old: dict) -> bool:
    """More high risks than before: a better picture is not worth that."""
    return new["counts"]["high"] > old["counts"]["high"]


def run(project_file: str, art: ac.Art, *, target: float = ac.PASS_SCORE, tries: int = TRIES,
        fabric: str | None = None, options: dict | None = None) -> dict:
    """Returns {"tree", "first", "best" (Look), "rounds", "risk", "fabric"}.
    The project itself is not touched."""
    from lxml import etree

    from cli_anything_inkstitch.embroidery.fabric import fabrics
    from cli_anything_inkstitch.project import ProjectFile
    from cli_anything_inkstitch.svg.document import save_svg
    options = options or {}
    src = ProjectFile.load(project_file)
    settings = fabric if fabric in fabrics() else "standard"
    with tempfile.TemporaryDirectory(prefix="artwork-fix-") as td:
        work = ProjectFile(str(Path(td) / "work.json"), copy.deepcopy(src.data))
        work.svg_path = str(Path(td) / Path(src.svg_path).name)

        def save(tree) -> None:
            work.svg_sha256 = save_svg(tree, work.svg_path)
            work.save()

        def view_of(tree) -> Look:
            save(tree)
            view = look(work.path, art, options)
            view.protected = guard
            return view

        checks = outside_checks(project_file)
        guard = protected_ids(checks)
        best_tree = etree.parse(src.svg_path)
        first = best = view_of(copy.deepcopy(best_tree))
        risk = first_risk = _risk(best, fabric)
        rounds, dropped = [], set()
        while best.score < target and len(rounds) < tries:
            tree = copy.deepcopy(best_tree)
            changes, names = [], []
            for name, fixer in FIXERS.items():
                if name in dropped:
                    continue
                done = fixer(best, tree, settings)
                if done:
                    names.append(name)
                    changes += done
                    if rounds and rounds[-1].get("retry"):
                        break                         # one at a time after a round that failed
            if not changes:
                break
            view = view_of(tree)
            now = _risk(view, fabric)
            better = view.score > best.score and not _worse(now, risk)
            why = {} if better else {"why": "it raised the pull risk" if view.score > best.score
                                     else "the score did not rise"}
            rounds.append({"round": len(rounds) + 1, "score_before": best.score, "score": view.score,
                           "kept": better, "fixes": names, **why,
                           "changes": [{**c, "worked": better} for c in changes]})
            if better:
                view.skip, view.one_piece = best.skip, best.one_piece
                best_tree, best, risk = tree, view, now
            elif len(names) > 1:
                rounds[-1]["retry"] = True
            elif names == ["missing"] and (len(changes) > 1 or best.one_piece):
                # one bad piece must not cost the good ones
                if best.one_piece:
                    best.skip |= {changes[0]["place_mm"]}
                best.one_piece = True
            else:
                dropped.add(names[0])
        for r in rounds:
            r.pop("retry", None)

        # the outside checks have the last word, and their fixes come last
        if checks:
            save(best_tree)
            checks = outside_checks(work.path)
            commands = list(dict.fromkeys(
                f["fix"]["command"] for c in checks.values() for f in c["findings"]
                if f["severity"] == "error" and (f.get("fix") or {}).get("auto") and f["fix"].get("command")))
            if tries and commands and all(_run_command(c, work.path) for c in commands):
                view = look(work.path, art, options)
                after = outside_checks(work.path)
                view.protected = protected_ids(after)
                better = _errors(after) < _errors(checks) and view.score >= best.score
                rounds.append({"round": len(rounds) + 1, "score_before": best.score,
                               "score": view.score, "kept": better, "fixes": list(checks),
                               "changes": [{"mistake": "check", "set": {}, "did": c, "worked": better}
                                           for c in commands]})
                if better:
                    best_tree, best, checks = etree.parse(
                        ProjectFile.load(work.path).svg_path), view, after
                    risk = _risk(best, fabric)
    return {"tree": best_tree, "first": first, "best": best, "rounds": rounds, "risk": risk,
            "first_risk": first_risk, "fabric": settings, "checks": checks}


def widths_mm(root, ids) -> dict:
    """{id: median width} of the satins among `ids`, for the log."""
    from cli_anything_inkstitch.embroidery.wide_shapes import satin_advice
    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    mm = mm_per_user_unit(root)
    out = {}
    for e in root.iter():
        if isinstance(e.tag, str) and e.get("id") in ids and e.get("d"):
            a = satin_advice(e, mm)
            if a:
                out[e.get("id")] = a["width_mm"]["median"]
    return out
