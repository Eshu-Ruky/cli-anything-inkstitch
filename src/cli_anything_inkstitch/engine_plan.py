"""THE stitch-plan SVG reader (M-4 B3).

The engine's `stitch_plan_preview` writes one layer
(``__inkstitch_stitch_plan__``), one ``<g id="__color_block_N__">`` per colour
block, and one path per point list with ``inkstitch:stroke_method=
"manual_stitch"`` and the document's correction transform
(lib/svg/rendering.py render_stitch_plan / color_block_to_paths). With visual
commands on, the same group also holds trim/stop command groups whose
connector is a plain path: a reader that took every ``<path>`` counted each
connector as two stitches (`preview generate --visual-commands` stats, and the
editor's plan). Every plan reader goes through ``plan_blocks``.
"""
from __future__ import annotations

import re
from typing import Any

from lxml import etree

STITCH_PLAN_LAYER_ID = "__inkstitch_stitch_plan__"
_SVG = "{http://www.w3.org/2000/svg}"
_STROKE_RE = re.compile(r"stroke:\s*([^;]+)")


def plan_layer(root):
    """The stitch-plan layer of a preview SVG, or None."""
    for g in root.iter(_SVG + "g"):
        if g.get("id") == STITCH_PLAN_LAYER_ID:
            return g
    return None


def _stitch_paths(block):
    """The block's stitch paths, not the trim/stop command plumbing that
    visual commands add beside them (lib/commands.py add_commands: a
    ``command_group`` holding a connector path with
    ``inkscape:connection-start/end``)."""
    from cli_anything_inkstitch.svg.elements import is_command_plumbing
    for p in block.iter(_SVG + "path"):
        if not is_command_plumbing(p):
            yield p


def plan_blocks(root) -> list[dict[str, Any]]:
    """[{"color", "paths": [[[x, y], ...], ...]}] per colour block, in sewing
    order, in design user units: each path's own transform (scale, or a full
    matrix when the viewBox does not start at 0) is applied, and the layer's
    side-by-side translate is not. Every vertex is a needle penetration.
    Raises LookupError when there is no plan layer."""
    from cli_anything_inkstitch.svg.geometry import apply_matrix, parse_transform
    from cli_anything_inkstitch.svg.path import flatten_path
    layer = plan_layer(root)
    if layer is None:
        raise LookupError("no stitch plan layer")
    out = []
    for block in layer:
        if not isinstance(block.tag, str) or etree.QName(block.tag).localname != "g":
            continue
        color = None
        paths = []
        for p in _stitch_paths(block):
            if color is None:
                m = _STROKE_RE.search(p.get("style") or "")
                color = m.group(1).strip() if m else None
            mtx = parse_transform(p.get("transform"))
            paths.append([[round(v, 3) for v in apply_matrix(mtx, x, y)]
                          for x, y in flatten_path(p.get("d") or "")])
        out.append({"color": color, "paths": paths})
    return out


def drawn_color(rgb) -> tuple:
    """The (r, g, b) the engine draws a thread in, in every stitch-plan render: lightness capped
    at 0.85 so white thread shows on a white page (lib/threads/color.py
    ThreadColor.visible_on_white, used by lib/svg/rendering.py). White comes back #D8D8D8."""
    import colorsys
    h, li, s = colorsys.rgb_to_hls(*(v / 255 for v in rgb))
    return tuple(round(v * 255) for v in colorsys.hls_to_rgb(h, min(li, 0.85), s))


def parse_plan_stats(root, spm: int) -> dict:
    """Stitch count, colour stops and sewing time from a preview SVG's plan
    layer (`preview generate`)."""
    try:
        blocks = plan_blocks(root)
    except LookupError:
        return {"stitch_count": 0, "color_stops": [], "estimated_time_seconds": 0}
    stops = []
    total = 0
    for i, b in enumerate(blocks):
        n = sum(len(p) for p in b["paths"])
        total += n
        stops.append({"index": i, "rgb": (b["color"] or "#000000").upper(), "stitches": n})
    return {"stitch_count": total, "color_stops": stops,
            "estimated_time_seconds": round(60 * total / max(spm, 1))}
