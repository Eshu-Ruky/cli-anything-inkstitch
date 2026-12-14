"""Machine file (DST/PES/...) -> editable Ink/Stitch elements (P8-10).

Two layers, so that nothing the machine file sews is ever lost:

1. **Exact.** The engine's own importer (``--extension=input``,
   ``lib/extensions/input.py`` -> ``lib/stitch_plan/generate_stitch_plan.py``)
   turns the file into one ``manual_stitch`` path per run of stitches,
   one group per colour block, trims/stops as command symbols
   (``lib/svg/rendering.py color_block_to_paths``). That document re-sews the
   file needle drop for needle drop, but it is not *editable*: a manual-stitch
   path is a list of needle drops, so resizing it or changing a density means
   redigitizing.

2. **Recognized.** Each run is cut into pieces by stitch pattern, and each
   piece that matches one of the engine's own stitch types is rebuilt as that
   type, with the parameters measured from the stitches:

   * zigzag rows sharing their end points -> ``satin_column`` (rails through
     the row ends, every kept row is a rung; ``zigzag_spacing_mm``);
   * back-and-forth parallel rows joined by short turn stitches -> tatami fill
     (outline traced from the row ends, ``angle``, ``row_spacing_mm``,
     ``max_stitch_length_mm``);
   * anything else long enough -> running stitch (``running_stitch_length_mm``,
     ``bean_stitch_repeats``).

   Running pieces and sparse zigzags sewn inside the object that follows them
   become that object's underlay (contour / center walk / zigzag underlay for
   satins, fill underlay for fills); running pieces inside an adjacent fill
   are its travel and are dropped (the engine routes its own). Before a
   satin, a running piece is its underlay only when it has the shape the
   engine sews (fit_satin_underlay, P8-10b), with the inset measured; else
   it is the digitizer's own run and stays a running element, and so does a
   satin-like zigzag that later tops cover (a junction patch). A column the
   file sewed end to end gets start/end_at_nearest_point False. Lock stitches
   are dropped (the engine adds its own ties). A piece that matches nothing
   stays a ``manual_stitch`` path, so the import is always complete.

Every attribute written here is one the engine reads; the readers are cited
next to each writer below and the names are checked against the mined param
table (``schema/engine_params.json``, CLAUDE.md rule 2).
"""

from __future__ import annotations

import functools
import json
import math
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path

from lxml import etree

from cli_anything_inkstitch.svg.attrs import (
    CONNECTION_END,
    CONNECTION_START,
    INKSCAPE_NS,
    SVG_NS,
    XLINK_NS,
    qname,
)

from cli_anything_inkstitch.svg.units import PIXELS_PER_MM as PX_PER_MM  # noqa: E402  one scale authority

# ---- tuned thresholds (mm / degrees); each one is reasoned next to it ------
# A stroke is a straight run of stitches: tatami rows are exactly straight
# (lib/stitches/fill.py stitch_row walks one grating line), satin rows are a
# single stitch. 12 degrees keeps a gently curving running stitch from being
# cut into one stroke per stitch but never merges a row with its turn.
STRAIGHT_DEG = 12.0
# Consecutive rows of a zigzag point opposite ways: cos < -0.85 is ~148 deg,
# loose enough for a satin turning a tight corner (rows fan out).
REVERSAL_COS = -0.85
# A row must be wider than this to count: the engine's lock stitches
# ("half_stitch" ties, lib/stitches/ties.py) are back-and-forth stitches of
# ~0.5 mm and must not read as a satin.
MIN_ROW_MM = 0.6
# Rows k and k+2 of a real zigzag are offset by the spacing; a bean stitch or a
# lock sews the same segment again (offset ~0).
MIN_ADVANCE_MM = 0.08
# Fewer rows than this is not worth an object (and is often a tie-off).
MIN_ROWS = 6
# A turn stitch between tatami rows is about one row spacing long; anything
# much longer is travel and ends the section.
MAX_TURN_MM = 1.6
# Zigzag rows sparser than this are underlay, not a top-stitched object
# (engine zigzag underlay default spacing 3 mm, fill underlay rows 3 mm;
# top stitching is well under 1 mm).
UNDERLAY_SPACING_MM = 1.2
# A running piece shorter than this, or one that never leaves a small box, is a
# tie or a stub; the engine adds its own ties when it re-plans.
MIN_RUN_MM = 2.0
# Running stitch simplification tolerance (keeps corners, drops collinear
# needle drops -- the engine resamples at running_stitch_length_mm).
RUN_SIMPLIFY_MM = 0.1
# How far a piece may stray outside an object and still be its underlay/travel.
INSIDE_TOL_MM = 0.35
INSIDE_FRACTION = 0.02
# Against the tops of a block together (where a design's fill was knocked out
# under a later object, its underlay and travel still cross the hole):
# within 1 mm, 85 % of the length.
LOOSE = (1.0, 0.15)
# Satin rail simplification: a row may be dropped as a rung when both its ends
# lie within this of the rails through the kept rows.
RAIL_TOL_MM = 0.08

_PARAMS_FILE = Path(__file__).resolve().parent.parent / "schema" / "engine_params.json"


@functools.lru_cache(maxsize=1)
def _mined() -> dict:
    """The shipped mined param table, read once (it is 118 KB and was
    re-parsed for every element written)."""
    return json.loads(_PARAMS_FILE.read_text())["stitch_types"]


def check_param_names(kind: str, attrs: dict) -> None:
    """Every inkstitch attribute written for an element of stitch type `kind`
    must be one the engine reads (mined table, CLAUDE.md rule 2). Tatami is
    the `auto_fill` type; its definer `fill_method` is mined on the other fill
    types, and the value must be one of its mined options."""
    mined = _mined()
    known = set(mined[kind])
    bad = [a for a in attrs if a not in known and a != "fill_method"]
    if "fill_method" in attrs:
        opts = mined["contour_fill"]["fill_method"]["options"]
        if kind != "auto_fill" or attrs["fill_method"] not in opts:
            bad.append("fill_method")
    if bad:
        raise AssertionError(f"{kind}: not engine params: {bad}")


# ---------------------------------------------------------------------------
# 1. read the engine's import document
# ---------------------------------------------------------------------------

@dataclass
class Run:
    points: list[tuple[float, float]]          # px, absolute
    trim_after: bool = False
    stop_after: bool = False


@dataclass
class Block:
    color: str
    runs: list[Run] = field(default_factory=list)


def _local(tag) -> str:
    return etree.QName(tag).localname if isinstance(tag, str) else ""


def _path_points(d: str) -> list[tuple[float, float]]:
    """The engine writes `M x y x y ...` (rendering.py color_block_to_paths)."""
    toks = d.replace(",", " ").replace("M", " ").replace("L", " ").split()
    vals = [float(t) for t in toks]
    return list(zip(vals[0::2], vals[1::2]))


def read_engine_import(tree) -> tuple[list[Block], dict]:
    """Blocks and runs from the engine's import SVG, transforms baked.

    Structure written by lib/svg/rendering.py render_stitch_plan: one layer,
    one ``<g id="__color_block_N__">`` per colour block, one manual-stitch path
    per point list; trims/stops are command groups whose connector's
    ``connection-end`` names the path (lib/commands.py add_commands; read back
    the same way as lib/commands.py find_commands).
    """
    from cli_anything_inkstitch.svg.units import bake_transforms

    bake_transforms(tree)            # CLAUDE.md rule 5: never read raw d
    root = tree.getroot()
    commands: dict[str, set[str]] = {}
    for g in root.iter(f"{{{SVG_NS}}}g"):
        conn = use = None
        for c in g:
            if _local(c.tag) == "path" and (CONNECTION_END in c.attrib):
                conn = c
            elif _local(c.tag) == "use":
                use = c
        if conn is None or use is None:
            continue
        target = conn.get(CONNECTION_END, "").lstrip("#")
        if target.startswith("command_use"):      # connector drawn the other way
            target = conn.get(CONNECTION_START, "").lstrip("#")
        href = use.get(f"{{{XLINK_NS}}}href") or use.get("href") or ""
        commands.setdefault(target, set()).add(href.lstrip("#").removeprefix("inkstitch_"))

    blocks: list[Block] = []
    for g in root.iter(f"{{{SVG_NS}}}g"):
        if not (g.get("id") or "").startswith("__color_block_"):
            continue
        block = None
        for p in g:
            if _local(p.tag) != "path" or p.get(qname("stroke_method")) != "manual_stitch":
                continue
            style = p.get("style") or ""
            color = "#000000"
            for part in style.split(";"):
                k, _, v = part.partition(":")
                if k.strip() == "stroke":
                    color = v.strip()
            if block is None:
                block = Block(color=color)
                blocks.append(block)
            cmds = commands.get(p.get("id"), set())
            block.runs.append(Run(points=_path_points(p.get("d")),
                                  trim_after="trim" in cmds,
                                  stop_after="stop" in cmds))
    size = {k: root.get(k) for k in ("width", "height", "viewBox")}
    return blocks, size


# ---------------------------------------------------------------------------
# 2. segment a run by stitch pattern
# ---------------------------------------------------------------------------

def _mm(p):
    return (p[0] / PX_PER_MM, p[1] / PX_PER_MM)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _len(v):
    return math.hypot(v[0], v[1])


def _unit(v):
    n = _len(v)
    return (v[0] / n, v[1] / n) if n > 1e-12 else (0.0, 0.0)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _median(xs):
    xs = sorted(xs)
    if not xs:
        return 0.0
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


@dataclass
class Stroke:
    """A straight run of stitches: points[i0..i1] of the run (inclusive)."""
    i0: int
    i1: int
    a: tuple[float, float]
    b: tuple[float, float]

    @property
    def length(self):
        return _len(_sub(self.b, self.a))

    @property
    def dir(self):
        return _unit(_sub(self.b, self.a))


def strokes_of(pts) -> list[Stroke]:
    cos_lim = math.cos(math.radians(STRAIGHT_DEG))
    out: list[Stroke] = []
    i0 = 0
    first = None
    for i in range(len(pts) - 1):
        u = _unit(_sub(pts[i + 1], pts[i]))
        if first is None:
            first = u
            continue
        if _dot(first, u) < cos_lim:
            out.append(Stroke(i0, i, pts[i0], pts[i]))
            i0, first = i, u
    if len(pts) >= 2:
        out.append(Stroke(i0, len(pts) - 1, pts[i0], pts[-1]))
    return out


@dataclass
class Piece:
    kind: str                      # "zigzag" | "running"
    i0: int
    i1: int
    rows: list[Stroke] = field(default_factory=list)
    turns: int = 0                 # rows joined through a short turn stitch


def segment(pts) -> list[Piece]:
    """Cut a run (mm points) into zigzag pieces and the running pieces between."""
    strokes = strokes_of(pts)
    pieces: list[Piece] = []
    k = 0
    n = len(strokes)
    while k < n:
        if strokes[k].length < MIN_ROW_MM:
            k += 1
            continue
        rows = [strokes[k]]
        turns = 0
        j = k
        side = 0.0
        while True:
            nxt = j + 1
            turn = False
            if nxt < n and strokes[nxt].length < MAX_TURN_MM and nxt + 1 < n \
                    and _dot(strokes[nxt + 1].dir, rows[-1].dir) < REVERSAL_COS \
                    and strokes[nxt + 1].length >= MIN_ROW_MM:
                nxt, turn = nxt + 1, True
            if nxt < n and strokes[nxt].length >= MIN_ROW_MM \
                    and _dot(strokes[nxt].dir, rows[-1].dir) < REVERSAL_COS:
                rows.append(strokes[nxt])
                turns += turn
                j = nxt
                side = 0
            elif not turn and nxt < n and _open_zig(rows, strokes[nxt], side):
                # an open zigzag (sparse underlay rows, zigzag stitch): rows
                # turn > 60 deg, alternately left and right
                side = _cross(rows[-1].dir, strokes[nxt].dir)
                rows.append(strokes[nxt])
                j = nxt
            else:
                break
        found = False
        for part in (q for c in _split_at_corners(rows)
                     for p in _split_at_turns(c, _count_turns(c) if len(c) < len(rows) else turns)
                     for q in _split_column_breaks(p, _count_turns(p))):
            part = _trim_ends(part)
            pt = turns if len(part) == len(rows) else _count_turns(part)
            if _short_tatami(part, pt) or \
                    (len(part) >= MIN_ROWS and _advance(part) >= MIN_ADVANCE_MM):
                for sub in _split_by_density(part):
                    if len(sub) < MIN_ROWS and not _short_tatami(sub, _count_turns(sub)):
                        continue
                    t = pt if len(sub) == len(part) else _count_turns(sub)
                    pieces.append(Piece("zigzag", sub[0].i0, sub[-1].i1, sub, t))
                    found = True
        k = j + 1 if found else k + 1
    # fill the gaps with running pieces
    out: list[Piece] = []
    cur = 0
    for p in pieces:
        if p.i0 > cur:
            out.append(Piece("running", cur, p.i0))
        out.append(p)
        cur = p.i1
    if cur < len(pts) - 1:
        out.append(Piece("running", cur, len(pts) - 1))
    return out


def _cross(a, b) -> float:
    return a[0] * b[1] - a[1] * b[0]


def _open_zig(rows, nxt: Stroke, side: float) -> bool:
    last = rows[-1]
    if nxt.length < MIN_ROW_MM or not (0.5 <= nxt.length / last.length <= 2.0):
        return False
    if _dot(last.dir, nxt.dir) > 0.5:          # turn of less than 60 deg
        return False
    c = _cross(last.dir, nxt.dir)
    return side == 0 or (c > 0) != (side > 0)


def _short_tatami(rows, turns) -> bool:
    """A tatami section of a few rows: the engine sews a fill in sections
    (lib/stitches/auto_fill.py), and one squeezed between travel can be 3-5
    rows. Rows joined by a turn stitch every time and parallel to within 3
    deg is a pattern no tie or running line makes, so MIN_ROWS is waived."""
    if len(rows) < 3 or len(rows) >= MIN_ROWS or _count_turns(rows) != len(rows) - 1:
        return False
    ref = rows[0].dir
    return all(abs(_dot(r.dir, ref)) >= math.cos(math.radians(3)) for r in rows) \
        and _advance(rows) >= MIN_ADVANCE_MM


# P8-10c: an end row of an engine satin is never much longer than the row two
# on (the rails end; the last rungs are the end edge). Measured on the column
# ends the import kept, 19 designs sewn from their sources with and without
# underlay, every stitch labelled by element: 776 true end rows reach 1.29x
# the row two on; of 672 end rows that came from another element (a running
# line leaving across the rows, the underlay's connector, the next column),
# 99 are longer than the row two on, up to 1.79x, all of which the old
# 1.6x + 0.3 mm let through. This limit stops 29 of them and no true end.
END_ROW_MAX_RATIO = 1.35
END_ROW_SLACK_MM = 0.1     # one DST step


def _row_like(r: Stroke, ref: Stroke) -> bool:
    """r matches ref (the row two on, same way across): direction within 25
    deg and not more than END_ROW_MAX_RATIO longer. Shorter is fine down to a
    quarter: columns taper and fills narrow toward a curved edge; a stitch
    crossing in from elsewhere is the long one."""
    if _dot(r.dir, ref.dir) < math.cos(math.radians(25)):
        return False
    # ...and not a quarter of it: that is a tie sewn back and forth over the
    # last row's end (lib/stitches/ties.py), which would pinch the rails
    return 0.25 * ref.length <= r.length <= END_ROW_MAX_RATIO * ref.length + END_ROW_SLACK_MM


def _pieces(r: Stroke) -> int:
    """Stitches the row was sewn in."""
    return r.i1 - r.i0


# P8-10e: a hook the underlay fit cannot remove (no fitted underlay to show
# where the connector starts). The engine cuts a satin row into pieces only
# when it is longer than max_stitch_length_mm, evenly
# (lib/elements/satin_column.py do_satin -> _get_split_points_default ->
# running_stitch.split_segment_even_dist), and the way back to the next
# rung reuses that row's count (split_segment_even_n). So beside rows sewn
# as one stitch, a first row sewn as two or more and no longer than the row
# two on is not a rung: it is a running line (travel, a hand run's end)
# that reversed into the column. Measured on the labelled corpus (19
# designs with and without underlay, satins with no fitted underlay): it
# drops 32 first rows, 29 from another element and 3 lock stitches sewn
# over the column's start (labelled the column's own; the engine adds its
# ties again), no rung.
# Last rows are left alone: there a split end rung is real (wide_shape's
# last rung, 3 pieces) and the leaving stitch already has END_ROW_MAX_RATIO.
TRIM_PIECES = True


def _extra_pieces(r: Stroke, nb: Stroke, ref: Stroke) -> bool:
    """r (a first row) is sewn in more stitches than its neighbour and the
    row two on, both one stitch, and is no longer than the row two on."""
    if not TRIM_PIECES:
        return False
    n = _pieces(r)
    return n > 1 and _pieces(nb) == 1 and _pieces(ref) == 1 \
        and r.length <= ref.length + END_ROW_SLACK_MM


def _trim_ends(rows: list) -> list:
    """The stitch that arrives at a column (travel from the underlay's end, a
    tie) can reverse against the first row and so join the zigzag; it then
    crosses the column and twists the rails. Drop end rows that do not look
    like the row two on."""
    while len(rows) >= 3 and not _row_like(rows[0], rows[2]):
        rows = rows[1:]
    while len(rows) >= 3 and not _row_like(rows[-1], rows[-3]):
        rows = rows[:-1]
    return rows


def _trim_extra_pieces(rows: list) -> list:
    """Drop first rows sewn in more stitches than the engine would."""
    while len(rows) >= 3 and _extra_pieces(rows[0], rows[1], rows[2]):
        rows = rows[1:]
    return rows


# P8-10c: where one zigzag of the file is two places. The engine plots a
# satin's needle points walking both rails forward
# (lib/elements/satin_column.py plot_points_on_rails, zigzag_spacing apart on
# the outer rail; do_satin sews a0 b0 a1 b1 ...), so inside one column each
# stitch moves one side by about the spacing. Two stitches in a row that each
# move their side by more than BREAK_STEP_SPACINGS spacings are a travel
# stitch to somewhere else, which segment() took for a row because it
# happened to reverse. Measured over 19094 row pairs of 19 designs whose
# every stitch is labelled by element: inside a column 1.25x the spacing at
# the 99th percentile and 2.92x at most; at column boundaries up to 24x. The
# spacing is the rows' own around the stitch: a zigzag underlay runs on into
# the top with no break at several times the top's spacing.
BREAK_STEP_SPACINGS = 3.0
BREAK_STEP_MIN_MM = 1.0
BREAK_AROUND = 6


def _split_column_breaks(rows, turns) -> list[list]:
    """Cut a satin-like zigzag at a travel stitch (dropped: it is a rung of
    neither side). Tatami rows (joined by turn stitches) are left alone."""
    if len(rows) < 3 or turns >= 0.5 * (len(rows) - 1):
        return [rows]
    pairs = _row_pairs(rows)
    spacing = _satin_spacing(rows)
    if spacing <= 0:
        return [rows]
    step = [0.0] + [max(_len(_sub(p[0], q[0])), _len(_sub(p[1], q[1])))
                    for q, p in pairwise(pairs)]
    for k in range(1, len(rows) - 1):
        # the step of the rows around: a zigzag underlay runs on into the
        # top with no break (_split_by_density cuts it later) at several
        # times the top's spacing
        around = [step[j] for j in range(max(1, k - BREAK_AROUND), min(len(step), k + 2 + BREAK_AROUND))
                  if j not in (k, k + 1)]
        local = max(spacing, _median(around)) if around else spacing
        lim = max(BREAK_STEP_SPACINGS * local, BREAK_STEP_MIN_MM)
        if step[k] > lim and step[k + 1] > lim:
            return [rows[:k]] + _split_column_breaks(rows[k + 1:], _count_turns(rows[k + 1:]))
    return [rows]


# P8-10d: the engine sews a satin with every row sharing its end point with
# the next: do_satin adds a, the split points to b, b, then the split points
# back to the next a (lib/elements/satin_column.py do_satin), and the zigzag
# underlay walks its points the same way (do_zigzag_underlay). So inside one
# column there is never a separate turn stitch between rows; one in a
# satin-like zigzag (one that is not mostly tatami turns) is where the file
# went from one place to another: a column's end, the next column's
# underlay and ties, then that column. Where the next column is sewn back
# over the previous one's end (Barstitch A feet, X and R ends), the rows
# either side reverse and segment() takes them as one zigzag. Measured on 19
# designs labelled stitch by stitch, sewn with and without underlay: 225 of
# 227 turn joints inside imported satins were at a column boundary or end,
# 2 inside one column (tight_curves, a cusp).
def _split_at_turns(rows, turns) -> list[list]:
    """Cut a satin-like zigzag at every row joined to the one before through a
    separate turn stitch. Tatami rows (joined by turn stitches) are left
    alone."""
    if len(rows) < 3 or turns == 0 or turns >= 0.5 * (len(rows) - 1):
        return [rows]
    out = [[rows[0]]]
    for a, b in pairwise(rows):
        if b.i0 > a.i1:
            out.append([b])
        else:
            out[-1].append(b)
    return out


# P8-10e: the rows of an engine satin reverse against each other: do_satin
# sews a, b, then the next a (lib/elements/satin_column.py do_satin), so
# consecutive rows point opposite ways up to the zigzag's slant; the open
# zigzag of an underlay (do_zigzag_underlay) turns the same large angle at
# every row. A single row at about a right angle (turn under ~110 deg)
# between two reversals is neither: it is the step from one column into
# another sewn on from its corner (DejaVu's L: stem, then foot; E and Z
# arms), which segment() took in as an open-zigzag row. Measured on every
# joint inside imported satins of the labelled corpus (19 designs with and
# without underlay): 16 such joints between two source columns, 3 at a
# column end, 1 inside one column (0.11). CORNER_DOT sits in the gap: the
# boundary joints measured -0.31..0.30, every other non-reversing joint
# -0.39 and below.
SPLIT_CORNERS = True
CORNER_DOT = -0.35


def _split_at_corners(rows) -> list[list]:
    """Cut a zigzag before a row square to the one before, where the rows
    either side of that joint reverse."""
    if not SPLIT_CORNERS or len(rows) < 3:
        return [rows]
    rev = [_dot(a.dir, b.dir) < REVERSAL_COS for a, b in pairwise(rows)]
    out = [[rows[0]]]
    for i in range(1, len(rows)):
        if _dot(rows[i - 1].dir, rows[i].dir) > CORNER_DOT \
                and (i < 2 or rev[i - 2]) and (i >= len(rev) or rev[i]):
            out.append([rows[i]])
        else:
            out[-1].append(rows[i])
    return out


def _count_turns(rows) -> int:
    """Rows joined through a separate turn stitch (tatami) rather than sharing
    their end point (satin)."""
    return sum(1 for a, b in pairwise(rows) if b.i0 > a.i1)


def _split_by_density(rows) -> list[list]:
    """Underlay zigzag rows run straight into the top stitching with no break;
    cut where the cycle advance jumps across UNDERLAY_SPACING_MM."""
    if len(rows) < 2 * MIN_ROWS:
        return [rows]
    adv = [_perp(rows[max(i - 2, 0)], rows[min(i + 2, len(rows) - 1)]) / 2
           for i in range(len(rows))]
    sparse = [a >= UNDERLAY_SPACING_MM for a in adv]
    groups: list[list] = [[rows[0]]]
    labels = [sparse[0]]
    for r, sp in zip(rows[1:], sparse[1:]):
        if sp == labels[-1]:
            groups[-1].append(r)
        else:
            groups.append([r])
            labels.append(sp)
    # A few sparse rows at a transition (the underlay's last rows running
    # into the column) stay apart: folded into the column they pull its end
    # rungs out of line; segment() leaves groups under MIN_ROWS as running.
    # A few dense rows (a fill narrowing at an edge measures sparse around
    # them) fold back into their neighbour.
    out: list[list] = []
    out_sparse: list[bool] = []
    for g, sp in zip(groups, labels):
        if not sp and len(g) < MIN_ROWS and out or out and not out_sparse[-1] and len(out[-1]) < MIN_ROWS and not sp:
            out[-1].extend(g)
        else:
            out.append(list(g))
            out_sparse.append(sp)
    return out


def _mid(s: Stroke):
    return ((s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2)


def _perp(r1: Stroke, r2: Stroke) -> float:
    """Distance between the lines of two (near-parallel) rows, across them:
    the advance along a satin column or across tatami rows, without the
    slide along the rows that a shaped outline adds."""
    return abs(_cross(r1.dir, _sub(_mid(r2), _mid(r1))))


def _satin_spacing(rows) -> float:
    """Median rung-to-rung distance as satin_column.py _stitch_distance takes
    it (perpendicular to the previous stitch, larger of the two ends)."""
    ds = []
    for i in range(len(rows) - 2):
        r, q = rows[i], rows[i + 2]
        ds.append(max(abs(_cross(r.dir, _sub(q.a, r.a))), abs(_cross(r.dir, _sub(q.b, r.a)))))
    return _median(ds)


def _advance(rows) -> float:
    return _median([_perp(rows[i], rows[i + 2]) for i in range(len(rows) - 2)])


# ---------------------------------------------------------------------------
# 3. objects
# ---------------------------------------------------------------------------

@dataclass
class Obj:
    kind: str                       # satin | fill | running | manual | drop
    pts: list                       # mm points this object came from
    attrs: dict = field(default_factory=dict)
    d: str = ""                     # path data in px
    poly: object = None             # shapely polygon (mm), satin/fill
    rows: list = field(default_factory=list)
    spacing: float = 0.0
    angle: float = 0.0
    note: str = ""
    trim_after: bool = False
    stop_after: bool = False
    stitch_lengths: list = field(default_factory=list)
    split_mm: float | None = None
    pairs: list | None = None       # rungs (side A, side B) when not from rows
                                    # (two satin halves merged, P8-10a)
    keep: bool = False              # running piece kept as an element although
                                    # sewn inside a top (P8-10b underlay run)
    ul_model: list = field(default_factory=list)   # (kind, params) engine underlay
                                                   # recognized by fit_satin_underlay


def _row_pairs(rows):
    """One (side A, side B) point pair per row -- a rung. Rows alternate, but
    a row sewn as two strokes (a split point off the line) would flip a
    parity count, so each row's ends are matched to the previous rung's
    sides by distance."""
    pairs = [(rows[0].a, rows[0].b)]
    for r in rows[1:]:
        pa, pb = pairs[-1]
        keep = _len(_sub(r.a, pa)) + _len(_sub(r.b, pb))
        swap = _len(_sub(r.b, pa)) + _len(_sub(r.a, pb))
        pairs.append((r.a, r.b) if keep <= swap else (r.b, r.a))
    return pairs


def _dist_point_seg(p, a, b):
    ab = _sub(b, a)
    L2 = _dot(ab, ab)
    if L2 < 1e-12:
        return _len(_sub(p, a))
    t = max(0.0, min(1.0, _dot(_sub(p, a), ab) / L2))
    return _len(_sub(p, (a[0] + ab[0] * t, a[1] + ab[1] * t)))


def _keep_rungs(pairs, tol):
    """Greedy: keep a row as a rung only when dropping it would move either
    rail by more than `tol`. Equal node counts on both rails -> the engine
    pairs nodes as rungs (lib/elements/satin_column.py _synthesize_rungs)."""
    keep = [0]
    i = 0
    n = len(pairs)
    while i < n - 1:
        j = i + 1
        while j + 1 < n:
            cand = j + 1
            ok = all(_dist_point_seg(pairs[m][s], pairs[i][s], pairs[cand][s]) <= tol
                     for m in range(i + 1, cand) for s in (0, 1))
            if not ok:
                break
            j = cand
        keep.append(j)
        i = j
    return [pairs[k] for k in keep]


def _fmt(v: float) -> str:
    return f"{v:.4f}".rstrip("0").rstrip(".")


def _d_px(pts_mm, closed=False) -> str:
    s = "M " + " L ".join(f"{_fmt(x * PX_PER_MM)},{_fmt(y * PX_PER_MM)}" for x, y in pts_mm)
    return s + (" Z" if closed else "")


def _round(v, q=0.05):
    return round(round(v / q) * q, 3)


def _swept(rows):
    """Area the rows cover: the union of the quads between consecutive rows
    (a satin ring closes on itself, so one outline polygon would not do)."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    quads = []
    pairs = _row_pairs(rows)
    for (a0, b0), (a1, b1) in pairwise(pairs):
        g = Polygon([a0, b0, b1, a1])
        if not g.is_valid:
            g = g.buffer(0)
        if not g.is_empty:
            quads.append(g)
    return unary_union(quads) if quads else Polygon()


def zigzag_to_obj(rows, turns) -> Obj:
    poly = _swept(rows)
    # k -> k+2 is one zigzag cycle (row k+1 is the way back). The engine
    # places rung k+2 `zigzag_spacing` from rung k measured the way
    # satin_column.py _stitch_distance measures it: across the previous
    # stitch, at both ends of the new one, the larger (the outside of a curve).
    spacing = _satin_spacing(rows)
    is_fill = turns >= 0.5 * (len(rows) - 1)
    if is_fill:
        # Tatami: rows k and k+1 are adjacent grating lines (fill.py
        # intersect_region_with_grating), so a row spacing is half a cycle.
        # Engine direction = Point(-1, 0).rotate(-angle) (utils/geometry.py
        # Point.rotate) = (-cos a, sin a): a row along (dx, dy) in SVG (y
        # down) has angle atan2(-dy, dx) mod 180. Median over all rows (folded
        # to one direction first), so one clipped end row cannot tilt it.
        def a_of(v):
            return math.degrees(math.atan2(-v[1], v[0]))
        ref = a_of(rows[len(rows) // 2].dir)
        offs = [((a_of(r.dir) - ref + 90.0) % 180.0) - 90.0 for r in rows]
        ang = (ref + _median(offs)) % 180.0
        return Obj("fill", [], poly=poly, rows=rows, spacing=_advance(rows) / 2, angle=ang)
    obj = Obj("satin", [], poly=poly, rows=rows, spacing=spacing)
    return obj


def _split_length(pts, rows) -> float | None:
    """Rows sewn as several stitches (a split satin; satin_column.py
    get_split_points cuts a row longer than max_stitch_length_mm into equal
    pieces no longer than it): the longest piece, rounded up to 0.1 mm --
    the smallest max_stitch_length_mm that gives the same pieces. None when
    most rows are one stitch."""
    split_rows = [r for r in rows if r.i1 - r.i0 > 1]
    if len(split_rows) < 0.3 * len(rows):
        return None
    longest = max(_len(_sub(pts[i + 1], pts[i])) for r in split_rows for i in range(r.i0, r.i1))
    return math.ceil(longest * 10 - 1e-6) / 10


def classify_run(run_mm) -> list[Obj]:
    objs: list[Obj] = []
    for p in segment(run_mm):
        pts = run_mm[p.i0:p.i1 + 1]
        if p.kind == "zigzag":
            o = zigzag_to_obj(p.rows, p.turns)
            o.pts = pts
            o.stitch_lengths = [_len(_sub(pts[i + 1], pts[i])) for i in range(len(pts) - 1)]
            o.split_mm = _split_length(run_mm, p.rows)
            objs.append(o)
        else:
            objs.append(Obj("running", pts))
    return objs


def _simplify(pts, tol):
    from shapely.geometry import LineString
    if len(pts) < 3:
        return list(pts)
    return list(LineString(pts).simplify(tol, preserve_topology=False).coords)


def _path_len(pts):
    return sum(_len(_sub(pts[i + 1], pts[i])) for i in range(len(pts) - 1))


def _bean_repeats(pts) -> tuple[list, int]:
    """A bean stitch sews A-B-A-B...: drop the back-and-forth, report repeats
    (stroke.py bean_stitch_repeats: each stitch repeated 2*n extra times)."""
    if len(pts) < 5:
        return pts, 0
    back = sum(1 for i in range(len(pts) - 2) if _len(_sub(pts[i], pts[i + 2])) < 0.05)
    if back < 0.6 * (len(pts) - 2):
        return pts, 0
    # A B A B C B C D ...: keep every third point for repeats=1
    uniq = [pts[0]]
    for q in pts[1:]:
        if all(_len(_sub(q, u)) > 0.05 for u in uniq[-2:]):
            uniq.append(q)
    return uniq, 1


def _inside(pts, poly, tol=INSIDE_TOL_MM, fraction=None) -> bool:
    from shapely.geometry import LineString, Point
    if poly is None or poly.is_empty:
        return False
    if len(pts) < 2:
        return poly.buffer(tol).contains(Point(pts[0]))
    g = LineString(pts)
    # a stitch or two crossing the edge (the first stitch of an underlay
    # leaving the previous object's end point) does not make it foreign
    frac = INSIDE_FRACTION if fraction is None else fraction
    return g.difference(poly.buffer(tol)).length <= frac * g.length


def _angle_diff(a, b) -> float:
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def _merge_fills(objs: list[Obj]) -> list[Obj]:
    """Monotone sections of one tatami fill come out as separate zigzags joined
    by travel (lib/stitches/auto_fill.py sews one section, travels, sews the
    next). Union the sections that share angle and spacing and touch, within
    a stretch of the block that no satin interrupts; the merged fill sews
    where its first section did."""
    from shapely.ops import unary_union
    out = list(objs)
    start = 0
    while start < len(out):
        end = start
        while end < len(out) and out[end].kind != "satin":
            end += 1
        idx = [i for i in range(start, end) if out[i].kind == "fill"]
        parent = {i: i for i in idx}

        def find(i, parent=parent):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        for x in range(len(idx)):
            for y in range(x + 1, len(idx)):
                p, q = out[idx[x]], out[idx[y]]
                if _angle_diff(p.angle, q.angle) < 2.0 \
                        and abs(p.spacing - q.spacing) < 0.1 * max(p.spacing, q.spacing) + 0.02 \
                        and p.poly.buffer(max(p.spacing, q.spacing) * 4).intersects(q.poly):
                    parent[find(idx[y])] = find(idx[x])
        groups: dict[int, list[int]] = {}
        for i in idx:
            groups.setdefault(find(i), []).append(i)
        for members in groups.values():
            if len(members) < 2:
                continue
            members.sort()
            head = out[members[0]]
            sp = min(out[m].spacing for m in members)
            head.poly = unary_union([out[m].poly.buffer(out[m].spacing * 1.5)
                                     for m in members]).buffer(-sp * 1.5)
            for m in members[1:]:
                head.rows = head.rows + out[m].rows
                head.pts = head.pts + out[m].pts
                head.stitch_lengths += out[m].stitch_lengths
                out[m].kind = "merged"
        start = end + 1
    return [o for o in out if o.kind != "merged"]


# ---- satin halves (P8-10a) --------------------------------------------------
# A satin the engine enters or leaves in the middle is sewn in two halves:
# lib/elements/satin_column.py to_stitch_groups splits the top layer at the
# end point (_split_top_layer: start -> cut, then the far end -> cut,
# reversed), with start_at_nearest_point / end_at_nearest_point on by
# default. Read back, that is two satins meeting at the cut, the second sewn
# back towards the first, with travel between them. One column re-sews the
# way the file did: the engine splits it again from its neighbours.

# P8-10d: off. On 19 designs labelled stitch by stitch (font batches and the
# reference designs, each also sewn without underlay), _halves accepted 45
# pairs and 43 of them were two different source columns (serifs either side
# of a stem, a stroke split at a junction, a short column sewn back to the
# previous one), joined into one satin that bridges the gap between them.
# The 2 real pairs were both tight_curves. Nothing in the file tells them
# apart: the engine adds ties only at a jump (lib/stitch_plan/stitch_plan.py
# stitch_groups_to_stitch_plan), so two columns closer than collapse_len are
# stitched through like one column's halves; both halves and two columns
# meet at a shared rung; the travel between is the next column's underlay
# either way (satin_column.py _sort_stitch_groups). Off, 21 files re-sew
# closer (excess + missing 95.0 -> 93.7 m, thread ratio error 0.92 -> 0.86)
# and tight_curves comes back as two satins (+1 %).
MERGE_SATIN_HALVES = False

HALF_MEET_WIDTHS = 1.0    # cut ends within one column width of each other
HALF_FAR_WIDTHS = 1.5     # ...and the second half's far end well away
HALF_BACK_DEG = 35.0      # the second half advances back along the first
HALF_SPACING_RATIO = 0.3  # same zigzag spacing (+-30 %)
HALF_TAIL_PAIRS = 2       # rows at the cut: a half row, the end-path stitch


def _pair_mid(p):
    return ((p[0][0] + p[1][0]) / 2, (p[0][1] + p[1][1]) / 2)


def _advance_dir(pairs, at_end: bool, n: int = 8, tail: int = HALF_TAIL_PAIRS):
    """Direction the column advances in over its last (or first) rungs, the
    rows at the cut left out."""
    seg = (pairs[-(n + tail):len(pairs) - tail] if at_end else pairs[:n])
    a, b = _pair_mid(seg[0]), _pair_mid(seg[-1])
    return _unit(_sub(b, a))


def _tail_cut(pairs):
    t = HALF_TAIL_PAIRS
    return pairs[:-t] if len(pairs) > t + 2 else pairs


def _halves(a: Obj, b: Obj) -> bool:
    if a.kind != "satin" or b.kind != "satin" or _is_underlay_density(a) \
            or _is_underlay_density(b) or a.trim_after or a.stop_after:
        return False
    if len(a.rows) < MIN_ROWS or len(b.rows) < MIN_ROWS:
        return False
    if abs(a.spacing - b.spacing) > HALF_SPACING_RATIO * max(a.spacing, b.spacing):
        return False
    # the rows at the cut (a half row, the stitch out to the end point) left
    # out: they can reach across the column
    pa, pb = _tail_cut(_row_pairs(a.rows)), _tail_cut(_row_pairs(b.rows))
    width = _median([_len(_sub(x, y)) for x, y in pa[-6:] + pb[-6:]])
    cut_a, cut_b, far_b = _pair_mid(pa[-1]), _pair_mid(pb[-1]), _pair_mid(pb[0])
    if _len(_sub(cut_a, cut_b)) > HALF_MEET_WIDTHS * width:
        return False
    # b's far end is away from the cut: it was reached by travel
    if _len(_sub(far_b, cut_a)) < HALF_FAR_WIDTHS * width:
        return False
    # b runs back along a: both advance towards the cut, from either side
    back = _unit(_sub(cut_b, far_b))
    if len(pa) >= 8:
        return _dot(_advance_dir(pa, True, tail=0), back) < -math.cos(math.radians(HALF_BACK_DEG))
    # a is a stub (the cut next to its start): it lies on b's line, past b
    from shapely.geometry import LineString, Point
    line = LineString([far_b, (cut_b[0] + back[0] * 3 * width, cut_b[1] + back[1] * 3 * width)])
    return all(line.distance(Point(_pair_mid(p))) < 0.5 * width for p in pa)


def _join_halves(a: Obj, b: Obj) -> list:
    """Rungs of the whole column: a's from its start up to where b's (cut
    rows dropped) end, then b's reversed out to the far end."""
    pa = _row_pairs(a.rows)
    pb = _row_pairs(b.rows)
    # b's sides named the way a's are, by the rung each sewed at the cut
    (a0, a1), (b0, b1) = pa[-1], pb[-1]
    if _len(_sub(b1, a0)) + _len(_sub(b0, a1)) < _len(_sub(b0, a0)) + _len(_sub(b1, a1)):
        pb = [(y, x) for x, y in pb]
    tail = HALF_TAIL_PAIRS
    pa_k = pa[:-tail] if len(pa) > tail + 2 else pa
    pb_k = pb[:-tail] if len(pb) > tail + 2 else pb
    end_b = _pair_mid(pb_k[-1])
    cut = min(range(len(pa_k)), key=lambda i: _len(_sub(_pair_mid(pa_k[i]), end_b)))
    return pa_k[:cut] + pb_k[::-1]


def _merge_satin_halves(objs: list[Obj]) -> list[Obj]:
    """Merge each pair of satin halves (see above). The pair is two top
    satins with no other top object between them (running pieces and sparse
    zigzags there are travel and underlay). The merged column takes the
    second half's place, so the underlay sewn before either half is still
    sewn before it."""
    from shapely.ops import unary_union
    out = list(objs)
    tops = [i for i, o in enumerate(out)
            if o.kind in ("satin", "fill") and not _is_underlay_density(o)]
    for i, j in pairwise(tops):
        a, b = out[i], out[j]
        if a.kind == "merged" or not _halves(a, b):
            continue
        b.pairs = _join_halves(a, b)
        b.rows = a.rows + b.rows
        b.poly = unary_union([a.poly, b.poly])
        b.pts = a.pts + b.pts
        b.stitch_lengths = a.stitch_lengths + b.stitch_lengths
        b.spacing = _median([a.spacing, b.spacing])
        if a.split_mm or b.split_mm:
            b.split_mm = max(x for x in (a.split_mm, b.split_mm) if x)
        b.note = "two halves merged"
        a.kind = "merged"
    return [o for o in out if o.kind != "merged"]


def _split_underlay_tails(objs: list[Obj]) -> list[Obj]:
    """A running piece that walks up to a satin and then runs its underlay
    (the engine connects the previous element's end to the column's start
    and sews the underlay with no break) is one running piece in the file.
    Cut it where it enters the next top satin for good: the part inside
    becomes a piece of its own, which the underlay pass then gives to the
    satin. Only before a merged column (P8-10a): the merged column's
    underlay is sewn by the engine along its whole length, so a half's
    underlay left in a running piece is sewn twice."""
    from shapely.geometry import Point
    out: list[Obj] = []
    for i, o in enumerate(objs):
        nxt = next((x for x in objs[i + 1:] if x.kind in ("satin", "fill")
                    and not _is_underlay_density(x)), None)
        # P8-10a cut only before merged halves: elsewhere the cut moved
        # travel into underlay and ALEXANDER re-sewed more thread (1.129 ->
        # 1.144). Since P8-10b a tail becomes a column's underlay only when it
        # has the engine's underlay shape (fit_satin_underlay); otherwise it
        # stays a running element, so the cut is safe before every satin.
        if o.kind != "running" or o.keep or nxt is None or nxt.kind != "satin" \
                or len(o.pts) < 3 or _inside(o.pts, nxt.poly):
            out.append(o)
            continue
        area = nxt.poly.buffer(INSIDE_TOL_MM)
        k = len(o.pts) - 1
        while k > 0 and area.contains(Point(o.pts[k - 1])):
            k -= 1
        tail, head = o.pts[k:], o.pts[:k + 1]
        if k == 0 or len(tail) < 2 or _path_len(tail) < MIN_RUN_MM:
            out.append(o)
            continue
        out.append(Obj("running", head))
        t = Obj("running", tail, trim_after=o.trim_after, stop_after=o.stop_after)
        out.append(t)
    return out

# ---- short-stitch dents (P8-10a) --------------------------------------------
# Where rail points crowd (the inside of a tight curve), the engine insets
# every other one by short_stitch_inset (15 % of the row) along its row
# (lib/elements/satin_column.py inset_short_stitches_sawtooth /
# _get_offset_px: a point nearer than short_stitch_distance_mm to the last
# full one). Rails drawn through the needle points then carry those insets
# as a sawtooth. The engine adds them again when it sews, so they are
# dropped: a rail point is a dent when it sits inward of the line through
# its neighbours (toward the other rail) and its neighbours do not.

DENT_MIN_MM = 0.05
DENT_MIN_WIDTH = 0.06     # well under the 15 % default inset
DENT_MAX_WIDTH = 0.5      # _get_offset_px caps the inset at half the row
DENT_CROWD_MM = 1.0       # neighbours this close: points crowd, as inside a curve
DENT_ROW_SIN = 0.8        # the row meets the rail within ~37 deg of square
DENT_MIN_COUNT = 3        # one dent is a corner; the engine's come in series


def _inward(p, q0, q1, other) -> float:
    """How far p lies from the line q0-q1 toward `other` (negative: away)."""
    d = _sub(q1, q0)
    L = _len(d)
    if L < 1e-9:
        return 0.0
    t = _dot(_sub(p, q0), d) / (L * L)
    foot = (q0[0] + d[0] * t, q0[1] + d[1] * t)
    off = _sub(p, foot)
    dist = _len(off)
    return dist if _dot(off, _sub(other, foot)) > 0 else -dist


def _dent_run(pts, users, pairs, s, j0, j1) -> bool:
    """Points j0..j1 of rail s sit inward of the line from j0-1 to j1+1 the
    way the engine's inset puts them: deep enough to be one and no deeper
    than it can be, along their own rows, where the rail points crowd."""
    q0, q1 = pts[j0 - 1], pts[j1 + 1]
    span = _sub(q1, q0)
    if _len(span) > DENT_CROWD_MM * (j1 - j0 + 1) or _len(span) < 1e-9:
        return False
    for j in range(j0, j1 + 1):
        k = users[j][0]
        width = _len(_sub(pairs[k][0], pairs[k][1]))
        dev = _inward(pts[j], q0, q1, pairs[k][1 - s])
        if not max(DENT_MIN_MM, DENT_MIN_WIDTH * width) < dev <= DENT_MAX_WIDTH * width:
            return False
        # p - foot is square to the chord; the inset runs along the row, so
        # the row must cross the chord steeply
        row = _unit(_sub(pairs[k][1 - s], pairs[k][s]))
        if abs(_cross(_unit(span), row)) < DENT_ROW_SIN:
            return False
    return True


def _drop_short_stitch_dents(pairs: list) -> list:
    if len(pairs) < 5:
        return pairs
    drop: set[int] = set()
    for s in (0, 1):
        # distinct points of this rail (consecutive rows share one) and the
        # rungs that use each
        pts: list = []
        users: list[list[int]] = []
        for k, pr in enumerate(pairs):
            if pts and _len(_sub(pr[s], pts[-1])) < 1e-6:
                users[-1].append(k)
            else:
                pts.append(pr[s])
                users.append([k])
        n = len(pts)
        dents = [j for j in range(1, n - 1) if _dent_run(pts, users, pairs, s, j, j)]
        # a sawtooth: the engine insets every other point along a curve; one
        # dent alone is a corner
        if len(dents) < DENT_MIN_COUNT:
            continue
        # where two halves of a column were joined (or the stitch count's
        # parity flips) two insets can sit side by side
        marked = set(dents)
        for j in range(1, n - 2):
            if not marked & {j - 1, j, j + 1, j + 2} and _dent_run(pts, users, pairs, s, j, j + 1):
                marked.update((j, j + 1))
        for j in marked:
            drop.update(users[j])
    return [pr for k, pr in enumerate(pairs) if k not in drop] if drop else pairs


# ---- underlay recognition (P8-10b) ------------------------------------------
# What a satin sews before its top rows, as the engine sews it
# (lib/elements/satin_column.py _do_underlay_stitch_groups): center walk
# (do_center_walk: the centre line, down and back, center_walk_underlay_repeats
# times), then contour (do_contour_underlay: one rail inset by
# contour_underlay_inset_mm, a running stitch across, the other rail back),
# then zigzag underlay. A running piece inside the column is that column's
# underlay only when it has that shape. Anything else a file sews there was
# put there by its digitizer (a hand-drawn run, a junction patch): the engine
# would never sew it, so it stays an element of its own, in its place.

# A contour side follows its rail at one inset. The rails here are polylines
# through the top's needle points, which carry pull compensation and, on a
# curve, the engine's short-stitch insets; the underlay was planned on the
# source rails. So the inset measured along a side spreads: up to this, or a
# fifth of the column's width on a wide one.
UL_RAIL_SPREAD_MM = 0.3
UL_RAIL_SPREAD_FRACTION = 0.2
# Each contour side, and a center walk, runs most of the column's length:
# 60 %, or on a short column all but its ends (the engine insets the
# underlay at the ends too, and _shorten_contour_underlay_for_zigzag cuts it
# back to the first and last zigzag peaks), but never under a quarter.
UL_COVER = 0.6
UL_COVER_MIN = 0.25
# A center walk stays this close to the centre line (fraction of the width,
# with a floor for narrow columns).
UL_CENTRE_FRACTION = 0.2
UL_CENTRE_MIN_MM = 0.3


def _column_lines(pairs):
    from shapely.geometry import LineString
    A = LineString([p[0] for p in pairs])
    B = LineString([p[1] for p in pairs])
    C = LineString([((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pairs])
    width = _median([_len(_sub(a, b)) for a, b in pairs])
    return A, B, C, width


def _covers(line, pts, width) -> bool:
    """The points, projected on the centre line, run most of its length."""
    from shapely.geometry import Point
    L = line.length
    if L < 1e-9 or not pts:
        return False
    ds = [line.project(Point(p)) for p in pts]
    need = min(UL_COVER * L, max(L - 2 * width, UL_COVER_MIN * L))
    return max(ds) - min(ds) >= need


def _fit_contour(pts, A, B, C, width):
    """(inset_mm, stitch_mm) when pts are one rail then the other at a steady
    inset, each side running most of the column; else None."""
    from shapely.geometry import Point
    if len(pts) < 4:
        return None
    side = []
    dist = []
    for p in pts:
        q = Point(p)
        da, db = A.distance(q), B.distance(q)
        side.append(0 if da <= db else 1)
        dist.append(min(da, db))
    # one change of side (the running stitch across the column's end can
    # put a point or two on either side of the switch)
    changes = [i for i in range(1, len(side)) if side[i] != side[i - 1]]
    if not changes or changes[-1] - changes[0] > 3:
        return None
    k0, k1 = changes[0], changes[-1]
    first, second = pts[:k0], pts[k1:]
    d1, d2 = dist[:k0], dist[k1:]
    if len(first) < 2 or len(second) < 2:
        return None
    if not (_covers(C, first, width) and _covers(C, second, width)):
        return None
    for d in (d1, d2):
        inner = sorted(d)[1:-1] or d     # an end point may sit on the crossing
        spread = max(UL_RAIL_SPREAD_MM, UL_RAIL_SPREAD_FRACTION * width)
        if max(inner) - min(inner) > spread or _median(d) >= 0.45 * width:
            return None
    lens = [_len(_sub(b, a)) for a, b in pairwise(first + second)]
    return _median(d1 + d2), max(lens)


def _fit_center_walk(pts, C, width):
    """repeats when pts walk the centre line end to end (and back); else None."""
    from shapely.geometry import Point
    if len(pts) < 3:
        return None
    tol = max(UL_CENTRE_MIN_MM, UL_CENTRE_FRACTION * width)
    if any(C.distance(Point(p)) > tol for p in pts):
        return None
    if not _covers(C, pts, width):
        return None
    return max(1, round(_path_len(pts) / C.length))


def fit_satin_underlay(host: Obj, pts):
    """The engine underlay `pts` is, for satin `host`: (kind, start, params),
    `pts[start:]` being that underlay and `pts[:start]` something the file
    sewed before it; None when no tail of `pts` is an engine underlay."""
    pairs = host.pairs if host.pairs is not None else _row_pairs(host.rows)
    pairs = _drop_short_stitch_dents(pairs)
    if len(pairs) < 2:
        return None
    A, B, C, width = _column_lines(pairs)
    # the piece ends where the top rows start: on a rail, at the first row
    from shapely.geometry import Point
    while len(pts) > 4 and min(A.distance(Point(pts[-1])), B.distance(Point(pts[-1]))) < 0.15:
        pts = pts[:-1]
    for k in range(max(1, len(pts) - 3)):
        tail = pts[k:]
        if _path_len(tail) < UL_COVER_MIN * C.length:
            break
        c = _fit_contour(tail, A, B, C, width)
        if c is not None:
            return "contour", k, {"inset": c[0], "stitch": c[1]}
        w = _fit_center_walk(tail, C, width)
        if w is not None:
            return "center", k, {"repeats": w}
    return None


# P8-10c: a point this close to a rail is on it (the fit's own tolerance).
CONNECTOR_OFF_RAIL_MM = 0.15


def _drop_underlay_connector(host: Obj, end) -> bool:
    """The engine sews a satin's underlay, then running stitch from the
    underlay's last point to the top's first (lib/elements/satin_column.py
    to_stitch_groups -> connect_and_add -> add_running_stitches). Contour
    underlay ends on the second side at the column's start
    (do_contour_underlay), center walk on the centre line (do_center_walk), so
    that connector runs back across the column, against the first rung, and
    segment() reads it as the first row: the rails then start with a hook to
    the underlay's inset. When the host's first row starts at `end`, the last
    point of a run fitted as its underlay, and that point is off both rails
    of the rows after it, the row is the connector: drop it. True when
    dropped."""
    from shapely.geometry import Point
    rows = host.rows
    if host.pairs is not None or len(rows) < MIN_ROWS + 1:
        return False
    if _len(_sub(rows[0].a, end)) > 1e-6:
        return False
    A, B, _C, _w = _column_lines(_row_pairs(rows[1:]))
    q = Point(end)
    if min(A.distance(q), B.distance(q)) < CONNECTOR_OFF_RAIL_MM:
        return False
    cut = rows[1].i0 - rows[0].i0
    host.rows = rows[1:]
    host.pts = host.pts[cut:]
    host.stitch_lengths = host.stitch_lengths[cut:]
    host.poly = _swept(host.rows)
    host.spacing = _satin_spacing(host.rows)
    return True


FIT_PAST_HOOK = True


def _fit_past_connector(host: Obj, pts):
    """P8-10e: fit_satin_underlay measures the run against the host's rails,
    and while the connector from the underlay's end to the top's start
    (connect_and_add, see _drop_underlay_connector) is still the host's first
    row, rail A starts with a hook to the underlay's inset: the contour no
    longer lies along it and the fit fails, so the connector is never
    dropped. Fit again against the rows after a first row that starts at the
    run's last point; keep the fit only if that row is then dropped as the
    connector (off both rails of the rows after it)."""
    import copy
    rows = host.rows
    if host.pairs is not None or len(rows) < MIN_ROWS + 1 or not pts \
            or _len(_sub(rows[0].a, pts[-1])) > 1e-6:
        return None
    probe = copy.copy(host)
    probe.rows = rows[1:]
    fit = fit_satin_underlay(probe, pts)
    if fit is None or not _drop_underlay_connector(host, pts[-1]):
        return None
    return fit


def _covered_satins(seq: list[Obj]) -> list[Obj]:
    """A satin-like zigzag the file sews under later top stitching cannot be a
    top: nothing of it shows. It is a digitizer's underlay patch (Barstitch's
    junction zigzags are running-stitch elements drawn as a zigzag), and as a
    satin column it re-sews as a twisted column with rails from a hook. Keep
    it as running stitch through its needle points, where the file sewed it."""
    from shapely.ops import unary_union
    tops = [i for i, o in enumerate(seq) if o.kind in ("satin", "fill")
            and not _is_underlay_density(o)]
    for n, i in enumerate(tops):
        o = seq[i]
        later = [seq[t].poly for t in tops[n + 1:]]
        if o.kind != "satin" or not later:
            continue
        if _inside(o.pts, unary_union(later)):
            o.kind = "running"
            o.keep = True
            o.note = "underlay run (covered zigzag)"
    return seq


def recognize_block(runs_mm: list[list], flags: list[tuple[bool, bool]]) -> list[Obj]:
    """All objects of one colour block, in sewing order."""
    from shapely.geometry import LineString
    seq: list[Obj] = []
    for run, (trim, stop) in zip(runs_mm, flags):
        objs = classify_run(run)
        if objs:
            objs[-1].trim_after = trim
            objs[-1].stop_after = stop
        seq.extend(objs)

    seq = _merge_fills(seq)
    # before the halves: a covered patch next to a column is not its half
    seq = _covered_satins(seq)
    if MERGE_SATIN_HALVES:
        seq = _merge_satin_halves(seq)
    seq = _split_underlay_tails(seq)

    # underlay and travel: running pieces and sparse zigzags sewn inside the
    # top stitching. The host is the next top object that contains the piece,
    # else the area of the later tops together (an underlay spanning a fill
    # the engine then sewed in sections), else the earlier ones (travel
    # after). Running inside any recognized area of the block is travel too.
    from shapely.ops import unary_union
    tops = [i for i, o in enumerate(seq) if o.kind in ("satin", "fill")
            and not _is_underlay_density(o)]
    for i, o in enumerate(seq):
        if o.kind in ("satin", "fill") and not _is_underlay_density(o):
            continue
        if o.kind not in ("running", "satin", "fill") or o.keep:
            continue
        host = _find_host(seq, o, [t for t in tops if t > i])
        after = host is not None
        if host is None:
            host = _find_host(seq, o, [t for t in reversed(tops) if t < i])
        if host is None:
            if o.kind == "running" and tops and _inside(
                    o.pts, unary_union([seq[t].poly for t in tops]), *LOOSE):
                o.kind = "drop"
                o.note = "travel"
            continue
        h = seq[host]
        if o.kind == "running" and h.kind == "satin" and after \
                and h.note != "two halves merged":
            # P8-10b: the engine's own underlay only if it has its shape
            fit = fit_satin_underlay(h, o.pts)
            if fit is None and FIT_PAST_HOOK:
                fit = _fit_past_connector(h, o.pts)
            if fit is None:
                o.keep = True
                o.note = "underlay run"
                continue
            kind, k, params = fit
            _drop_underlay_connector(h, o.pts[-1])
            h.ul_model.append((kind, params))
            if k > 0:
                # what the file sewed before the underlay stays (a hand run)
                o.pts = o.pts[:k + 1]
                o.keep = True
                o.note = "underlay run"
                continue
            o.kind = "drop"
            o.note = f"{kind} underlay of satin"
        elif o.kind == "running":
            if h.kind == "satin" and after:
                h.underlay = getattr(h, "underlay", []) + [("run", o)]
            o.kind = "drop"
            o.note = f"{'underlay' if after else 'travel'} of {h.kind}"
        elif after:    # sparse zigzag / sparse tatami before its top: underlay rows
            h.underlay = getattr(h, "underlay", []) + [("zigzag", o)]
            o.kind = "drop"
            o.note = f"underlay of {h.kind}"

    if TRIM_PIECES:
        for o in seq:
            if o.kind == "satin" and o.rows and not o.ul_model and o.pairs is None:
                r = _trim_extra_pieces(o.rows)
                if len(r) < len(o.rows):
                    cut = r[0].i0 - o.rows[0].i0
                    o.rows = r
                    o.pts = o.pts[cut:]
                    o.stitch_lengths = o.stitch_lengths[cut:]
                    o.poly = _swept(r)
                    o.spacing = _satin_spacing(r)
                    o.note = (o.note + " first row trimmed").strip()

    # what is left: small running pieces are ties/stubs; the rest is running
    for o in seq:
        if o.kind == "running":
            L = _path_len(o.pts)
            ext = LineString(o.pts).length if len(o.pts) > 1 else 0
            box = (max(p[0] for p in o.pts) - min(p[0] for p in o.pts),
                   max(p[1] for p in o.pts) - min(p[1] for p in o.pts))
            if L < MIN_RUN_MM or max(box) < 1.0 or ext == 0:
                o.kind = "drop"
                o.note = "tie / stub"
    # keep trim/stop on a surviving object
    for i, o in enumerate(seq):
        if o.kind == "drop" and (o.trim_after or o.stop_after):
            for prev in reversed(seq[:i]):
                if prev.kind != "drop":
                    prev.trim_after |= o.trim_after
                    prev.stop_after |= o.stop_after
                    break
    return seq


def _find_host(seq, o, cands) -> int | None:
    """First candidate top whose area holds the piece; else, if the
    candidates' areas together hold it, the one it overlaps most."""
    from shapely.geometry import LineString
    from shapely.ops import unary_union
    if not cands:
        return None
    for t in cands:
        if _inside(o.pts, seq[t].poly):
            return t
    if _inside(o.pts, unary_union([seq[t].poly for t in cands]), *LOOSE):
        g = LineString(o.pts) if len(o.pts) > 1 else None
        if g is None:
            return None
        return max(cands, key=lambda t: g.intersection(seq[t].poly.buffer(INSIDE_TOL_MM)).length)
    return None


def _is_underlay_density(o: Obj) -> bool:
    if o.kind == "satin":
        return o.spacing > UNDERLAY_SPACING_MM
    if o.kind == "fill":
        return o.spacing > UNDERLAY_SPACING_MM / 2
    return False


# ---------------------------------------------------------------------------
# 4. parameters and SVG
# ---------------------------------------------------------------------------

def satin_attrs(o: Obj) -> tuple[str, dict]:
    pairs = o.pairs if o.pairs is not None else _row_pairs(o.rows)
    pairs = _keep_rungs(_drop_short_stitch_dents(pairs), RAIL_TOL_MM)
    A = [p[0] for p in pairs]
    B = [p[1] for p in pairs]
    d = _d_px(A) + " " + _d_px(B)
    # lib/elements/satin_column.py: satin_column (node_to_elements dispatch),
    # zigzag_spacing_mm (peak-to-peak), pull_compensation_mm, *_underlay.
    attrs = {
        "satin_column": "True",
        "zigzag_spacing_mm": _fmt(max(_round(o.spacing, 0.01), 0.1)),
        # the rails are the needle points the file sewed: compensation is in
        # them already
        "pull_compensation_mm": "0",
        "contour_underlay": "False",
        "center_walk_underlay": "False",
        "zigzag_underlay": "False",
    }
    if getattr(o, "split_mm", None):
        attrs["max_stitch_length_mm"] = _fmt(o.split_mm)
    for kind, u in getattr(o, "underlay", []):
        if kind == "zigzag":
            attrs["zigzag_underlay"] = "True"
            attrs["zigzag_underlay_spacing_mm"] = _fmt(_round(u.spacing, 0.1))
            if getattr(u, "split_mm", None):
                attrs["zigzag_underlay_max_stitch_length_mm"] = _fmt(u.split_mm)
        else:
            # center walk runs down the middle; contour underlay follows the rails
            centre = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pairs]
            from shapely.geometry import LineString, Point
            cl = LineString(centre) if len(centre) > 1 else None
            half_w = _median([_len(_sub(a, b)) for a, b in pairs]) / 2
            if cl is not None and _median([cl.distance(Point(p)) for p in u.pts]) < 0.35 * half_w:
                attrs["center_walk_underlay"] = "True"
            else:
                attrs["contour_underlay"] = "True"
    for kind, prm in o.ul_model:
        # P8-10b, fit_satin_underlay. lib/elements/satin_column.py:
        # contour_underlay_inset_mm (each side, from the rails; the rails here
        # are the needle points, so the inset measured from them is the one
        # that puts the underlay where the file had it),
        # contour_underlay_stitch_length_mm, center_walk_underlay_repeats.
        if kind == "contour":
            attrs["contour_underlay"] = "True"
            attrs["contour_underlay_inset_mm"] = _fmt(_round(prm["inset"], 0.05))
            # the longest stitch, less one DST step (0.1 mm: a 3 mm stitch
            # reads back as up to 3.1), rounded up to 0.1 mm -- even_running_
            # stitch then cuts each side into as many stitches as the file
            attrs["contour_underlay_stitch_length_mm"] = _fmt(
                max(0.1, math.ceil((prm["stitch"] - 0.1) * 10 - 1e-6) / 10))
        elif kind == "center":
            attrs["center_walk_underlay"] = "True"
            attrs["center_walk_underlay_repeats"] = str(prm["repeats"])
    if o.note != "two halves merged":
        # The file sewed this column from one end to the other. With the
        # engine's defaults (satin_column.py start_at_nearest_point /
        # end_at_nearest_point, both True) it would cut the column at the
        # point nearest its neighbours and stitch a travel run inside it
        # (to_stitch_groups, _split_top_layer): thread the file never sewed.
        attrs["start_at_nearest_point"] = "False"
        attrs["end_at_nearest_point"] = "False"
    # widths = needle-point distance; the satin is as wide as its rows
    return d, attrs


def fill_attrs(o: Obj) -> tuple[str, dict]:
    from shapely.geometry import Polygon
    rs = o.spacing
    # the rows' end points are on the outline, the first and last rows sit half
    # a row inside it: grow by half a row spacing across the rows
    poly = o.poly.buffer(rs / 2, join_style=2, mitre_limit=2.0).simplify(0.05)
    geoms = [poly] if isinstance(poly, Polygon) else list(getattr(poly, "geoms", []))
    parts = []
    for g in geoms:
        if g.is_empty:
            continue
        parts.append(_d_px(list(g.exterior.coords)[:-1], closed=True))
        for hole in g.interiors:
            parts.append(_d_px(list(hole.coords)[:-1], closed=True))
    d = " ".join(parts)
    row_lens = [x for x in o.stitch_lengths if x > 2 * rs + 0.2]
    msl = sorted(row_lens)[int(0.95 * (len(row_lens) - 1))] if row_lens else 3.0
    # lib/elements/fill_stitch.py: fill_method (dispatch), angle (deg),
    # row_spacing_mm, max_stitch_length_mm, fill_underlay*.
    attrs = {
        "fill_method": "tatami_fill",
        "angle": _fmt(round(o.angle, 1)),
        "row_spacing_mm": _fmt(_round(rs, 0.01)),
        "max_stitch_length_mm": _fmt(_round(msl, 0.1)),
        "fill_underlay": "False",
    }
    layers = [u for kind, u in getattr(o, "underlay", []) if kind == "zigzag"]
    if layers:
        # one layer per sparse pass, in sewing order; fill_stitch.py
        # fill_underlay_angle reads "a list for multiple layers separated by
        # a space"; fill_underlay_row_spacing_mm is one value for all layers
        attrs["fill_underlay"] = "True"
        attrs["fill_underlay_angle"] = " ".join(_fmt(round(getattr(u, "angle", 0.0), 1))
                                                for u in layers)
        attrs["fill_underlay_row_spacing_mm"] = _fmt(_round(_median([u.spacing for u in layers]), 0.05))
    return d, attrs


def running_attrs(o: Obj) -> tuple[str, dict]:
    pts, bean = _bean_repeats(o.pts)
    lens = [_len(_sub(pts[i + 1], pts[i])) for i in range(len(pts) - 1)]
    sl = _median([x for x in lens if x > 0.3]) or 2.5
    pts = _simplify(pts, RUN_SIMPLIFY_MM)
    # lib/elements/stroke.py: stroke_method running_stitch (default),
    # running_stitch_length_mm, bean_stitch_repeats.
    attrs = {"running_stitch_length_mm": _fmt(_round(sl, 0.1))}
    if bean:
        attrs["bean_stitch_repeats"] = str(bean)
    return _d_px(pts), attrs


def build_svg(blocks_objs: list[tuple[str, list[Obj]]], size: dict, source_name: str):
    """A px-unit document: one layer per colour block, objects in sewing order."""
    from cli_anything_inkstitch.svg.attrs import NSMAP
    root = etree.Element(f"{{{SVG_NS}}}svg", nsmap=NSMAP)
    for k in ("width", "height", "viewBox"):
        if size.get(k):
            root.set(k, size[k])
    md = etree.SubElement(root, f"{{{SVG_NS}}}metadata")
    # lib/metadata.py InkStitchMetadata reads inkstitch:<name> children of
    # <metadata>; version 4 = lib/update.py INKSTITCH_SVG_VERSION (no upgrade)
    etree.SubElement(md, qname("inkstitch_svg_version")).text = "4"
    stats = {"satin": 0, "fill": 0, "running": 0, "manual": 0, "dropped": 0}
    n = 0
    for bi, (color, objs) in enumerate(blocks_objs):
        layer = etree.SubElement(root, f"{{{SVG_NS}}}g", {
            "id": f"block_{bi + 1}",
            qname("label", INKSCAPE_NS): f"{source_name} colour {bi + 1}",
            qname("groupmode", INKSCAPE_NS): "layer",
        })
        for o in objs:
            if o.kind == "drop":
                stats["dropped"] += 1
                continue
            n += 1
            if o.kind == "satin":
                d, attrs = satin_attrs(o)
                kind = "satin_column"
                style = f"fill:none;stroke:{color};stroke-width:0.4"
            elif o.kind == "fill":
                d, attrs = fill_attrs(o)
                kind = "auto_fill"
                style = f"fill:{color};fill-rule:evenodd;stroke:none"
            elif o.kind == "running":
                d, attrs = running_attrs(o)
                kind = "running_stitch"
                style = f"fill:none;stroke:{color};stroke-width:0.4"
            else:
                d = _d_px(o.pts)
                # the engine's own encoding (rendering.py color_block_to_paths)
                attrs = {"stroke_method": "manual_stitch"}
                kind = "manual_stitch"
                style = f"fill:none;stroke:{color};stroke-width:0.4"
            # lib/elements/element.py trim_after / stop_after params
            if o.trim_after:
                attrs["trim_after"] = "True"
            if o.stop_after:
                attrs["stop_after"] = "True"
            check_param_names(kind, attrs)
            stats[o.kind] += 1
            el = etree.SubElement(layer, f"{{{SVG_NS}}}path", {
                "id": f"{o.kind}_{n}", "d": d, "style": style})
            for k, v in attrs.items():
                el.set(qname(k), v)
    return etree.ElementTree(root), stats


def recognize(blocks: list[Block], *, exact: bool = False):
    out = []
    for b in blocks:
        runs = [[_mm(p) for p in r.points] for r in b.runs]
        flags = [(r.trim_after, r.stop_after) for r in b.runs]
        if exact:
            objs = [Obj("manual", run, trim_after=t, stop_after=s)
                    for run, (t, s) in zip(runs, flags)]
        else:
            objs = recognize_block(runs, flags)
        out.append((b.color, objs))
    return out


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
    import pyembroidery as pe

    from cli_anything_inkstitch.embroidery.needle_path import read_pattern
    try:
        pattern = read_pattern(path)
    except Exception:  # noqa: BLE001
        return None
    if pattern is None or not pattern.threadlist:
        return None
    colors: list[str] = []
    for stitches, thread in pattern.get_as_colorblocks():
        cur = 0
        for _x, _y, cmd in stitches:
            c = cmd & pe.COMMAND_MASK
            if c == pe.STITCH:
                cur += 1
            elif c == pe.STOP and cur:
                colors.append(thread.hex_color())
                cur = 0
        if cur:
            colors.append(thread.hex_color())
    return colors if len(colors) == n_blocks else None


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
