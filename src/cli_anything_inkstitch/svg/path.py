"""Subpath splitting for SVG path data.

One place for the "split a `d` into its subpaths" step that used to be a
copy of ``re.split(r"(?=[Mm])", d)`` in a dozen modules. That naive split is
wrong for relative path data: a relative ``m`` that starts a later subpath is
relative to the previous subpath's end point (its start, after a ``z``), but
a chunk handed on alone reads its leading ``m`` as absolute (SVG: a path's
first moveto is absolute). Inkscape saves relative data by default, so a
satin's second rail or a fill's hole landed at the wrong place.

The engine reads subpaths the same way any SVG reader does
(lib/elements/element.py ``EmbroideryElement.path``: ``inkex.Path(d)
.to_superpath()``, which resolves relative commands against the running
current point; ``SatinColumn.rails`` picks from those subpaths); this module
gives every chunk that same absolute start.
"""

from __future__ import annotations

import math
import re

_SPLIT = re.compile(r"(?=[Mm])")
_SPLIT_ABS = re.compile(r"(?=M)")


def _raw_chunks(d: str | None) -> list[str]:
    return [c.strip() for c in _SPLIT.split((d or "").strip()) if c.strip()]


def split_subpaths(d: str | None) -> list[str]:
    """`d` split into subpath strings, each one correct on its own.

    The text of each chunk is kept byte for byte when no later subpath starts
    with a relative ``m`` (so node counts, curve types and arcs survive). When
    one does, the whole path is first normalized to absolute M/L/C/Z form
    (``svg.geometry.transform_d`` with the identity), which resolves every
    relative moveto against the true current point.
    """
    chunks = _raw_chunks(d)
    if not any(c[0] == "m" for c in chunks[1:]):
        return chunks
    from cli_anything_inkstitch.svg.geometry import IDENTITY, transform_d
    return [c.strip() for c in _SPLIT_ABS.split(transform_d(d, IDENTITY)) if c.strip()]


def absolute_d(d: str | None) -> str:
    """`d` with no subpath depending on another (see `split_subpaths`)."""
    return " ".join(split_subpaths(d))


# An SVG number has at most one decimal point — Illustrator compacts
# "-3.3 0.5" to "-3.3.5", so a greedy [\d.]+ would glue them into one token.
_TOKEN = re.compile(r"[MmLlCcZzHhVvSsQqTtAa]|[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def flatten_path(d: str, per_curve: int = 12) -> list[tuple[float, float]]:
    """Flatten one subpath's d into a polyline.

    M/L/C/H/V/Z handled directly; S reflects the previous cubic control and
    Q/T degree-elevate to cubics (exact — Illustrator exports lean on s, and
    endpoint-flattening them misstated satin widths). A still flattens to
    its endpoint (rare in this domain).
    """
    tokens = _TOKEN.findall(d or "")
    pts: list[tuple[float, float]] = []
    i = 0
    cx = cy = sx = sy = 0.0
    cmd = None
    last_c: tuple[float, float] | None = None   # trailing cubic control (for S)
    last_q: tuple[float, float] | None = None   # trailing quadratic control (for T)

    def num() -> float:
        nonlocal i
        v = float(tokens[i]); i += 1
        return v

    def cubic(x1: float, y1: float, x2: float, y2: float, x: float, y: float) -> None:
        nonlocal cx, cy
        for k in range(1, per_curve + 1):
            t = k / per_curve; u = 1 - t
            pts.append((
                u*u*u*cx + 3*u*u*t*x1 + 3*u*t*t*x2 + t*t*t*x,
                u*u*u*cy + 3*u*u*t*y1 + 3*u*t*t*y2 + t*t*t*y,
            ))
        cx, cy = x, y

    while i < len(tokens):
        if re.match(r"[A-Za-z]", tokens[i]):
            cmd = tokens[i]; i += 1
        rel = cmd.islower()
        c = cmd.upper()
        if c == "M":
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            cx, cy, sx, sy = x, y, x, y
            pts.append((x, y))
            cmd = "l" if rel else "L"
            last_c = last_q = None
        elif c == "L":
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            cx, cy = x, y
            pts.append((x, y))
            last_c = last_q = None
        elif c == "H":
            cx = num() + (cx if rel else 0)
            pts.append((cx, cy))
            last_c = last_q = None
        elif c == "V":
            cy = num() + (cy if rel else 0)
            pts.append((cx, cy))
            last_c = last_q = None
        elif c == "C":
            x1 = num() + (cx if rel else 0); y1 = num() + (cy if rel else 0)
            x2 = num() + (cx if rel else 0); y2 = num() + (cy if rel else 0)
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            cubic(x1, y1, x2, y2, x, y)
            last_c = (x2, y2); last_q = None
        elif c == "S":
            x2 = num() + (cx if rel else 0); y2 = num() + (cy if rel else 0)
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            x1 = 2 * cx - last_c[0] if last_c else cx
            y1 = 2 * cy - last_c[1] if last_c else cy
            cubic(x1, y1, x2, y2, x, y)
            last_c = (x2, y2); last_q = None
        elif c in ("Q", "T"):
            if c == "Q":
                qx = num() + (cx if rel else 0); qy = num() + (cy if rel else 0)
            else:
                qx = 2 * cx - last_q[0] if last_q else cx
                qy = 2 * cy - last_q[1] if last_q else cy
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            cubic(cx + 2 / 3 * (qx - cx), cy + 2 / 3 * (qy - cy),
                  x + 2 / 3 * (qx - x), y + 2 / 3 * (qy - y), x, y)
            last_q = (qx, qy); last_c = None
        elif c == "A":
            rx = abs(num()); ry = abs(num())
            phi = math.radians(num())
            large = num() != 0; sweep = num() != 0
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            # endpoint → center parameterization (SVG 1.1 F.6.5) so arcs
            # flatten with real curvature. The old endpoint-only shortcut
            # made every ellipse-derived shape degenerate: a half-annulus
            # flattened to two chords, suggest-rungs skeletonized the
            # sliver, and the engine silently consumed the mis-runged fill.
            if rx < 1e-9 or ry < 1e-9 or (abs(x - cx) < 1e-12 and abs(y - cy) < 1e-12):
                cx, cy = x, y
                pts.append((x, y))
            else:
                cosp, sinp = math.cos(phi), math.sin(phi)
                x1p = (cosp * (cx - x) + sinp * (cy - y)) / 2
                y1p = (-sinp * (cx - x) + cosp * (cy - y)) / 2
                lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
                if lam > 1:                       # F.6.6: scale radii up
                    s = math.sqrt(lam)
                    rx *= s; ry *= s
                num_ = (rx * ry) ** 2 - (rx * y1p) ** 2 - (ry * x1p) ** 2
                den = (rx * y1p) ** 2 + (ry * x1p) ** 2
                coef = math.sqrt(max(num_, 0.0) / den) if den else 0.0
                if large == sweep:
                    coef = -coef
                cxp = coef * rx * y1p / ry
                cyp = -coef * ry * x1p / rx
                ccx = cosp * cxp - sinp * cyp + (cx + x) / 2
                ccy = sinp * cxp + cosp * cyp + (cy + y) / 2

                def ang(ux, uy, vx, vy):
                    d = math.hypot(ux, uy) * math.hypot(vx, vy) or 1.0
                    a = math.acos(max(-1.0, min(1.0, (ux * vx + uy * vy) / d)))
                    return a if ux * vy - uy * vx >= 0 else -a

                th1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
                dth = ang((x1p - cxp) / rx, (y1p - cyp) / ry,
                          (-x1p - cxp) / rx, (-y1p - cyp) / ry)
                if not sweep and dth > 0:
                    dth -= 2 * math.pi
                elif sweep and dth < 0:
                    dth += 2 * math.pi
                steps = max(per_curve, int(abs(dth) / (math.pi / 12)))
                for k in range(1, steps + 1):
                    t = th1 + dth * k / steps
                    pts.append((ccx + rx * math.cos(t) * cosp - ry * math.sin(t) * sinp,
                                ccy + rx * math.cos(t) * sinp + ry * math.sin(t) * cosp))
                cx, cy = x, y
            last_c = last_q = None
        elif c == "Z":
            cx, cy = sx, sy
            pts.append((sx, sy))
        else:
            i += 1
    return pts


def rail_node_count(rail_d: str) -> int:
    """Nodes on one satin rail as twist_risk counts them (one per M/L/C command). Shared with
    trace/rungs.py pair_unpaired_rails, so the fix fires exactly where this check does."""
    return len(re.findall(r"[MLCmlc]", rail_d))


def element_d(el) -> str:
    """A filled element's outline as path data: a path's own `d`; a circle, ellipse, rect or
    polygon converted (svgelements), in the element's own coordinates."""
    import svgelements as se
    from lxml import etree

    tag = etree.QName(el).localname
    if tag == "path":
        return el.get("d") or ""
    a = {k: el.get(k) for k in ("cx", "cy", "r", "rx", "ry", "x", "y", "width", "height", "points")
         if el.get(k) is not None}
    if tag == "circle":
        shape = se.Circle(a.get("cx", 0), a.get("cy", 0), a.get("r", 0))
    elif tag == "ellipse":
        shape = se.Ellipse(a.get("cx", 0), a.get("cy", 0), a.get("rx", 0), a.get("ry", 0))
    elif tag == "rect":
        shape = se.Rect(a.get("x", 0), a.get("y", 0), a.get("width", 0), a.get("height", 0),
                        a.get("rx"), a.get("ry"))
    else:
        shape = se.Polygon(a.get("points", ""))
    return se.Path(shape).d()
