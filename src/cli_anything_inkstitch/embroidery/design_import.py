"""An editor design (`tatami-project` JSON, version 1) as an Ink/Stitch document.

The design is objects, not stitches: a shape, a stitch type and its settings.
Each object becomes one or more elements with the engine's own params, in the
design's sewing order, so the engine makes the final stitches.

Lengths in the file are 0.1 mm, measured from the middle of the hoop, y down.

An object whose stitch the engine has no equal for is sewn from the editor's own
stitches when the file carries them (``"sewn": {"data": [x, y, cmd, ...],
"always": false}``), and is otherwise reported in ``unsupported``, so the caller can
decide; nothing is replaced with a different stitch in silence.
"""

from __future__ import annotations

import json
import math
import re

from lxml import etree

from cli_anything_inkstitch.embroidery.machine_import import _d_px, _fmt, check_param_names
from cli_anything_inkstitch.engine_tools import CUT_JUMP_MM
from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS, NSMAP, SVG_NS, qname
from cli_anything_inkstitch.svg.commands import attach_command
from cli_anything_inkstitch.svg.units import PIXELS_PER_MM

FORMATS = ("tatami-project", "stitchbuddy-project")   # the second is its name before a rename
PX = PIXELS_PER_MM

# command codes in the editor's stitch lists
STITCH, JUMP, TRIM, STOP = 0, 1, 2, 4

# lib/elements/element.py `ties` (combo, stored as an index): both, before, after, neither
TIES = {(True, True): "0", (True, False): "1", (False, True): "2", (False, False): "3"}

# The editor's fabrics: (our fabric, fill row spacing, satin spacing, fill underlay, satin underlay,
# pull compensation), 0.1 mm. A design stores only what the customer changed, so an unset
# setting means the fabric's value.
FABRICS = {
    "cotton": ("standard", 4, 4, "center-run", "center-run", 2),
    "cotton-twill": ("twill", 4, 4, "edge-run", "edge-run+zigzag", 3),
    "denim": ("twill", 3, 3, "edge-run", "edge-run+zigzag", 4),
    "knit": ("knit", 5, 4, "zigzag", "edge-run+zigzag", 4),
    "fleece": ("fleece", 4, 4, "tatami", "edge-run+zigzag", 3),
    "towel": ("towel", 4, 4, "knock-down", "knock-down", 3),
    "felt": ("standard", 4, 4, "center-run", "center-run", 2),
    "canvas": ("twill", 4, 4, "edge-run", "edge-run+zigzag", 5),
    "cap-structured": ("cap", 4, 4, "edge-run+zigzag", "edge-run+zigzag", 5),
    "cap-unstructured": ("cap", 4, 4, "tatami", "edge-run+zigzag", 6),
    "lace": ("standard", 4, 3.5, "lattice", "edge-run+zigzag", 1),
}
DEFAULT_FABRIC = "cotton-twill"

# Fill underlay: (row spacing mm, inset mm, angles from the top rows). The engine's fill underlay
# is rows (lib/elements/fill_stitch.py do_underlay), so an edge or centre run becomes open rows.
FILL_UNDERLAY = {
    "center-run": (3.0, 0.8, (90,)),
    "edge-run": (3.0, 0.5, (90,)),
    "zigzag": (3.0, 0.8, (90,)),
    "edge-run+zigzag": (3.0, 0.5, (90,)),
    "tatami": (2.0, 0.8, (90,)),
    "knock-down": (2.5, -1.0, (90,)),
    "lattice": (2.0, 0.8, (45, -45)),
}


# Fabric, and what is sewn below, shows between the lines of these (editor/src/engine/patterns.ts).
OPEN_PATTERNS = {"net", "zigzag-net", "cross", "lines", "motif", "stipple", "echo", "x-stitch", "tartan",
                 "hexagon", "ripple", "knots"}


class DesignError(ValueError):
    """The file is not a design this module reads."""


def read_design(text: str) -> dict:
    try:
        design = json.loads(text)
    except ValueError as exc:
        raise DesignError(f"not JSON: {exc}") from exc
    if not isinstance(design, dict) or design.get("format") not in FORMATS:
        raise DesignError("not an editor design (format should be tatami-project)")
    if design.get("version") != 1:
        raise DesignError(f"design version {design.get('version')!r}; this command reads version 1")
    if not isinstance(design.get("objects"), list):
        raise DesignError("the design has no objects list")
    return design


# -- geometry (0.1 mm, y down) --------------------------------------------------------------------

def _dedupe(pts, closed):
    out = []
    for p in pts:
        p = (float(p[0]), float(p[1]))
        if not all(map(math.isfinite, p)):
            raise DesignError("a point is not a number")
        if not out or math.dist(out[-1], p) > 0.01:
            out.append(p)
    if closed and len(out) > 1 and math.dist(out[0], out[-1]) <= 0.01:
        out.pop()
    return out


def _circle(g):
    r = abs(float(g["r"]))
    n = max(24, math.ceil(2 * math.pi * r / 5))
    return [(g["cx"] + r * math.cos(2 * math.pi * i / n), g["cy"] + r * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def _rail(r):
    if r["kind"] == "circle":
        return _circle(r), True
    return _dedupe(r["points"], False), False


def _area2(pts):
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))


def areas_of(g) -> list[tuple[list, list]]:
    """[(outer ring, [hole rings])]; empty for an open line."""
    kind = g["kind"]
    if kind == "circle":
        return [(_circle(g), [])]
    if kind in ("polygon", "compound"):
        parts = g["parts"] if kind == "compound" else [g]
        out = [(_dedupe(p["points"], True), [_dedupe(h, True) for h in p.get("holes") or []]) for p in parts]
        return [(o, [h for h in hs if len(h) > 2]) for o, hs in out if len(o) > 2]
    if kind == "satin":
        (a, ca), (b, cb) = _rail(g["railA"]), _rail(g["railB"])
        if ca and cb:
            return [(a, [b]) if abs(_area2(a)) >= abs(_area2(b)) else (b, [a])]
        return [(a + b[::-1], [])]
    return []


def _along(pts, n, closed=False):
    """n points evenly spaced along a line (closed: the last equals the first)."""
    line = pts + pts[:1] if closed else pts
    cum = [0.0]
    for a, b in zip(line, line[1:]):
        cum.append(cum[-1] + math.dist(a, b))
    out, seg = [], 1
    for k in range(n):
        want = cum[-1] * k / (n - 1)
        while seg < len(line) - 1 and cum[seg] < want:
            seg += 1
        span = cum[seg] - cum[seg - 1]
        t = min(1.0, max(0.0, (want - cum[seg - 1]) / span)) if span else 0.0
        a, b = line[seg - 1], line[seg]
        out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def paths_of(g) -> list[tuple[list, bool]]:
    if g["kind"] == "polyline":
        return [(_dedupe(g["points"], False), False)]
    if g["kind"] == "satin":          # a run on a satin shape follows its middle
        (a, ca), (b, cb) = _rail(g["railA"]), _rail(g["railB"])
        n = max(len(a), len(b), 2)
        closed = ca and cb
        mid = [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
               for p, q in zip(_along(a, n + closed, closed), _along(b, n + closed, closed))]
        return [(mid[:-1] if closed else mid, closed)]
    return [(ring, True) for outer, holes in areas_of(g) for ring in (outer, *holes)]


def satin_column(g):
    """(rail a, rail b, rung pairs) with the rails running the same way."""
    (a, ca), (b, cb) = _rail(g["railA"]), _rail(g["railB"])
    if ca != cb:
        raise DesignError("a satin has one closed and one open rail")
    if len(a) < 2 or len(b) < 2:
        raise DesignError("a satin rail has fewer than two points")
    if ca:
        if (_area2(a) > 0) != (_area2(b) > 0):
            b = b[::-1]
        i = min(range(len(b)), key=lambda k: math.dist(b[k], a[0]))
        b = b[i:] + b[:i]
        a, b = a + a[:1], b + b[:1]
    elif (math.dist(a[0], b[0]) + math.dist(a[-1], b[-1])
          > math.dist(a[0], b[-1]) + math.dist(a[-1], b[0])):
        b = b[::-1]
    if not ca and len(a) == len(b) > 4:
        # equal point counts: the editor pairs the rails point by point
        pairs, last = [], (a[0], b[0])
        for p, q in list(zip(a, b))[1:-1]:
            if max(math.dist(p, last[0]), math.dist(q, last[1])) >= 10:
                pairs.append((p, q))
                last = (p, q)
        if len(pairs) >= 3:
            return a, b, pairs
    length = max(sum(map(math.dist, r, r[1:])) for r in (a, b))
    n = max(3, min(60, int(length // 30)))
    return a, b, list(zip(_along(a, n + 2), _along(b, n + 2)))[1:-1]


def _rung(p, q):
    """A rung has to cross both rails (lib/elements/satin_column.py rung intersections)."""
    d = math.dist(p, q) or 1.0
    k = 3.0 / d
    return ((p[0] - (q[0] - p[0]) * k, p[1] - (q[1] - p[1]) * k),
            (q[0] + (q[0] - p[0]) * k, q[1] + (q[1] - p[1]) * k))


def cut_hidden(objects: list[dict]) -> list[dict]:
    """Remove hidden stitches: fills lose what later objects sew over, less 1 mm of overlap."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    def poly(o):
        return unary_union([Polygon(outer, holes).buffer(0) for outer, holes in areas_of(o["geometry"])])

    def is_open(o):
        p = o.get("params") or {}
        return o["type"] == "tatami" and (bool(p.get("trapunto")) or p.get("fillPattern") in OPEN_PATTERNS)

    out, cover = list(objects), Polygon()
    for i in range(len(objects) - 1, -1, -1):
        o = objects[i]
        if o.get("visible") is False or o["type"] in ("run", "applique", "stitches"):
            continue
        if o["geometry"]["kind"] == "stitches":
            continue
        own = poly(o)
        ripple = (o.get("params") or {}).get("fillPattern") == "ripple"      # it ripples round its middle
        if o["type"] in ("tatami", "contour") and not ripple and not o.get("text") and not cover.is_empty:
            cut = own.difference(cover.buffer(-10))
            if own.area - cut.area >= 1:
                parts = [p for p in getattr(cut, "geoms", [cut]) if p.geom_type == "Polygon" and p.area > 1]
                out[i] = {**o, "geometry": {"kind": "compound", "parts": [
                    {"points": list(p.exterior.coords), "holes": [list(h.coords) for h in p.interiors]}
                    for p in parts]}}
        if not is_open(o):
            cover = cover.union(own)
    return out


# -- settings -------------------------------------------------------------------------------------

def _settings(obj, fabric) -> dict:
    p, a = obj.get("params") or {}, obj.get("advanced") or {}
    _, rows, satin, fill_under, satin_under, pull = FABRICS.get(fabric, FABRICS[DEFAULT_FABRIC])
    is_satin = obj["type"] == "satin"
    trapunto = obj["type"] == "tatami" and bool(p.get("trapunto"))
    if trapunto:                      # open rows: nothing under them unless the customer asks
        rows, fill_under = 20, "none"
    puff = is_satin and bool(p.get("puff"))
    under, comp = a.get("underlay", "inherit"), a.get("pullComp", "inherit")
    if under == "inherit":
        under = "none" if puff or obj["type"] == "run" else satin_under if is_satin else fill_under
    repeats = p.get("repeats", 1)
    return {
        "puff": puff,
        "angle": p.get("angleDeg", 45),
        "pattern": p.get("fillPattern", "rows"),
        "rows": p.get("rowSpacing", rows),
        "contour": p.get("contourSpacing", p.get("rowSpacing", rows)),
        "stitch": p.get("stitchLength", 35 if obj["type"] == "tatami" else 25),
        "run_style": p.get("runStyle", "triple" if repeats >= 3 else "single"),
        "path_repeat": {"none": 1, "backtrack": 2, "repeat": 3}.get(p.get("pathRepeat", "none"), 1),
        "density": p.get("density", satin),
        "width": p.get("width", 30),
        "short": p.get("shortStitches", not puff),
        "split": p.get("splitAbove", 80),
        "trapunto": trapunto,
        "under": {u for u in (under, "none" if puff or trapunto else a.get("underlay2", "none")) if u != "none"},
        "pull": (0 if obj["type"] == "run" else pull) if comp == "inherit" else comp,
        "min": a.get("minStitch", 0),
        "tie_in": a.get("tieIn", True),
        "tie_off": a.get("tieOff", True),
    }


def why_not(obj, s) -> str | None:
    """The setting the engine has no equal for, in words, or None."""
    t, p, kind = obj["type"], obj.get("params") or {}, obj["geometry"]["kind"]
    if t == "run":
        return None if s["run_style"] in ("single", "triple") else f"{s['run_style']} line stitch"
    if t in ("tatami", "contour"):
        if kind == "polyline":
            return None                       # sewn as a run, as in the editor
        if t == "contour":
            return None
        if s["pattern"] != "rows":
            return f"{s['pattern']} fill"
        for key, what in (("randomShift", "random shift"), ("fadeTo", "fade")):
            if p.get(key):
                return what
        if p.get("texture", "none") != "none":
            return f"{p['texture']} texture"
        if obj.get("guide"):
            return "curved fill"
        return "carving" if obj.get("carve") else None
    if t == "satin":
        if p.get("satinStyle", "plain") not in ("plain", "zigzag") and not s["puff"]:
            return f"{p['satinStyle']} satin"
        if p.get("autoSpacing"):
            return "automatic satin spacing"
        if p.get("densityEnd") and not s["puff"]:
            return "satin spacing that changes along the column"
        if kind == "polyline" and p.get("satinCorners") == "lap":
            return "lapped satin corners"
        return None
    return {"applique": "appliqué", "stitches": None}.get(t, f"stitch type {t}")


def _bool(v) -> str:
    return "true" if v else "false"


def _satin_params(s, width, style="plain") -> dict:
    """Readers: lib/elements/satin_column.py. zigzag_spacing_mm is peak to peak, as the editor's
    density; pull_compensation_mm is per side, the editor's is for both sides together."""
    spacing = max(s["density"], width) if style == "zigzag" else s["density"]
    u, w = s["under"], width / 10
    if width <= 15:
        u = set()
    elif width <= 25 and u:
        u = {"center-run"}
    inset = min(max(0.4, w * 0.2), w * 0.35)
    contour = bool(u & {"edge-run", "edge-run+zigzag"})
    zigzag = bool(u & {"zigzag", "edge-run+zigzag", "tatami", "knock-down", "lattice"})
    out = {
        "satin_column": "true",
        "zigzag_spacing_mm": _fmt(spacing / 10),
        "pull_compensation_mm": _fmt(s["pull"] / 20),
        "max_stitch_length_mm": _fmt(s["split"] / 10),
        # off: the top layer is not split into two passes that meet mid-column
        "end_at_nearest_point": "false",
        "center_walk_underlay": _bool("center-run" in u),
        "contour_underlay": _bool(contour),
        "zigzag_underlay": _bool(zigzag),
    }
    if contour:
        out["contour_underlay_inset_mm"] = _fmt(inset)
    if zigzag:
        out["zigzag_underlay_inset_mm"] = _fmt(inset)
        out["zigzag_underlay_spacing_mm"] = "3" if "knock-down" in u else "2"
    if not s["short"] or style != "plain":
        out["short_stitch_inset"] = "0"
    return out


def widened(outer, holes, angle, by) -> list[tuple[list, list]]:
    """The shape reaching ``by`` further at both ends of every row: pull compensation.

    The engine's own (lib/stitches/tatami_fill.py adjust_shape_for_pull_compensation) grows each
    row by the same length, then outlines the rows with so many points that finding a way through
    them took 54 s for one outline of a logo, 2 s without. Growing the shape itself sews the same
    edge from the shape's own few points."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    shape = Polygon(outer, holes).buffer(0)
    if not by or shape.is_empty:
        return [(outer, holes)]
    dx, dy = by * math.cos(math.radians(angle)), -by * math.sin(math.radians(angle))   # y runs down
    swept = [shape]
    for ring in (outer, *holes):
        for (ax, ay), (bx, by_) in zip(ring, ring[1:] + ring[:1]):
            side = Polygon([(ax - dx, ay - dy), (bx - dx, by_ - dy), (bx + dx, by_ + dy), (ax + dx, ay + dy)])
            if side.area > 1e-6:
                swept.append(side.buffer(0))
    grown = unary_union(swept)
    # 0.05 mm: points where the swept sides cross, which change nothing that is sewn
    grown = grown.simplify(0.5)
    parts = [g for g in getattr(grown, "geoms", [grown]) if g.geom_type == "Polygon" and g.area > 1]
    return [(list(g.exterior.coords)[:-1], [list(h.coords)[:-1] for h in g.interiors if Polygon(h).area > 16])
            for g in parts]


def _fill_params(s, kind, pull=True) -> dict:
    """Readers: lib/elements/fill_stitch.py. Its angle is counter-clockwise, as the editor's.
    ``pull`` False: the shape was `widened` instead."""
    rows = s["contour"] if kind == "contour_fill" else s["rows"]
    out = {"fill_method": "contour_fill" if kind == "contour_fill" else "tatami_fill",
           "row_spacing_mm": _fmt(rows / 10), "max_stitch_length_mm": _fmt(s["stitch"] / 10),
           "fill_underlay": _bool(s["under"])}
    if kind != "contour_fill":
        out["angle"] = _fmt(s["angle"])
        if s["trapunto"]:
            # FillStitch.underpath: travel goes round the edge, as `tools trapunto` sets it. Without
            # pull compensation: lib/stitches/tatami_fill.py adjust_shape_for_pull_compensation gives
            # the edge so many points that this travel took 30 s for a 30 mm square (2 s without).
            out["underpath"] = "false"
        elif pull:
            out["pull_compensation_mm"] = _fmt(s["pull"] / 20)
    if s["under"]:
        known = [FILL_UNDERLAY[u] for u in sorted(s["under"]) if u in FILL_UNDERLAY]
        if not known:
            raise DesignError(f"unknown underlay {', '.join(sorted(s['under']))}")
        spacing, inset, _ = min(known)
        turns = sorted({t for _, _, angles in known for t in angles})
        out.update({"fill_underlay_row_spacing_mm": _fmt(spacing), "fill_underlay_inset_mm": _fmt(inset),
                    "fill_underlay_angle": " ".join(_fmt(s["angle"] + t) for t in turns)})
    return out


def _across_params(outer, s, turned=False) -> dict:
    """For a satin shape the planner keeps as a fill: long rows across its short side, which look
    like satin, as the editor sews it. Columns made from the shape do not carry these."""
    from shapely.geometry import Polygon
    box = _dedupe(Polygon(outer).minimum_rotated_rectangle.exterior.coords, True)
    sides = [(math.dist(box[i], box[i + 1]), box[i], box[i + 1]) for i in range(2)] if len(box) == 4 else []
    angle = 0.0
    if sides:
        _, a, b = min(sides)
        angle = -math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180   # y runs down
    under = {"zigzag"} if s["under"] else set()
    return _fill_params({**s, "angle": round(angle, 1) + 90 * turned, "rows": s["density"] / 2, "stitch": s["split"],
                         "under": under}, "auto_fill")


def _run_params(s) -> dict:
    """Readers: lib/elements/stroke.py: `repeats` 2 = there and back, `bean_stitch_repeats` 1 = triple."""
    out = {"stroke_method": "running_stitch", "running_stitch_length_mm": _fmt(s["stitch"] / 10)}
    if s["run_style"] == "triple":
        out["bean_stitch_repeats"] = "1"
    if s["path_repeat"] > 1:
        out["repeats"] = str(s["path_repeat"])
    return out


def _raw_runs(data) -> list[dict]:
    """The editor's stitch list as runs: [{pts, trim, stop}]."""
    if len(data) % 3:
        raise DesignError("a stitch list is cut short")
    runs, cur, at = [], [], None
    def close():
        nonlocal cur
        if len(cur) > 1:
            runs.append({"pts": cur, "trim": False, "stop": False})
        cur = []
    for i in range(0, len(data), 3):
        p, c = (data[i], data[i + 1]), data[i + 2]
        if c == STITCH:
            if not cur and at is not None and at != p:
                cur = [at]                # the needle comes down where the jump landed
            cur.append(p)
            at = None
        elif c == JUMP:
            close()
            at = p
        elif c in (TRIM, STOP):
            at = cur[-1] if cur else at
            close()
            at = None if c == TRIM else at
            if runs:
                runs[-1]["trim" if c == TRIM else "stop"] = True
    close()
    return runs


def _own_stitches(obj) -> list | None:
    """The stitches an object must keep: raw, marked by the editor, or an unedited imported part."""
    if obj["geometry"]["kind"] == "stitches":
        return obj["geometry"]["data"]
    sewn, kept = obj.get("sewn") or {}, obj.get("kept")
    if sewn.get("always"):
        return sewn["data"]
    if kept and not obj.get("text") and not obj.get("guide") and all(
            (kept.get(k) or {}) == (obj.get(k) or {}) for k in ("type", "geometry", "params")):
        a, b = kept.get("advanced") or {}, obj.get("advanced") or {}
        if all(a.get(k) == b.get(k) for k in ("underlay", "pullComp")):
            return kept["data"]
    return None


# -- the document ---------------------------------------------------------------------------------

def build(design: dict) -> tuple[etree._ElementTree, dict]:
    """(px-unit SVG, report). The report's ``to_satin`` and ``puff`` name the shapes that
    `tools shapes-to-satin` and `tools puff` finish."""
    hoop = design.get("hoop") or {}
    turned = bool(design.get("hoopTurned"))
    w, h = float(hoop.get("width") or 1000), float(hoop.get("height") or 1000)
    if turned:
        w, h = h, w
    fabric = design.get("fabricPreset")
    fabric = fabric if fabric in FABRICS else DEFAULT_FABRIC
    colors = {t["id"]: t["hex"] for t in design.get("threads") or []}

    def mm(p):
        # A hoop turned on screen is turned back a quarter turn for the machine.
        x, y = (p[1], -p[0]) if turned else p
        return (x + w / 2) / 10, (y + h / 2) / 10

    def d_of(pts, closed=False):
        return _d_px([mm(p) for p in pts], closed)

    root = etree.Element(f"{{{SVG_NS}}}svg", nsmap=NSMAP)
    wpx, hpx = _fmt(w / 10 * PX), _fmt(h / 10 * PX)
    for k, v in (("width", wpx), ("height", hpx), ("viewBox", f"0 0 {wpx} {hpx}")):
        root.set(k, v)
    md = etree.SubElement(root, f"{{{SVG_NS}}}metadata")
    # lib/metadata.py InkStitchMetadata; 4 = lib/update.py INKSTITCH_SVG_VERSION
    etree.SubElement(md, qname("inkstitch_svg_version")).text = "4"
    # A gap under collapse_len is sewn through, not jumped (lib/stitch_plan/stitch_plan.py)
    trim_above = max(20, design.get("trimAbove") or 30)
    etree.SubElement(md, qname("collapse_len_mm")).text = _fmt(min(trim_above, 30) / 10)
    tree = etree.ElementTree(root)

    report = {"objects": [], "unsupported": [], "adjusted": [], "to_satin": {}, "puff": [],
              "fabric": FABRICS[fabric][0], "hoop_mm": [w / 10, h / 10], "trim_above_mm": trim_above / 10}
    objects = [o for o in design["objects"] if o.get("visible") is not False]
    if design.get("removeHidden"):
        objects = cut_hidden(objects)
    seen: set[str] = set()
    state = {"layer": None, "color": None, "last": None, "pos": None}

    def layer_for(color):
        if color != state["color"]:
            n = len(root.findall(f"{{{SVG_NS}}}g")) + 1
            state["layer"] = etree.SubElement(root, f"{{{SVG_NS}}}g", {
                "id": f"thread_{n}", qname("label", INKSCAPE_NS): f"Thread {n}",
                qname("groupmode", INKSCAPE_NS): "layer"})
            state["color"] = color

    def put(eid, d, style, kind, attrs):
        if kind:
            check_param_names(kind, attrs)
        el = etree.SubElement(state["layer"], f"{{{SVG_NS}}}path", {"id": eid, "d": d, "style": style})
        for k, v in attrs.items():
            el.set(qname(k), v)
        return el

    basting = _basting_box(design, objects) if design.get("basting") else None
    if basting and objects:
        layer_for(colors.get(objects[0].get("thread"), "#000000"))
        state["last"] = put("basting_box", d_of(basting), f"fill:none;stroke:{state['color']};stroke-width:0.4",
                            "running_stitch", {"stroke_method": "running_stitch",
                                               "running_stitch_length_mm": "5", "trim_after": "true"})

    for n, obj in enumerate(objects, start=1):
        base = re.sub(r"[^A-Za-z0-9_-]", "_", str(obj.get("id") or "")) or f"object_{n}"
        base = base if re.match(r"[A-Za-z_]", base) else f"o_{base}"
        while base in seen:
            base += f"_{n}"
        seen.add(base)
        name = obj.get("name") or base
        s, g, adv = _settings(obj, fabric), obj["geometry"], obj.get("advanced") or {}
        if turned:
            s["angle"] += 90
        raw, reason = _own_stitches(obj), None
        if raw is None:
            reason = why_not(obj, s)
            if reason:
                raw = (obj.get("sewn") or {}).get("data")
                if not raw:
                    report["unsupported"].append({"id": obj.get("id"), "name": name, "why": reason})
                    continue

        color, before = colors.get(obj.get("thread"), "#000000"), state["last"]
        same = color == state["color"] and before is not None
        layer_for(color)
        line = f"fill:none;stroke:{color};stroke-width:0.4"
        fill = f"fill:{color};fill-rule:evenodd;stroke:none"
        made, how = [], None

        if raw is not None:
            how = "editor stitches"
            cut = (obj["type"], s["run_style"]) == ("run", "cut")
            for i, run in enumerate(_raw_runs(raw), start=1):
                el = put(f"{base}_s{i}", d_of(run["pts"]), line, "manual_stitch",
                         {"stroke_method": "manual_stitch", "ties": "3"})
                if cut:
                    # A bridge under collapse_len would be cut through; not `cutwork_needle`, which
                    # can lose the stop between needles (both: engine_tools `_finish_cut_lines`).
                    el.set(qname("min_jump_stitch_length_mm"), f"{CUT_JUMP_MM:g}")
                # readers: lib/elements/element.py trim_after, stop_after
                if run["trim"]:
                    el.set(qname("trim_after"), "true")
                if run["stop"]:
                    el.set(qname("stop_after"), "true")
                made.append(el)
                state["pos"] = run["pts"][-1]
        elif obj["type"] == "run" or (obj["type"] != "satin" and g["kind"] == "polyline"):
            how = "run"
            ds = [d_of(pts, closed) for pts, closed in paths_of(g) if len(pts) > 1]
            if ds:
                made.append(put(base, " ".join(ds), line, "running_stitch", _run_params(s)))
                state["pos"] = None
        elif obj["type"] in ("tatami", "contour"):
            how = "fill"
            kind = "contour_fill" if obj["type"] == "contour" else "auto_fill"
            shapes = areas_of(g)
            if kind == "auto_fill" and not s["trapunto"]:
                shapes = [w for a in shapes for w in widened(*a, s["angle"] - 90 * turned, s["pull"] / 2)]
            for i, (outer, holes) in enumerate(shapes, start=1):
                made.append(put(base if i == 1 else f"{base}_p{i}",
                                " ".join(d_of(r, True) for r in (outer, *holes)), fill, "auto_fill",
                                _fill_params(s, kind, pull=False)))
            state["pos"] = None
        elif g["kind"] == "satin":
            how = "satin"
            a, b, rungs = satin_column(g)
            ends = [((r[0][0] + r[1][0]) / 2, (r[0][1] + r[1][1]) / 2) for r in ((a[0], b[0]), (a[-1], b[-1]))]
            near = tuple(obj["entry"]) if obj.get("entry") else state["pos"]
            if a[0] != a[-1] and near and math.dist(near, ends[1]) < math.dist(near, ends[0]):
                a, b, ends = a[::-1], b[::-1], ends[::-1]     # sew from the end nearest the needle
            width = sum(math.dist(*r) for r in rungs) / len(rungs)
            style = "plain" if s["puff"] else (obj.get("params") or {}).get("satinStyle", "plain")
            made.append(put(base, " ".join([d_of(a), d_of(b), *(d_of(_rung(*r)) for r in rungs)]),
                            line, "satin_column", _satin_params(s, width, style)))
            state["pos"] = ends[1]
            if s["puff"]:
                report["puff"].append(base)
        elif g["kind"] == "polyline":
            how = "satin"
            # One line with a stroke width is a satin that wide: lib/elements/satin_column.py
            # filtered_subpaths, from lib/elements/utils/nodes.py node_to_elements.
            pts = paths_of(g)[0][0]
            near = tuple(obj["entry"]) if obj.get("entry") else state["pos"]
            if near and math.dist(near, pts[-1]) < math.dist(near, pts[0]):
                pts = pts[::-1]
            made.append(put(base, d_of(pts), f"fill:none;stroke:{color};stroke-width:{_fmt(s['width'] / 10 * PX)}",
                            "satin_column",
                            _satin_params(s, s["width"], (obj.get("params") or {}).get("satinStyle", "plain"))))
            state["pos"] = pts[-1]
            if s["puff"]:
                report["puff"].append(base)
        else:
            # Satin on a filled shape (lettering, a logo part): `tools shapes-to-satin` plans the columns.
            how = "satin shape"
            for i, (outer, holes) in enumerate(_in_order(areas_of(g), obj), start=1):
                eid = base if i == 1 else f"{base}_p{i}"
                made.append(put(eid, " ".join(d_of(r, True) for r in (outer, *holes)), fill, "auto_fill",
                                _across_params(outer, s, turned)))
                report["to_satin"][eid] = _satin_override(obj, s)
                if s["puff"]:
                    report["puff"].append(eid)
            state["pos"] = None

        if made and raw is None and s["trapunto"] and adv.get("pullComp", "inherit") not in ("inherit", 0):
            report["adjusted"].append({"id": obj.get("id"), "name": name,
                                       "what": "open rows are sewn without pull compensation"})
        if not made:
            report["adjusted"].append({"id": obj.get("id"), "name": name, "what": "nothing to sew in it"})
            continue
        if raw is None:
            for el in made:
                ties = TIES[bool(s["tie_in"]), bool(s["tie_off"])]
                if ties != "0":
                    el.set(qname("ties"), ties)
                if s["min"]:
                    el.set(qname("min_stitch_length_mm"), _fmt(s["min"] / 10))
        if adv.get("trimAfter"):
            made[-1].set(qname("trim_after"), "true")
        if same and adv.get("trimBefore"):
            before.set(qname("trim_after"), "true")
        if same and adv.get("stopBefore"):
            before.set(qname("trim_after"), "true")
            before.set(qname("stop_after"), "true")
        if raw is None and how in ("fill", "satin", "run"):
            for key, command, el in (("entry", "starting_point", made[0]), ("exit", "ending_point", made[-1])):
                if obj.get(key):
                    x, y = mm(obj[key])
                    attach_command(tree, el, command, round(x * PX, 3), round(y * PX, 3))
        elif raw is None and (obj.get("entry") or obj.get("exit")):
            report["adjusted"].append({"id": obj.get("id"), "name": name,
                                       "what": "start and end points are chosen by the column planner"})
        if obj.get("branch"):
            report["adjusted"].append({"id": obj.get("id"), "name": name,
                                       "what": "sewn with its own start and end, not joined under its branch"})
        state["last"] = made[-1]
        report["objects"].append({"id": obj.get("id"), "elements": [e.get("id") for e in made], "as": how,
                                  **({"why": reason} if reason else {})})
    return tree, report


def _in_order(areas, obj):
    """The parts of a satin shape (letters) in the chosen order; left to right unless told."""
    def mid(a):
        xs = [p[0] for p in a[0]]
        return (min(xs) + max(xs)) / 2
    order = (obj.get("params") or {}).get("partOrder", "nearest")
    if order == "center" and areas:
        c = (min(map(mid, areas)) + max(map(mid, areas))) / 2
        return sorted(areas, key=lambda a: abs(mid(a) - c))
    if order == "nearest" and not obj.get("text"):
        return areas
    return sorted(areas, key=mid, reverse=order == "rtl")


def _satin_override(obj, s) -> dict:
    """Only what the customer set: the rest is chosen per column for the fabric."""
    p, a = obj.get("params") or {}, obj.get("advanced") or {}
    out = {}
    if "density" in p:
        out["density_mm"] = s["density"] / 10
    if a.get("pullComp", "inherit") != "inherit":
        out["pull_comp_mm"] = s["pull"] / 20
    if a.get("underlay", "inherit") != "inherit":
        names = {"center-run": "center", "edge-run": "contour", "edge-run+zigzag": "contour+zigzag"}
        out["underlay"] = "+".join(sorted({names.get(u, "zigzag") for u in s["under"]})) or "none"
    if out:
        out["reason"] = "set in the editor"
    return out


def _basting_box(design, objects):
    pts = []
    for o in objects:
        g = o["geometry"]
        if g["kind"] == "stitches":
            pts += list(zip(g["data"][::3], g["data"][1::3]))
        else:
            pts += [p for path, _ in paths_of(g) for p in path]
            pts += [p for outer, _ in areas_of(g) for p in outer]
    if not pts:
        return None
    hoop = design.get("hoop") or {}
    hx, hy = (hoop.get("width") or 1000) / 2 - 30, (hoop.get("height") or 1000) / 2 - 30
    x0, x1 = max(-hx, min(p[0] for p in pts) - 50), min(hx, max(p[0] for p in pts) + 50)
    y0, y1 = max(-hy, min(p[1] for p in pts) - 50), min(hy, max(p[1] for p in pts) + 50)
    if x1 - x0 < 20 or y1 - y0 < 20:
        return None
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
