"""How close a re-planned design is to its machine file, and the engine glue around an import: origin, thread colours, engine import, replan check.

Import these names through `cli_anything_inkstitch.embroidery.machine_import` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
import math
from pathlib import Path
from lxml import etree
from cli_anything_inkstitch.svg.attrs import (
    SVG_NS,
)
from cli_anything_inkstitch.svg.units import PIXELS_PER_MM as PX_PER_MM
from cli_anything_inkstitch.embroidery.machine_import import (  # noqa: E402  staying names (loaded before this module)
    Block,
    Run,
    _fmt,
    build_svg,
    read_engine_import,
    recognize,
)


# ---------------------------------------------------------------------------
# 5. how close is the re-planned design to the file?
# ---------------------------------------------------------------------------

def _raster(segments, bounds, px_per_mm, width_px):
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = bounds
    w = int((x1 - x0) * px_per_mm) + 3
    h = int((y1 - y0) * px_per_mm) + 3
    img = Image.new("L", (w, h), 0)
    dr = ImageDraw.Draw(img)
    for a, b, kind in segments:
        if kind == "jump":
            continue
        dr.line([((a[0] - x0) * px_per_mm + 1, (a[1] - y0) * px_per_mm + 1),
                 ((b[0] - x0) * px_per_mm + 1, (b[1] - y0) * px_per_mm + 1)],
                fill=255, width=width_px)
    import numpy as np
    return np.asarray(img) > 0


def _thread_mm(segments) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b, k in segments if k != "jump")


def _density(segments, bounds, cell=1.0):
    """Thread length (mm) per `cell`-mm square, segments sampled every 0.1 mm."""
    import numpy as np
    x0, y0, x1, y1 = bounds
    W, H = int((x1 - x0) / cell) + 1, int((y1 - y0) / cell) + 1
    g = np.zeros((H, W))
    for a, b, k in segments:
        if k == "jump":
            continue
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(L / 0.1))
        for t in range(n):
            f = (t + 0.5) / n
            x, y = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
            g[int((y - y0) / cell), int((x - x0) / cell)] += L / n
    return g


def compare_blocks(blocks_a: list[dict], blocks_b: list[dict], *,
                   px_per_mm: float = 10.0) -> dict:
    """File (A) vs re-plan (B), per colour block in order.

    * `outline_within_0_5mm` -- share of the edge of A's sewn area that lies
      within 0.5 mm of B's sewn area, and the reverse; the smaller of the two.
      The sewn area is each block's thread drawn 0.4 mm wide, closed by
      0.3 mm so rows 0.25 mm apart read as one solid area. A re-plan lays its
      rows on another phase, so interiors are compared as areas, not lines.
    * `outline_p95_mm` -- 95th percentile distance of either edge from the
      other area: how far the shapes moved.
    * `thread_ratio` -- B's thread length over A's (density, underlay, travel).

    Controls in tests/test_machine_import.py pin the measurement (CLAUDE.md
    4a): a file against itself reads 1.0 / 0 mm; shifted 1.5 mm it reads a
    p95 near 1.5 mm.
    """
    import numpy as np
    from scipy import ndimage
    pts = [p for b in blocks_a + blocks_b for s in b["segments"] if s[2] != "jump" for p in s[:2]]
    if not pts:
        return {"blocks": [], "outline_within_0_5mm": 1.0, "outline_p95_mm": 0.0}
    bounds = (min(p[0] for p in pts) - 2, min(p[1] for p in pts) - 2,
              max(p[0] for p in pts) + 2, max(p[1] for p in pts) + 2)
    width = max(1, round(0.4 * px_per_mm))
    close = ndimage.generate_binary_structure(2, 1)
    rows = []
    worst_within, worst_p95 = 1.0, 0.0
    for i in range(max(len(blocks_a), len(blocks_b))):
        sa = blocks_a[i]["segments"] if i < len(blocks_a) else []
        sb = blocks_b[i]["segments"] if i < len(blocks_b) else []
        A = ndimage.binary_closing(_raster(sa, bounds, px_per_mm, width), close,
                                   iterations=max(1, round(0.15 * px_per_mm)))
        Bm = ndimage.binary_closing(_raster(sb, bounds, px_per_mm, width), close,
                                    iterations=max(1, round(0.15 * px_per_mm)))
        dists = []
        within = []
        for X, Y in ((A, Bm), (Bm, A)):
            edge = X & ~ndimage.binary_erosion(X)
            if not edge.any():
                continue
            dist_to_y = ndimage.distance_transform_edt(~Y) / px_per_mm
            d = dist_to_y[edge]
            dists.append(float(np.percentile(d, 95)))
            within.append(float((d <= 0.5).mean()))
        w = min(within) if within else 1.0
        p95 = max(dists) if dists else 0.0
        ta, tb = _thread_mm(sa), _thread_mm(sb)
        # holes: 1 mm cells the file covers (>= 1.5 mm of thread per mm2, a
        # light fill) where the re-plan lays under 40 % of that -- a gap the
        # outline test cannot see when running stitches still cross it
        da, db = _density(sa, bounds), _density(sb, bounds)
        holes = int(((da >= 1.5) & (db < 0.4 * da)).sum())
        excess = int(((db >= 1.5) & (da < 0.4 * db)).sum())
        rows.append({"block": i + 1, "outline_within_0_5mm": round(w, 4),
                     "outline_p95_mm": round(p95, 2),
                     "thread_ratio": round(tb / ta, 3) if ta else None,
                     "holes_mm2": holes, "excess_mm2": excess})
        worst_within, worst_p95 = min(worst_within, w), max(worst_p95, p95)
    ta = sum(_thread_mm(b["segments"]) for b in blocks_a)
    tb = sum(_thread_mm(b["segments"]) for b in blocks_b)
    return {"blocks": rows, "outline_within_0_5mm": round(worst_within, 4),
            "outline_p95_mm": round(worst_p95, 2),
            "holes_mm2": sum(r["holes_mm2"] for r in rows),
            "excess_mm2": sum(r["excess_mm2"] for r in rows),
            "thread_ratio": round(tb / ta, 3) if ta else None}


# ---------------------------------------------------------------------------
# 6. pipeline
# ---------------------------------------------------------------------------

def set_file_origin(tree) -> list[float]:
    """Keep the machine file's origin on export.

    The engine's import puts the file's (0, 0) at the canvas centre
    (generate_stitch_plan.py: layer translate(extents), canvas 2 x extents).
    On export the engine writes coordinates relative to a global ``origin``
    command if there is one, else to the centre of the stitch plan's bounding
    box (lib/output.py get_origin -> lib/commands.py global_command). Without
    the command a file whose design is not centred on its origin (most PES
    files) would come back shifted: the machine would start it somewhere
    else. So the import places one origin command at the canvas centre.
    """
    from cli_anything_inkstitch.svg.commands import (
        INKSCAPE_LABEL,
        XLINK_HREF,
        ensure_symbol,
    )
    root = tree.getroot()
    vb = [float(v) for v in (root.get("viewBox") or "0 0 0 0").replace(",", " ").split()]
    x, y = vb[0] + vb[2] / 2, vb[1] + vb[3] / 2
    ensure_symbol(tree, "origin")
    use = etree.SubElement(root, f"{{{SVG_NS}}}use")
    use.set("id", "machine_file_origin")
    use.set(XLINK_HREF, "#inkstitch_origin")
    use.set("x", _fmt(x))
    use.set("y", _fmt(y))
    use.set(INKSCAPE_LABEL, "machine file origin")
    return [round(x, 4), round(y, 4)]


def thread_colors(path: str, n_blocks: int) -> list[str] | None:
    """The file's own thread colours, one per engine colour block, or None.

    The engine's import draws each block in ``color.visible_on_white``
    (rendering.py color_block_to_paths), which darkens white and other light
    threads so they show on a white canvas -- right for a preview, wrong for
    the design. Its blocks are pystitch ``get_as_colorblocks()`` blocks with
    no stitch dropped and a new block after every STOP
    (generate_stitch_plan.py); rebuilt the same way from pyembroidery (which
    pystitch forked). Formats that store no threads (DST) give None, as does
    any count mismatch -- then the caller keeps a fixed palette or the
    engine's colours rather than guess.
    """
    from cli_anything_inkstitch.embroidery.needle_path import read_pattern
    try:
        pattern = read_pattern(path)
    except Exception:  # noqa: BLE001
        return None
    if pattern is None or not pattern.threadlist:
        return None
    colors = [thread.hex_color() for _steps, thread in _engine_blocks(pattern)]
    return colors if len(colors) == n_blocks else None


def _engine_blocks(pattern) -> list[tuple[list, object]]:
    """A pyembroidery pattern's records cut into the engine's colour blocks (see thread_colors):
    (records, thread) for every block that holds a stitch."""
    import pyembroidery as pe
    out = []
    for records, thread in pattern.get_as_colorblocks():
        cur: list = []
        for rec in records:
            cur.append(rec)
            if rec[2] & pe.COMMAND_MASK == pe.STOP and any(r[2] & pe.COMMAND_MASK == pe.STITCH for r in cur):
                out.append((cur, thread))
                cur = []
        if any(r[2] & pe.COMMAND_MASK == pe.STITCH for r in cur):
            out.append((cur, thread))
    return out


# a jump shorter than this is within what a digitizer lets the needle walk
CARRIED_JUMP_MM = 2.0


def _carried_jumps(records) -> tuple[list[int], set[int]]:
    """(stitches per uncut run, indexes of stitches the frame jumped to with the thread uncut),
    over one colour block; stitches are counted from 0 over the runs the engine keeps (it drops a
    run of one, lib/svg/rendering.py color_block_to_point_lists).

    Such a jump ends where the needle then goes down. A stitch longer than the format's longest
    move is also stored as jumps, but its last part is the stitch itself, so it ends short of the
    needle drop: that is thread and stays. Two in a row are rows of a file that writes its long
    stitches the other way, and stay too."""
    import pyembroidery as pe
    runs, cur, last, jump_to = [], [], None, None
    for x, y, cmd in records:
        cmd &= pe.COMMAND_MASK
        if cmd == pe.STITCH:
            carried = (last is not None and jump_to is not None and math.dist(jump_to, (x, y)) <= 0.5
                       and math.dist(last, (x, y)) >= CARRIED_JUMP_MM * 10)
            cur.append(carried)
            last, jump_to = (x, y), None
        elif cmd == pe.JUMP:
            jump_to = (x, y)
        elif cmd in (pe.TRIM, pe.STOP):
            runs.append(cur)
            cur, last, jump_to = [], None, None
    runs = [r for r in [*runs, cur] if len(r) > 1]
    flat = [c for r in runs for c in r]
    at = {i for i, c in enumerate(flat)
          if c and not (i and flat[i - 1]) and not (i + 1 < len(flat) and flat[i + 1])}
    return [len(r) for r in runs], at


def cut_carried_jumps(path: str, blocks: list[Block]) -> int:
    """Split the engine's runs where the file jumps CARRIED_JUMP_MM or more with the thread uncut,
    with a trim there; returns the number of cuts.

    The engine's importer keeps only the needle drops (lib/stitch_plan/generate_stitch_plan.py
    generate_stitch_plan skips JUMP), so the loose thread dragged by such a jump came back as a
    line of stitching across the fabric. A block whose stitches don't line up with
    pyembroidery's reading is left as the engine read it."""
    from cli_anything_inkstitch.embroidery.needle_path import read_pattern
    try:
        file_blocks = _engine_blocks(read_pattern(path))
    except Exception:  # noqa: BLE001 - a format only the engine reads
        return 0
    if len(file_blocks) != len(blocks):
        return 0
    cuts = 0
    for block, (records, _thread) in zip(blocks, file_blocks):
        lengths, at = _carried_jumps(records)
        if not at or lengths != [len(r.points) for r in block.runs]:
            continue
        runs, first = [], 0
        for r in block.runs:
            n = len(r.points)
            # no piece of a single needle drop: there is nothing to sew in it
            marks = [0, *sorted(i - first for i in at if first + 2 <= i <= first + n - 2), n]
            first += n
            parts = [r.points[a:b] for a, b in zip(marks, marks[1:])]
            cuts += len(parts) - 1
            runs += [Run(points=p, trim_after=True) for p in parts[:-1]]
            runs.append(Run(points=parts[-1], trim_after=r.trim_after, stop_after=r.stop_after))
        block.runs = runs
    return cuts


def run_engine_import(binary: str, path: str):
    """The engine's own importer (lib/extensions/input.py), as an lxml tree."""
    from cli_anything_inkstitch.binary import run_extension_full
    out, err = run_extension_full(binary, "input", str(path), capture_stdout=True)
    text = (out or b"").strip()
    if not text.startswith(b"<"):
        from cli_anything_inkstitch.engine_output import engine_message
        raise ValueError("the engine could not import the file"
                         + (f": {engine_message(err)}" if err else ""))
    parser = etree.XMLParser(huge_tree=True, recover=False)
    return etree.fromstring(text, parser).getroottree()


def import_machine_file(binary: str, path: str, *, exact: bool = False):
    """(tree, payload) for a machine file. See the module docstring."""
    from cli_anything_inkstitch.embroidery.needle_path import PALETTE
    blocks, size = read_engine_import(run_engine_import(binary, path))
    if not blocks:
        raise ValueError("the file has no stitches")
    carried = cut_carried_jumps(path, blocks)
    colors = thread_colors(path, len(blocks))
    color_source = "file"
    if colors is None:
        colors = [PALETTE[i % len(PALETTE)] for i in range(len(blocks))]
        color_source = "palette (the file stores no thread colours)"
    for b, c in zip(blocks, colors):
        b.color = c
    objs = recognize(blocks, exact=exact)
    tree, stats = build_svg(objs, size, Path(path).name)
    origin = set_file_origin(tree)
    notes: dict[str, int] = {}
    for _c, os_ in objs:
        for o in os_:
            if o.kind == "drop":
                notes[o.note] = notes.get(o.note, 0) + 1
    payload = {
        "blocks": [{"block": i + 1, "color": c,
                    "elements": {k: sum(1 for o in os_ if o.kind == k)
                                 for k in ("satin", "fill", "running", "manual")}}
                   for i, (c, os_) in enumerate(objs)],
        "elements": {k: v for k, v in stats.items() if k != "dropped"},
        "absorbed": notes,
        "colors": color_source,
        "mode": "exact" if exact else "recognized",
        "origin_px": origin,
        "carried_jumps_cut": carried,
    }
    payload["_reference"] = reference_blocks(blocks, origin)
    return tree, payload


def reference_blocks(blocks: list[Block], origin_px) -> list[dict]:
    """The file's thread as the engine read it, in machine-file mm (origin at
    (0, 0)), shaped like needle_path.thread_blocks. The engine's reading is
    the reference rather than pyembroidery's: readers disagree on where a
    PES design sits (pystitch centres one that pyembroidery reads from
    (0, 0)), and the engine's reading is what its export writes back."""
    ox, oy = origin_px
    out = []
    for b in blocks:
        segs = []
        for r in b.runs:
            pts = [((x - ox) / PX_PER_MM, (y - oy) / PX_PER_MM) for x, y in r.points]
            segs.extend((pts[i], pts[i + 1], "stitch") for i in range(len(pts) - 1))
        out.append({"color": b.color, "segments": segs})
    return out


def replan_check(binary: str, svg_path: str, reference: list[dict]) -> dict:
    """Sew the imported document with the engine and compare with the file as
    the engine read it (compare_blocks). DST for the re-plan: the comparison
    reads thread, and needle_path labels DST's split stitches as thread."""
    import tempfile

    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.embroidery.needle_path import (
        read_pattern,
        thread_blocks,
    )
    from cli_anything_inkstitch.engine_output import check_machine_file
    data, err = run_extension_full(binary, "output", svg_path, args={"format": "dst"},
                                   capture_stdout=True)
    check_machine_file(data, "dst", err)
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "replan.dst"
        p.write_bytes(data)
        new = thread_blocks(read_pattern(str(p)), "dst")
    return compare_blocks(reference, new)
