"""Letter checks: overlap, coverage, crossings and the sewn-order checks of a planned letter.

Import these names through `planner.columns` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
import math
from pathlib import Path
import numpy as np
from .columns import (  # noqa: E402  staying names (loaded before this module)
    BUTT_OVERLAP_MM,
    Letter,
    SATIN_MIN_MM,
    STRAY_MM,
    _crossed_pairs,
    _read_machine_file,
    word_box,
)


# ---------------------------------------------------------------- checks

OVERLAP_MM2 = 1.0          # per letter, beyond the butt joins' own overlap: more is two column ends on one spot


UNCOVERED_PCT = 3.0        # of the letter's area: more and foam shows


OUTSIDE_PCT = 3.0


def check_letter(letter: Letter, uncovered_pct: float = None, outside_pct: float = None) -> dict:
    """Columns against the letter's outline: how much of the letter they leave bare, how much they
    stick out, and how much any two columns overlap (each overlap is foam perforated twice). The
    bare and outside limits default to puff's (UNCOVERED_PCT, OUTSIDE_PCT)."""
    uncovered_limit = UNCOVERED_PCT if uncovered_pct is None else uncovered_pct
    outside_limit = OUTSIDE_PCT if outside_pct is None else outside_pct
    glyph = letter.glyph()
    shapes = [c.shape() for c in letter.columns]
    from shapely.ops import unary_union

    union = unary_union(shapes)
    overlaps = []
    for i in range(len(shapes)):
        for j in range(i + 1, len(shapes)):
            a = shapes[i].intersection(shapes[j]).area
            if a > 0.01:
                overlaps.append({"columns": [i + 1, j + 1], "mm2": round(a, 2)})
    bare = glyph.difference(unary_union([union] + [c.shape() for c in letter.caps]))
    gaps = bare_patches(bare)
    uncovered = glyph.difference(union).area / glyph.area * 100
    outside = union.difference(glyph).area / glyph.area * 100
    overlap = sum(o["mm2"] for o in overlaps)
    # Butt joins overlap by letter.butt_overlap on purpose, across an end's width (a puff column is at
    # most ~12 mm). A ring's overlap with itself is inside one column, so it isn't counted here.
    allowed = OVERLAP_MM2 + (len(letter.columns) - 1) * 2 * max(BUTT_OVERLAP_MM, letter.butt_overlap) * 12.0
    twisted = sum(_crossed_pairs(c) for c in letter.columns)
    ok = overlap <= allowed and uncovered <= uncovered_limit and outside <= outside_limit and twisted == 0
    return {"letter": letter.char, "columns": len(letter.columns),
            "joins": len(letter.columns) - 1 + sum(c.closed for c in letter.columns),
            "uncovered_pct": round(uncovered, 2), "outside_pct": round(outside, 2),
            "overlap_mm2": round(overlap, 2), "overlaps": overlaps, "crossed_pairs": twisted,
            "bare_patches": gaps, "ok": ok}


GAP_MIN_WIDTH_MM = 0.4     # a bare patch at least this wide, between the outline and the columns (or caps)


GAP_MIN_AREA_MM2 = 1.0     # and at least this big, shows foam on puff


def bare_patches(bare) -> list[dict]:
    """Patches of the letter that no column or cap covers, wide and big enough to show foam: thinner
    slivers are covered by pull compensation and the outline. Each as area (mm2) and centre."""
    if bare.is_empty:
        return []
    core = bare.buffer(-GAP_MIN_WIDTH_MM / 2)
    out = []
    for g in getattr(bare, "geoms", [bare]):
        if g.area >= GAP_MIN_AREA_MM2 and g.intersects(core):
            c = g.representative_point()
            out.append({"mm2": round(g.area, 2), "at": [round(c.x, 1), round(c.y, 1)]})
    return out


MIN_RUN = 6                # fewer stitches in a row inside one column is travel passing through


NEAR_MM = 3.0


SATIN_SHARE = 0.6          # a stitch this share of the column's width where it lies is satin across it


SATIN_FLOOR_MM = 0.5       # ...and never shorter than this (tie-in stitches)


def _satin_min(a: np.ndarray, letters: list[Letter]) -> np.ndarray:
    """For each stitch a[i] -> a[i+1]: how long it must be to count as satin, from the width of the
    planned column nearest its middle, capped at SATIN_MIN_MM (wide letters)."""
    from scipy.spatial import cKDTree

    mids, widths = [], []
    for lt in letters:
        for col in lt.columns:
            for l, r in col.pairs:
                mids.append(((l[0] + r[0]) / 2, (l[1] + r[1]) / 2))
                widths.append(math.hypot(r[0] - l[0], r[1] - l[1]))
    if len(a) < 2:
        return np.zeros(0)
    if not mids:
        return np.full(len(a) - 1, SATIN_MIN_MM)
    _, k = cKDTree(np.array(mids)).query((a[:-1] + a[1:]) / 2)
    return np.clip(SATIN_SHARE * np.array(widths)[k], SATIN_FLOOR_MM, SATIN_MIN_MM)


def _satin_points(path, letters: list[Letter], at):
    """The file's satin needle points near the word, lined up with the letters, each with the
    (letter, column) it falls in (None: off every column). Also the stray count, the column ids and
    the running stitches inside the letters (mm)."""
    import pyembroidery
    from shapely.geometry import Point
    from shapely.strtree import STRtree

    p = _read_machine_file(path)
    pts = [(x / 10.0, -y / 10.0) for x, y, c in p.stitches if (c & pyembroidery.COMMAND_MASK) == pyembroidery.STITCH]
    if not pts:
        raise ValueError(f"{path} has no stitches")
    a = np.array(pts)
    x0, y0, x1, y1 = word_box(letters)
    if at is None:
        a += [(x0 + x1) / 2 - (a[:, 0].min() + a[:, 0].max()) / 2, (y0 + y1) / 2 - (a[:, 1].min() + a[:, 1].max()) / 2]
    else:
        a -= [at[0] - (x0 + x1) / 2, at[1] - (y0 + y1) / 2]
    near = ((a[:, 0] > x0 - NEAR_MM) & (a[:, 0] < x1 + NEAR_MM) & (a[:, 1] > y0 - NEAR_MM) & (a[:, 1] < y1 + NEAR_MM))
    if not near.any():
        raise ValueError(f"no needle points near the word at {at}")
    # Satin only: a satin stitch spans the column. Short stitches are runs (an outline sewn over the
    # columns afterwards, tie-ins), which would count as visiting a column a second time. "Spans" is
    # measured against the column's own width where the stitch is: a fixed length read none of a
    # 5.75 mm cap line's satin (its columns are 1 to 1.6 mm wide), and all of a wide letter's runs.
    seg = np.hypot(*np.diff(a, axis=0).T)
    satin_seg = seg >= _satin_min(a, letters)
    satin = np.concatenate([[False], satin_seg]) | np.concatenate([satin_seg, [False]])
    run_inside = _runs_inside(a, ~satin, near, letters)
    a = a[satin & near]
    ids, shapes = [], []
    for li, lt in enumerate(letters):
        for ci, col in enumerate(lt.columns):
            ids.append((li, ci))
            shapes.append(col.shape())
    tree = STRtree(shapes)
    seq, stray = [], 0
    for q in a:
        pt = Point(q)
        k = tree.nearest(pt)
        if shapes[k].distance(pt) > STRAY_MM:
            stray += 1
            seq.append(None)
        else:
            seq.append(ids[k])
    return a, seq, stray, ids, run_inside


RING_SEWN_MIN = 0.5        # of the planned overlap, read back from the file


RING_SPAN_SHARE = 0.8      # a ring's satin stitch spans at least this share of its median span across it


def _across(loop, p: np.ndarray, q: np.ndarray) -> float:
    """How far a stitch p -> q reaches across a column with centre line `loop`: the distance between
    its ends' signed offsets from the line, 0 if both lie on one side."""
    from shapely.geometry import Point

    def side(x):
        t = loop.project(Point(x))
        c = np.array(loop.interpolate(t).coords[0])
        u = np.array(loop.interpolate(min(loop.length, t + 0.05)).coords[0]) - np.array(
            loop.interpolate(max(0.0, t - 0.05)).coords[0])
        u = u / (np.hypot(*u) or 1)
        return float(u[0] * (x[1] - c[1]) - u[1] * (x[0] - c[0]))

    o0, o1 = side(p), side(q)
    return abs(o0 - o1) if o0 * o1 < 0 else 0.0


def ring_overlaps(path: str | Path, letters: list[Letter], at: tuple[float, float] | None = None) -> list[dict]:
    """For each ring (closed column) with an overlap: how far the file really sews it on past its
    start. Its satin points are placed along the ring's centre and the distance travelled is
    unwrapped; past one full loop is the overlap."""
    from shapely.geometry import LineString, Point

    a, seq, *_ = _satin_points(path, letters, at)
    out = []
    for li, lt in enumerate(letters):
        for ci, col in enumerate(lt.columns):
            if col.ring_end is None:
                continue
            idx = [i for i, v in enumerate(seq) if v == (li, ci)]
            # The column's longest unbroken stretch: another column's points near a join don't count.
            best, cur = [], []
            for i in idx:
                cur = cur + [i] if cur and i - cur[-1] <= 3 else [i]
                if len(cur) > len(best):
                    best = cur
            mids = [np.mean(np.array(p), axis=0) for p in col.pairs[:col.ring_end + 1]]
            loop = LineString(mids)
            L = loop.length
            row = {"letter": lt.char, "column": ci + 1, "ring": f"{lt.char}{ci + 1}",
                   "planned_mm": round(col.overlap_mm, 2), "loop_mm": round(L, 1)}
            if len(best) < 10 or L == 0:
                out.append({**row, "sewn_mm": None, "ok": False})
                continue
            # Only stitches right across the ring, as far as its satin spans: the underlay zigzags inside
            # its edges and read as a second loop (an O on a hat read 35 mm past its start).
            span = np.array([_across(loop, a[i], a[j]) for i, j in zip(best, best[1:])])
            wide = span >= RING_SPAN_SHARE * float(np.median(span))
            # each stitch by its middle, which lies on the centre line: a needle point on a slanted
            # stitch's end projects ahead of or behind it
            keep = [(a[i] + a[j]) / 2 for (i, j), w in zip(zip(best, best[1:]), wide) if w]
            if len(keep) < 10:
                out.append({**row, "sewn_mm": None, "ok": False})
                continue
            s = np.array([loop.project(Point(m)) for m in keep])
            d = np.diff(s)
            d = (d + L / 2) % L - L / 2              # unwrap across the seam
            # How far along the ring the satin reaches, end to end, not its net travel: the 0 in "2026"
            # steps back from 1.1 mm to its start before sewing on, and net travel read that as a
            # gap (-0.08 mm) though the satin closed 0.35 mm past its start.
            c = np.concatenate([[0.0], np.cumsum(d)])
            sewn = float(c.max() - c.min()) - L
            out.append({**row, "sewn_mm": round(sewn, 2), "ok": sewn >= RING_SEWN_MIN * col.overlap_mm})
    return out


def stitch_file_columns(path: str | Path, letters: list[Letter], at: tuple[float, float] | None = None) -> list[dict]:
    """What the machine file really sews, letter by letter: each needle point is put in the column it
    falls in, and the order of those runs is read back. A column sewn in more than one run was split
    (ES cut it, or another column came between); runs out of order mean the sewing order changed.
    The file is lined up with the letters by the centres of their boxes, which pull compensation
    leaves in place. With `at` (where the word's centre is in the file's coordinates, y up), only
    the needle points within a few mm of the word count, so other items in the file are left out."""
    a, seq, stray, ids, run_inside = _satin_points(path, letters, at)
    runs = []
    for v in seq:
        if runs and runs[-1][0] == v:
            runs[-1][1] += 1
        else:
            runs.append([v, 1])
    sewn = [v for v, n in runs if v is not None and n >= MIN_RUN]
    order = []
    for v in sewn:
        if not order or order[-1] != v:
            order.append(v)
    out = []
    expected = list(ids)
    for li, lt in enumerate(letters):
        mine = [v for v in order if v[0] == li]
        pieces = {ci: sum(1 for v in mine if v[1] == ci) for ci in range(len(lt.columns))}
        first_seen = []
        for v in mine:
            if v[1] not in first_seen:
                first_seen.append(v[1])
        out.append({"letter": lt.char, "columns": len(lt.columns),
                    "sewn_order": [c + 1 for c in first_seen],
                    "in_order": first_seen == list(range(len(lt.columns))),
                    "pieces": [pieces[c] for c in range(len(lt.columns))],
                    "ok": first_seen == list(range(len(lt.columns))) and all(n == 1 for n in pieces.values())})
    letter_order = []
    for v in order:
        if not letter_order or letter_order[-1] != v[0]:
            letter_order.append(v[0])
    out.append({"letters_in_order": letter_order == sorted(set(letter_order)) and len(letter_order) == len(letters),
                "stray_points": stray, "points": len(a), "expected_columns": len(expected),
                "run_inside_mm": run_inside,
                "stray_at": [[round(float(a[i][0]), 2), round(float(a[i][1]), 2)]
                             for i, v in enumerate(seq) if v is None][:20]})
    return out


CLOSEUP_PAD_MM = 3.0


CLOSEUP_PX_PER_MM = 60


def sewn_closeups(path: str | Path, letters: list[Letter], at, out_dir: str | Path,
                  columns: list[tuple[int, int]] = (), points: list = ()) -> list[Path]:
    """Close-ups for a person to judge what `stitch_file_columns` flagged: each flagged column
    (letter index, column index) and each stray point, with the planned columns (grey outlines) under
    the file's stitches (green; jumps red), lined up as the check lines them up."""
    import pyembroidery
    from PIL import Image, ImageDraw

    p = _read_machine_file(path)
    raw = [(x / 10.0, -y / 10.0, c & pyembroidery.COMMAND_MASK) for x, y, c in p.stitches]
    a = np.array([(x, y) for x, y, _ in raw])
    x0, y0, x1, y1 = word_box(letters)
    if at is None:
        st = np.array([(x, y) for x, y, c in raw if c == pyembroidery.STITCH])
        a += [(x0 + x1) / 2 - (st[:, 0].min() + st[:, 0].max()) / 2, (y0 + y1) / 2 - (st[:, 1].min() + st[:, 1].max()) / 2]
    else:
        a -= [at[0] - (x0 + x1) / 2, at[1] - (y0 + y1) / 2]
    boxes = []
    for li, ci in columns:
        sh = letters[li].columns[ci].shape()
        boxes.append((f"{letters[li].char}{li + 1}_col{ci + 1}", sh.bounds))
    for k, q in enumerate(points):
        boxes.append((f"stray{k + 1}", (q[0], q[1], q[0], q[1])))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    made = []
    for name, (bx0, by0, bx1, by1) in boxes:
        bx0, by0, bx1, by1 = bx0 - CLOSEUP_PAD_MM, by0 - CLOSEUP_PAD_MM, bx1 + CLOSEUP_PAD_MM, by1 + CLOSEUP_PAD_MM
        S = CLOSEUP_PX_PER_MM
        img = Image.new("RGB", (max(1, int((bx1 - bx0) * S)), max(1, int((by1 - by0) * S))), (25, 25, 25))
        d = ImageDraw.Draw(img)
        tr = lambda q: ((q[0] - bx0) * S, (by1 - q[1]) * S)   # noqa: E731
        for lt in letters:
            for col in lt.columns:
                ring = np.array(col.shape().exterior.coords)
                d.line([tr(q) for q in ring], fill=(120, 120, 120), width=2)
        for i in range(1, len(a)):
            c = raw[i][2]
            if c not in (pyembroidery.STITCH, pyembroidery.JUMP):
                continue
            d.line([tr(a[i - 1]), tr(a[i])], fill=(80, 220, 120) if c == pyembroidery.STITCH else (230, 60, 60), width=1)
        for q in points:
            cx, cy = tr(q)
            d.ellipse([cx - 6, cy - 6, cx + 6, cy + 6], outline=(255, 210, 0), width=2)
        f = out_dir / f"sewn_{name}.png"
        img.save(f)
        made.append(f)
    return made


RUN_DEEP_MM = 1.0          # a running stitch this far inside a letter perforates the top of the puff


RUN_MIN_POINTS = 5         # fewer in a row are a tie-in or tie-off


def _runs_inside(a: np.ndarray, short: np.ndarray, near: np.ndarray, letters: list[Letter]) -> float:
    """Length in mm of running stitches (travel, or an outline that found a slit) deep inside the letters,
    in stretches of at least RUN_MIN_POINTS: tie-ins and tie-offs are shorter."""
    from shapely.geometry import Point
    from shapely.ops import unary_union

    glyph = unary_union([lt.glyph() for lt in letters])
    edge = glyph.boundary
    deep = np.array([bool(short[i] and near[i]) and glyph.contains(Point(a[i])) and edge.distance(Point(a[i])) > RUN_DEEP_MM
                     for i in range(len(a))])
    total, i = 0.0, 0
    while i < len(a):
        if not deep[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(a) and deep[j + 1]:
            j += 1
        if j - i + 1 >= RUN_MIN_POINTS:
            # A triple run goes over each stitch three times: count the ground it covers, not the thread.
            total += float(np.ptp(a[i:j + 1, 0]) + np.ptp(a[i:j + 1, 1]))
        i = j + 1
    return round(total, 1)


def preview_png(letters: list[Letter], path: str | Path, px_per_mm: float = 8.0) -> Path:
    """The letters' outlines (black), each column's pairs (coloured, start marked with a dot, end with
    a square) and its number in sewing order."""
    from PIL import Image, ImageDraw

    x0, y0, x1, y1 = word_box(letters)
    pad = 10
    W, H = int((x1 - x0) * px_per_mm) + 2 * pad, int((y1 - y0) * px_per_mm) + 2 * pad
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    tr = lambda p: (pad + (p[0] - x0) * px_per_mm, pad + (y1 - p[1]) * px_per_mm)
    colours = [(214, 39, 40), (31, 119, 180), (44, 160, 44), (148, 103, 189), (255, 127, 14)]
    n = 0
    for lt in letters:
        for k, col in enumerate(lt.columns):
            n += 1
            c = colours[k % len(colours)]
            for q in col.quads():
                for g in getattr(q, "geoms", [q]):
                    d.polygon([tr(p) for p in g.exterior.coords], fill=tuple(int(v * 0.25 + 191) for v in c))
            for l, r in col.pairs:
                d.line([tr(l), tr(r)], fill=c, width=1)
            d.line([tr(l) for l, _ in col.pairs], fill=c, width=2)
            d.line([tr(r) for _, r in col.pairs], fill=c, width=2)
            sx, sy = tr(np.mean(col.pairs[0], axis=0))
            ex, ey = tr(np.mean(col.pairs[-1], axis=0))
            d.ellipse([sx - 5, sy - 5, sx + 5, sy + 5], fill=c)
            d.rectangle([ex - 4, ey - 4, ex + 4, ey + 4], outline=c, width=2)
            mx, my = tr(np.mean(col.pairs[len(col.pairs) // 2], axis=0))
            d.text((mx + 4, my - 6), str(n), fill="black")
        for cont in lt.outline:
            d.line([tr(p) for p in np.vstack([cont, cont[:1]])], fill="black", width=1)
        for k, cp in enumerate(lt.caps):
            d.polygon([tr(p) for p in cp.shape().exterior.coords], fill=(60, 60, 60))
            cx, cy = tr(cp.centre)
            d.text((cx + 4, cy + 2), f"c{k + 1}", fill=(200, 0, 0))
        for run in lt.runs:
            d.line([tr(p) for p in run], fill=(0, 150, 150), width=1)
    img.save(path)
    return Path(path)
