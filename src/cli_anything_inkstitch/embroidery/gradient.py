"""Linear gradient fills: colour blends sewn by the engine (P8-3).

Ink/Stitch sews a colour blend from an ordinary SVG <linearGradient> on a
fill's `fill` paint. Two engine paths read it:

* fill_method = linear_gradient_fill — one element, the engine interleaves
  the stop colours row by row (lib/stitches/linear_gradient_fill.py
  linear_gradient_fill / _get_gradient_info / gradient_start_end).
* the gradient_blocks extension — splits the fill into solid blocks per stop
  pair whose row spacing ramps with end_row_spacing
  (lib/extensions/gradient_blocks.py gradient_shapes_and_attributes).

This module only writes the gradient and reads it back. What the engine reads:

* The gradient is found through the element's computed `fill`
  (lib/elements/element.py EmbroideryElement._get_color via
  node.get_computed_style('fill'); lib/elements/fill_stitch.py
  FillStitch.gradient = fill_color if it is an inkex LinearGradient). A
  one-stop gradient is a swatch and reads as a flat colour (_get_color), so
  at least two stops are required here.
* Stop colours and opacity: linear_gradient_fill._get_gradient_info reads
  stop.get_computed_style('stop-color') and 'stop-opacity'; opacity 0 makes
  that stop 'none' — rows assigned to it are not sewn. Offsets from
  gradient.stop_offsets.
* The gradient line: gradient_start_end maps x1/y1/x2/y2 through the
  element's own node transform (lib/svg/path.py get_node_transform: the
  ancestor transforms and the viewBox), i.e. they are read as coordinates
  in the element's user space. That is SVG's gradientUnits="userSpaceOnUse".
  The default objectBoundingBox units are NOT honoured: x1=0..x2=1 is read as
  a 1 px line (measured: a 53 mm rectangle came out ~75 % end colour), so we
  always write userSpaceOnUse and absolute coordinates.
* gradientTransform is applied by the engine (gradient.apply_transform() in
  both readers); we never write one.
* The engine sews linear_gradient_fill rows perpendicular to the gradient
  line (gradient_angle -> FillStitch.angle override); inkstitch:angle is
  ignored for that method.
"""

from __future__ import annotations

import itertools
import math
import re

from lxml import etree

from cli_anything_inkstitch.svg.geometry import ctm_for, element_bbox

from cli_anything_inkstitch.svg.attrs import SVG_NS  # noqa: E402,F401  one namespace constant
from cli_anything_inkstitch.svg.attrs import XLINK_NS  # noqa: E402,F401  one namespace constant

_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_URL = re.compile(r"url\(\s*['\"]?#([^)'\"]+)['\"]?\s*\)")


class GradientError(ValueError):
    pass


def parse_colors(spec: str) -> list[str]:
    """'#c00,#00c' -> ['#c00', '#00c']; 'none' marks a stop the engine leaves unsewn."""
    out = []
    for raw in (spec or "").split(","):
        c = raw.strip()
        if not c:
            continue
        if c.lower() == "none":
            out.append("none")
        elif _HEX.match(c):
            out.append(c.lower())
        else:
            raise GradientError(f"colour {c!r} is not #rgb, #rrggbb or none")
    if len(out) < 2:
        # one stop = an Inkscape swatch, read as a flat colour
        # (lib/elements/element.py _get_color)
        raise GradientError("a blend needs at least two colours")
    if all(c == "none" for c in out):
        raise GradientError("every stop is 'none': nothing would be sewn")
    return out


def parse_offsets(spec: str | None, n: int) -> list[float]:
    if not spec:
        return [i / (n - 1) for i in range(n)]
    try:
        offs = [float(s) for s in spec.split(",") if s.strip()]
    except ValueError:
        raise GradientError(f"offsets {spec!r} are not numbers") from None
    if len(offs) != n:
        raise GradientError(f"{len(offs)} offsets for {n} colours")
    if any(o < 0 or o > 1 for o in offs) or any(b < a for a, b in itertools.pairwise(offs)):
        raise GradientError("offsets must rise from 0 to 1")
    return offs


def _invert(m):
    from cli_anything_inkstitch.svg.geometry import invert_matrix
    inv = invert_matrix(m)
    if inv is None:
        raise GradientError("element transform is singular")
    return inv


def _apply(m, x, y):
    a, b, c, d, e, f = m
    return a * x + c * y + e, b * x + d * y + f


def _local_outline(elem):
    """Points along the element's outline in its own user space.

    The gradient line must end where the shape ends: an end stop placed past
    the shape is never reached, so its colour never goes solid (measured: a
    circle blended at 60 deg off its bounding-box corners sewed the last
    colour in 363 sparse stitches). Curves are flattened, not bounded by
    their control points.
    """
    tag = etree.QName(elem).localname

    def f(name, default=0.0):
        try:
            return float(elem.get(name, default))
        except ValueError:
            return default

    if tag == "path":
        from cli_anything_inkstitch.svg.path import flatten_path
        pts = flatten_path(elem.get("d", ""))
    elif tag in ("circle", "ellipse"):
        rx = f("r") if tag == "circle" else f("rx")
        ry = f("r") if tag == "circle" else f("ry")
        cx, cy = f("cx"), f("cy")
        pts = [(cx + rx * math.cos(t), cy + ry * math.sin(t))
               for t in (2 * math.pi * i / 144 for i in range(144))]
    else:
        bb = element_bbox(elem)
        pts = [] if bb is None else [(bb[0], bb[1]), (bb[2], bb[1]), (bb[2], bb[3]), (bb[0], bb[3])]
    if len(pts) < 2:
        raise GradientError(f"cannot measure element {elem.get('id')!r}")
    return pts


def _ctm(elem):
    # local -> page. Gradient coordinates live in the element's user space
    # (inside its own transform), the space its path data is written in.
    return ctm_for(elem)


def endpoints_for_angle(elem, angle_deg: float):
    """Gradient line across the element along `angle_deg`, in its user space.

    The angle is measured on the page (0 = left to right, 90 = top to
    bottom, SVG y down), so the blend runs the way it looks even when the
    element or its groups are rotated or scaled. The line runs through the
    outline's centre and spans the outline exactly, so the first and last
    stops sit on the shape's own edges.
    """
    m = _ctm(elem)
    inv = _invert(m)
    ux, uy = math.cos(math.radians(angle_deg)), math.sin(math.radians(angle_deg))
    # project corners on the page direction, page-space
    page = [_apply(m, x, y) for x, y in _local_outline(elem)]
    proj = [px * ux + py * uy for px, py in page]
    xs, ys = [p[0] for p in page], [p[1] for p in page]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    c0 = cx * ux + cy * uy
    lo, hi = min(proj) - c0, max(proj) - c0
    p1 = (cx + ux * lo, cy + uy * lo)
    p2 = (cx + ux * hi, cy + uy * hi)
    return _apply(inv, *p1), _apply(inv, *p2)


def page_to_local(elem, pt):
    return _apply(_invert(_ctm(elem)), *pt)


def _defs(root):
    d = root.find(f"{{{SVG_NS}}}defs")
    if d is None:
        d = etree.Element(f"{{{SVG_NS}}}defs")
        root.insert(0, d)
    return d


def _fmt(v: float) -> str:
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _style_drop(elem, prop):
    style = elem.get("style")
    if not style:
        return None
    kept, val = [], None
    for part in style.split(";"):
        k, _, v = part.partition(":")
        if k.strip() == prop:
            val = v.strip()
        elif part.strip():
            kept.append(part.strip())
    if kept:
        elem.set("style", ";".join(kept))
    else:
        elem.attrib.pop("style", None)
    return val


def fill_paint(elem) -> str | None:
    """The element's own fill paint (style wins over the attribute, as in CSS)."""
    style = elem.get("style") or ""
    for part in style.split(";"):
        k, _, v = part.partition(":")
        if k.strip() == "fill":
            return v.strip()
    return elem.get("fill")


def gradient_id(elem) -> str | None:
    m = _URL.match(fill_paint(elem) or "")
    return m.group(1) if m else None


def apply_gradient(root, elem, colors, offsets, p1, p2) -> str:
    """Write a userSpaceOnUse <linearGradient> and point elem's fill at it.

    Re-applying replaces the element's own previous gradient (one we wrote,
    id <elem-id>_blend) instead of piling up defs. Returns the gradient id.
    """
    gid = f"{elem.get('id')}_blend"
    old = root.find(f".//{{{SVG_NS}}}linearGradient[@id='{gid}']")
    if old is not None:
        old.getparent().remove(old)
    g = etree.SubElement(_defs(root), f"{{{SVG_NS}}}linearGradient")
    g.set("id", gid)
    g.set("gradientUnits", "userSpaceOnUse")
    for k, v in zip(("x1", "y1", "x2", "y2"), (*p1, *p2)):
        g.set(k, _fmt(v))
    for c, o in zip(colors, offsets):
        s = etree.SubElement(g, f"{{{SVG_NS}}}stop")
        s.set("offset", _fmt(o))
        if c == "none":
            # stop-opacity 0 -> 'none' (linear_gradient_fill._get_gradient_info)
            s.set("style", "stop-color:#000000;stop-opacity:0")
        else:
            s.set("style", f"stop-color:{c};stop-opacity:1")
    # style beats the attribute in the cascade the engine computes, so the
    # fill must not be left behind in `style`
    _style_drop(elem, "fill")
    elem.set("fill", f"url(#{gid})")
    return gid


def _find_gradient(root, gid):
    for g in root.iter(f"{{{SVG_NS}}}linearGradient"):
        if g.get("id") == gid:
            return g
    return None


def _stop_color(stop):
    style = {}
    for part in (stop.get("style") or "").split(";"):
        k, _, v = part.partition(":")
        if k.strip():
            style[k.strip()] = v.strip()
    color = style.get("stop-color", stop.get("stop-color", "#000000"))
    opacity = style.get("stop-opacity", stop.get("stop-opacity", "1"))
    try:
        if float(opacity) == 0:
            return "none"
    except ValueError:
        pass
    return color


def read_gradient(root, elem) -> dict | None:
    """What the element's gradient fill says, following xlink:href for stops."""
    gid = gradient_id(elem)
    if gid is None:
        return None
    g = _find_gradient(root, gid)
    if g is None:
        return {"id": gid, "missing": True}
    tag = etree.QName(g).localname
    stops_from = g
    seen = set()
    while not len(stops_from.findall(f"{{{SVG_NS}}}stop")):
        href = stops_from.get(f"{{{XLINK_NS}}}href") or stops_from.get("href")
        if not href or href in seen:
            break
        seen.add(href)
        nxt = _find_gradient(root, href.lstrip("#"))
        if nxt is None:
            break
        stops_from = nxt
    stops = [{"offset": float(s.get("offset", "0").rstrip("%")) / (100 if s.get("offset", "").endswith("%") else 1),
              "color": _stop_color(s)}
             for s in stops_from.findall(f"{{{SVG_NS}}}stop")]
    units = g.get("gradientUnits", "objectBoundingBox")
    out = {"id": gid, "kind": tag, "units": units, "stops": stops,
           "x1": g.get("x1"), "y1": g.get("y1"), "x2": g.get("x2"), "y2": g.get("y2"),
           "warnings": []}
    if units != "userSpaceOnUse":
        out["warnings"].append(
            "gradientUnits is objectBoundingBox: Ink/Stitch reads x1..y2 as "
            "user-space coordinates (lib/stitches/linear_gradient_fill.py "
            "gradient_start_end), so the blend is squeezed into ~1 px. "
            "Re-run `gradient set` to rewrite it.")
    if len(stops) < 2:
        out["warnings"].append("fewer than two stops: the engine treats it as a flat colour")
    if g.get("gradientTransform"):
        out["gradientTransform"] = g.get("gradientTransform")
    try:
        x1, y1, x2, y2 = (float(out[k]) for k in ("x1", "y1", "x2", "y2"))
        m = ctm_for(elem)
        a, b = _apply(m, x1, y1), _apply(m, x2, y2)
        out["page_angle_deg"] = round(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])), 2)
    except (TypeError, ValueError):
        pass
    return out


def clear_gradient(root, elem, color: str | None = None) -> str:
    """Replace the gradient fill with a flat colour (default: the first sewn stop)."""
    info = read_gradient(root, elem) or {}
    if color is None:
        color = next((s["color"] for s in info.get("stops", []) if s["color"] != "none"), "#000000")
    _style_drop(elem, "fill")
    elem.set("fill", color)
    gid = info.get("id")
    if gid and gid == f"{elem.get('id')}_blend":
        users = [e for e in root.iter() if isinstance(e.tag, str) and e is not elem
                 and gradient_id(e) == gid]
        g = _find_gradient(root, gid)
        if g is not None and not users:
            g.getparent().remove(g)
    return color
