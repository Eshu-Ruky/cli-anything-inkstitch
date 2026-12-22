"""Simplify a design for sewing (P9-2l): fewer threads, no details too small
to sew, short gaps sewn through instead of trimmed — with a before/after
table measured on the engine's own output.

The idea is zigzag's "Simplify Design" (simpsoka/zigzag, read only; no code
used). The pieces are ours and the engine's:

* threads: the engine's stitch plan (stitch_plan_preview) gives each colour
  block's thread colour and stitch count. The two closest threads (CIEDE2000,
  trace/shape_prep.py delta_e) merge into the one that sews more stitches,
  until N are left. The merge recolours the elements' fill/stroke, which is
  where the engine reads a thread colour (lib/elements/element.py
  fill_color / stroke_color); consecutive blocks of one colour then become
  one block (lib/stitch_plan/stitch_plan.py stitch_groups_to_stitch_plan
  starts a new ColorBlock only when the colour changes).
* small details: the engine's own Cleanup extension, same thresholds as
  `tools cleanup` (lib/extensions/cleanup.py).
* short gaps: `optimize-trims`' trim economy (embroidery/trims.py), which
  strips trim_after where the jump is short or covered by later stitching.
* the table: stitches, trims, colour changes and jumps decoded from the
  machine file the engine writes (engine_output.decode_machine_file), run
  time = stitches / spm as on the worksheet (embroidery/worksheet.py).
"""

from __future__ import annotations

import re

from lxml import etree


def apply_engine_removals(tree, cleanup_stdout) -> list[str]:
    """Remove from `tree` the elements the engine's Cleanup removed, and
    return their ids (sorted).

    Only WHICH elements Cleanup dropped is taken (lib/extensions/cleanup.py
    Cleanup.effect deletes nodes and changes nothing else), never its whole
    document: that output also rewrites <metadata> (its own
    inkstitch_svg_version beside ours), and swapping it in changed an imported
    design's stitch count by 25%."""
    root = tree.getroot() if hasattr(tree, "getroot") else tree
    if not cleanup_stdout:
        return []
    ids_before = {e.get("id") for e in root.iter() if isinstance(e.tag, str) and e.get("id")}
    ids_after = {e.get("id") for e in etree.fromstring(cleanup_stdout).iter()
                 if isinstance(e.tag, str) and e.get("id")}
    removed = sorted(i for i in ids_before - ids_after if i)
    for i in removed:
        el = root.find(f".//*[@id='{i}']")
        if el is not None and el.getparent() is not None:
            el.getparent().remove(el)
    # an id-less path with no `d` can't be matched by id; Cleanup always
    # removes those (its `.//svg:path[@d='' or not(@d)]` xpath)
    for el in root.xpath(".//svg:path[(@d='' or not(@d)) and not(@id)]",
                         namespaces={"svg": "http://www.w3.org/2000/svg"}):
        el.getparent().remove(el)
    return removed


_HEX = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_PAINT = ("fill", "stroke")


def norm_hex(value: str | None) -> str | None:
    if not value:
        return None
    m = _HEX.match(value.strip())
    if not m:
        return None
    h = m.group(1)
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return "#" + h.lower()


def plan_threads(plan_root) -> list[dict]:
    """[{"rgb", "stitches"}] per distinct thread colour of a stitch plan, in
    first-sewn order (preview._parse_stitch_stats reads the colour blocks)."""
    from cli_anything_inkstitch.engine_output import parse_plan_stats as _parse_stitch_stats
    stats = _parse_stitch_stats(plan_root, 800)
    out: dict[str, int] = {}
    for stop in stats["color_stops"]:
        rgb = norm_hex(stop["rgb"]) or stop["rgb"].lower()
        out[rgb] = out.get(rgb, 0) + stop["stitches"]
    return [{"rgb": k, "stitches": v} for k, v in out.items()]


def element_colors(root) -> set[str]:
    """Hex fill/stroke colours the elements carry (style or attribute)."""
    out = set()
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        for k, v in _style_items(el):
            if k in _PAINT and (n := norm_hex(v)):
                out.add(n)
        for attr in _PAINT:
            if n := norm_hex(el.get(attr)):
                out.add(n)
    return out


def element_color_of(plan_rgb: str, colors, tolerance: float = 3.0) -> str:
    """The element colour (of `colors`, hex) a stitch plan's thread came from.

    The plan draws light thread darker (engine_plan.drawn_color: white shows as
    #d8d8d8), and its colour is not always the element's hex to the digit (an
    imported #2846c8 sews as #2846c7), so this is the colour drawn nearest to
    it, within `tolerance` CIEDE2000; with none, `plan_rgb` itself.
    """
    from cli_anything_inkstitch.engine_plan import drawn_color
    from cli_anything_inkstitch.trace.shape_prep import delta_e

    def off(c):
        drawn = drawn_color(int(c[i:i + 2], 16) for i in (1, 3, 5))
        return delta_e("#%02x%02x%02x" % drawn, plan_rgb), delta_e(c, plan_rgb)
    best = min(sorted(colors), key=off, default=None)
    return best if best and off(best)[0] <= tolerance else plan_rgb


def to_element_colors(threads: list[dict], root, tolerance: float = 3.0) -> list[dict]:
    """Name each plan thread by the element colour it came from (element_color_of);
    one with none keeps its own rgb (and will not be found by recolor)."""
    colors = element_colors(root)
    merged: dict[str, int] = {}
    for t in threads:
        key = element_color_of(t["rgb"], colors, tolerance)
        merged[key] = merged.get(key, 0) + t["stitches"]
    return [{"rgb": k, "stitches": v} for k, v in merged.items()]


def merge_plan(threads: list[dict], n: int) -> tuple[dict, list[dict]]:
    """Merge the closest pair until `n` threads remain.

    Returns ({old rgb: new rgb}, merge steps). The thread that sews more
    stitches survives (ties: the one sewn first).
    """
    from cli_anything_inkstitch.trace.shape_prep import delta_e
    live = [dict(t) for t in threads]
    mapping: dict[str, str] = {}
    steps = []
    while len(live) > max(n, 1):
        best = None
        for i in range(len(live)):
            for j in range(i + 1, len(live)):
                d = delta_e(live[i]["rgb"], live[j]["rgb"])
                if best is None or d < best[0]:
                    best = (d, i, j)
        d, i, j = best
        keep, drop = (live[i], live[j]) if live[i]["stitches"] >= live[j]["stitches"] \
            else (live[j], live[i])
        steps.append({"from": drop["rgb"], "into": keep["rgb"], "delta_e": round(d, 1),
                      "stitches_moved": drop["stitches"]})
        keep["stitches"] += drop["stitches"]
        for k, v in list(mapping.items()):
            if v == drop["rgb"]:
                mapping[k] = keep["rgb"]
        mapping[drop["rgb"]] = keep["rgb"]
        live.remove(drop)
    return mapping, steps


def _style_items(elem) -> list[tuple[str, str]]:
    return [(k.strip(), v.strip()) for k, _, v in
            (d.partition(":") for d in (elem.get("style") or "").split(";")) if k.strip()]


def recolor(root, mapping: dict) -> list[str]:
    """Swap fill/stroke colours per `mapping` (style and presentation
    attributes). Returns the ids changed."""
    changed = []
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        hit = False
        items = _style_items(el)
        new_items = []
        for k, v in items:
            n = norm_hex(v) if k in _PAINT else None
            if n in mapping:
                v, hit = mapping[n], True
            new_items.append((k, v))
        if hit:
            el.set("style", ";".join(f"{k}:{v}" for k, v in new_items))
        for attr in _PAINT:
            n = norm_hex(el.get(attr))
            if n in mapping:
                el.set(attr, mapping[n])
                hit = True
        if hit:
            changed.append(el.get("id") or etree.QName(el).localname)
    return changed


def block_ends(plan_bytes: bytes, doc_root) -> list[dict]:
    """Each colour block of the plan: element colour, first and last needle
    drop in mm (design coordinates)."""
    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    k = mm_per_user_unit(doc_root)
    blocks = extract_stitch_blocks(plan_bytes)["blocks"]
    out = []
    for b in blocks:
        rgb = to_element_colors([{"rgb": norm_hex(b["color"]) or b["color"].lower(),
                                  "stitches": 0}], doc_root)[0]["rgb"]
        first = b["paths"][0][0]
        last = b["paths"][-1][-1]
        out.append({"rgb": rgb, "first_mm": [first[0] * k, first[1] * k],
                    "last_mm": [last[0] * k, last[1] * k]})
    return out


def new_connections(ends: list[dict], mapping: dict, collapse_mm: float) -> list[dict]:
    """Colour changes a merge removes, and what the engine sews there instead.

    Where two consecutive blocks end up one thread, the engine joins the
    last stitch of one to the first of the next. A gap shorter than
    collapse_len it stitches THROUGH (lib/stitch_plan/stitch_plan.py
    stitch_groups_to_stitch_plan: needs_jump only past collapse_len), laying
    thread over whatever lies between; a longer one is a jump. Measured from
    the plan before the merge, so it names the place to look.
    """
    import math

    def final(c):
        return mapping.get(c, c)
    out = []
    for a, b in zip(ends, ends[1:]):
        if a["rgb"] == b["rgb"] or final(a["rgb"]) != final(b["rgb"]):
            continue
        d = math.dist(a["last_mm"], b["first_mm"])
        out.append({"from": a["rgb"], "to": b["rgb"], "thread": final(a["rgb"]),
                    "length_mm": round(d, 2), "sewn_through": d < collapse_mm,
                    "from_mm": [round(v, 2) for v in a["last_mm"]],
                    "to_mm": [round(v, 2) for v in b["first_mm"]]})
    return out


def measure(binary: str, svg_path: str, fmt: str, spm: int, session: dict | None = None,
            knockout: bool = True) -> dict:
    """The row of the before/after table, from the engine's own output.

    The machine file goes through the same knockout copy `export file` hands
    the engine (export_knockout.engine_svg), so the numbers are the ones the
    exported file will have.
    """
    import os
    import tempfile
    from types import SimpleNamespace

    from cli_anything_inkstitch.export_knockout import engine_svg

    from cli_anything_inkstitch.artifact.design_model import _render_plan
    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.engine_output import check_machine_file, decode_machine_file

    plan_bytes = _render_plan(binary, svg_path, None)
    plan = etree.fromstring(plan_bytes)
    doc = etree.parse(svg_path).getroot()
    threads = to_element_colors(plan_threads(plan), doc)
    proj = SimpleNamespace(svg_path=svg_path, session=session or {})
    with engine_svg(proj, knockout) as (svg, _report):
        data, stderr = run_extension_full(binary, "output", svg, args={"format": fmt},
                                          capture_stdout=True)
    check_machine_file(data, fmt, stderr)
    fd, tmp = tempfile.mkstemp(suffix=f".{fmt}")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        dec = decode_machine_file(tmp, fmt)
    finally:
        os.unlink(tmp)
    return {"threads": len(threads), "color_changes": dec["color_changes"],
            "trims": dec["trims"], "jumps": dec["jumps"], "stitches": dec["stitches"],
            "run_minutes": round(dec["stitches"] / max(spm, 1), 1),
            "_thread_list": threads,
            "_block_ends": block_ends(plan_bytes, doc)}
