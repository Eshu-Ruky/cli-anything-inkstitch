"""Engraving-style photo stitch (P9-2m): one thread in parallel rows.

Where photo stitch (P8-8) cuts a photo into flat regions of tatami at a
few coverage levels, an engraving keeps every row of the picture and
changes *how the row is sewn* along its length, so tone varies
continuously:

* dark: the row is a satin whose swing widens until it meets the next
  row (solid thread);
* lighter: the satin narrows; below ``min_swing_mm`` a satin cannot get
  narrower and still read as one, so it opens into a zigzag of that
  swing, its stitches further and further apart;
* lightest: a running stitch along the row.

All rows are one line of sewing, joined along the picture's edge
(boustrophedon): no jumps, no trims.  Seen from a little way off it reads
as an engraving.  The idea is zigzag's "Flash" (simpsoka/zigzag
``src/photo.rs``, Apache-2.0; see THIRD_PARTY_NOTICES); the code and the
tone model here are our own, the model calibrated on the engine's plan
(``docs/evidence/P9-2m/calibrate.py``).

Tone model.  A row band ``p`` mm wide (the row pitch) is covered by the
fraction ``c`` its thread hides; thread and fabric mix in linear light as
in photo_stitch (``fabric * (1 - c) + thread * c``).  ``c`` of a row sewn
with a given swing and stitch step is computed from the geometry itself
(``band_coverage``: every stitch a line the engine's render thread wide,
THREAD_WIDTH_MM, 0.37 mm, round joins) and inverted by table:

* satin (step ``close``): from ``min_swing_mm`` up to solid; roughly
  ``(s + t) / p``;
* open zigzag (swing ``min_swing_mm``, step growing): roughly
  ``t * hypot(a, m) / (a * p)``, less where strokes overlap at the turns
  (the closed form overstated a 1 mm pitch by up to 0.07);
* running stitch: ``t / p``, the lightest the row can be, once a zigzag
  stitch would pass ``run_mm``.

The photo's own light..dark range is stretched onto that reachable range
(in linear light, so the picture's tone *relationships* are kept), then
each stitch is placed where the photo asks for it.

Engine contract (CLAUDE.md rule 1).  Each piece of rows (the whole
picture, by default; P9-2m-a: a row with --join trim, a piece of subject
with the background bare) is ONE stroke element sewn as a manual stitch --
every node a needle point:

* ``inkstitch:stroke_method="manual_stitch"`` ->
  ``lib/elements/stroke.py Stroke.stroke_method``
  (``get_param('stroke_method', 'running_stitch')``, a combo whose stored
  value is the option id, ParamOption("manual_stitch")); in
  ``Stroke.to_stitch_groups`` a manual stitch's ``path`` (``self.paths``:
  the flattened ``d``, straight segments kept node for node) becomes the
  StitchGroup's stitches unchanged;
* ``inkstitch:force_lock_stitches="true"`` -> ``lib/elements/element.py
  force_lock_stitches`` (``get_boolean_param``): "manual stitch disables
  lock stitches unless they force them" (``Stroke.to_stitch_groups``), and
  a single unbroken line still needs its tie-in and tie-off;
* the thread colour is the path's ``stroke`` style, ``fill:none`` (a
  filled path would be a FillStitch: ``lib/elements/utils.py
  node_to_elements``).

Pieces are trimmed apart by the engine's own Jump to Trim
(``lib/extensions/jump_to_trim.py``, run by ``photo engrave`` as photo
stitch runs it).

``max_stitch_length_mm`` (``Stroke.max_stitch_length``, manual stitch
only) is left unset: every stitch this module writes is already about
``run_mm`` (+ MIN_STITCH_MM where a sliver was merged) or a satin swing,
at most the row pitch, long.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass, field

from lxml import etree

from cli_anything_inkstitch.embroidery.coverage import THREAD_WIDTH_MM
from cli_anything_inkstitch.svg.document import stamp_current_version
from cli_anything_inkstitch.trace.lineart import INKSTITCH_NS, PX_PER_MM, SVG_NS
from cli_anything_inkstitch.trace.photo_stitch import (
    INKSCAPE_NS,
    _to_linear,
    _to_srgb8,
    hex_of,
    luminance,
    parse_hex,
)

DEFAULT_PITCH_MM = 1.6     # row to row
DEFAULT_ANGLE = 0.0        # degrees CCW, 0 = rows across
# A satin's stitch-to-stitch step along the row: half the engine's satin
# zigzag_spacing_mm default 0.4 (peak-to-peak, a zig and a zag:
# lib/elements/satin_column.py zigzag_spacing, get_float_param(...0.4)).
SATIN_STEP_MM = 0.2
# Narrowest satin; below it the row opens into a zigzag this wide.  A
# swing under ~two thread widths is a thick running stitch, not a column.
MIN_SWING_MM = 0.5
# Running stitch / edge link length: the travel length Ruky set for every
# fabric after the P9-1 demo review (embroidery/fabric.py TRAVEL_MM).
RUN_MM = 2.0
# Satin pull compensation: a satin sews narrower than its swing.  Added to
# the whole swing (half each side; the engine's pull_compensation_mm is
# "each side").  0.15 mm is Wilcom's figure for a 2 mm column, the narrowest
# it gives (embroidery/resize.py, the comment above PILE_NARROW_COMP_MM);
# these columns are 0.5-1.6 mm.  A starting number for a sew-out, not a
# measurement.  Applied to satins after the tone model: the model is the
# sewn width, the plan shows the needle's, so a --check render reads darker
# by it (camera 80 mm: 0.4 Delta-E against the prediction at 0, 7.6 at 0.15).
PULL_COMP_MM = 0.15
BLUR_MM = 0.5
WORK_MM = 0.25
# Stretch the photo's tone between these percentiles of its luminance:
# a few specular pixels should not decide what "white" is.
STRETCH_PCT = (1.0, 99.0)
MIN_ROW_MM = 1.0           # rows shorter than this (corners) are skipped
PITCH_RANGE_MM = (0.8, 4.0)
MIN_STITCH_MM = 0.15       # nothing shorter (the engine drops < min_stitch_len)


@dataclass
class EngraveResult:
    size: tuple                     # working raster (w, h) px
    mm_per_px: float
    fabric: tuple
    thread: tuple
    pitch_mm: float
    angle: float
    pieces_mm: list                 # lines of needle points, sewing order, mm
    rows: int = 0
    coverage: object = None         # numpy (h, w): the target coverage per px
    source: object = None           # PIL RGB working raster
    predicted: object = None        # PIL RGB: thread mixed over fabric at coverage
    lengths_mm: dict = field(default_factory=dict)   # row length per mode
    mask: object = None             # numpy bool (h, w): the subject, or None
    join: str = "frame"
    background: str = "none"        # none | alpha | surround

    @property
    def points_mm(self) -> list:
        return [p for piece in self.pieces_mm for p in piece]


def row_coverage_bounds(pitch_mm: float, thread_mm: float = THREAD_WIDTH_MM, *,
                        min_swing_mm: float = MIN_SWING_MM,
                        satin_step_mm: float = SATIN_STEP_MM,
                        run_mm: float = RUN_MM) -> tuple:
    """(lightest, darkest) coverage a row at this pitch can sew: a running
    stitch, and the widest satin."""
    satin, _zig = _table(round(pitch_mm, 4), round(min_swing_mm, 4),
                         round(satin_step_mm, 4), round(run_mm, 4), round(thread_mm, 4))
    return min(1.0, thread_mm / pitch_mm), satin[-1][0]


def band_coverage(swing: float, step: float, pitch_mm: float,
                  thread_mm: float = THREAD_WIDTH_MM) -> float:
    """Share of a row's band (pitch_mm wide) that a zigzag of this swing and
    stitch step hides, as the plan render draws it: each stitch a line
    thread_mm wide with round joins (photo_stitch.render_plan,
    embroidery/coverage.py).  Exact geometry (shapely), measured over whole
    periods in the middle of a long row; swing 0 is a running stitch."""
    from shapely.geometry import LineString, box
    period = 2 * step
    n = max(8, int(math.ceil(6 / period)) * 2)
    pts = [(i * step, (swing / 2) * (1 if i % 2 else -1)) for i in range(n + 1)]
    if swing <= 0:
        pts = [(0.0, 0.0), (n * step, 0.0)]
    thread = LineString(pts).buffer(thread_mm / 2, quad_segs=8)
    mid = n * step / 2
    k = max(1, int(2 / period))
    win = box(mid - k * period, -pitch_mm / 2, mid + k * period, pitch_mm / 2)
    return thread.intersection(win).area / win.area


@functools.lru_cache(maxsize=64)
def _table(pitch_mm: float, min_swing_mm: float, satin_step_mm: float, run_mm: float,
           thread_mm: float):
    """Coverage of every satin swing and open-zigzag step this pitch can
    sew -> (satin [(cov, swing)] rising, zigzag [(cov, step)] rising)."""
    # up to a swing of the whole pitch: a satin's turns leave gaps at its
    # edges, so at swing p - t it hides only ~0.9 (1 mm pitch)
    top = max(min_swing_mm, pitch_mm)
    satin = []
    for i in range(25):
        sw = min_swing_mm + (top - min_swing_mm) * i / 24
        satin.append((band_coverage(sw, satin_step_mm, pitch_mm, thread_mm), sw))
    a_max = math.sqrt(max(run_mm ** 2 - min_swing_mm ** 2, 1e-6))
    zig = []
    for i in range(25):
        a = satin_step_mm * (a_max / satin_step_mm) ** (i / 24)
        zig.append((band_coverage(min_swing_mm, a, pitch_mm, thread_mm), a))
    zig.sort()
    return tuple(satin), tuple(zig)


def _interp(table, c):
    for (c0, v0), (c1, v1) in zip(table, table[1:]):
        if c0 <= c <= c1:
            return v0 if c1 - c0 < 1e-12 else v0 + (c - c0) / (c1 - c0) * (v1 - v0)
    return table[-1][1] if c > table[-1][0] else table[0][1]


def stitch_for(c: float, pitch_mm: float, *, min_swing_mm: float = MIN_SWING_MM,
               satin_step_mm: float = SATIN_STEP_MM, run_mm: float = RUN_MM,
               thread_mm: float = THREAD_WIDTH_MM) -> tuple:
    """How a row is sewn where it should cover ``c`` of its band:
    (mode, swing mm, step mm along the row).  Inverts band_coverage over
    the satin swings, then the open-zigzag steps (module docstring)."""
    satin, zig = _table(round(pitch_mm, 4), round(min_swing_mm, 4),
                        round(satin_step_mm, 4), round(run_mm, 4), round(thread_mm, 4))
    if c >= satin[0][0]:
        return "satin", _interp(satin, min(c, satin[-1][0])), satin_step_mm
    if c > zig[0][0]:
        return "zigzag", min_swing_mm, max(_interp(zig, c), satin_step_mm)
    return "run", 0.0, run_mm


def coverage_of(mode: str, swing: float, step: float, pitch_mm: float,
                thread_mm: float = THREAD_WIDTH_MM) -> float:
    """The model's coverage of a row sewn so (inverse of stitch_for)."""
    if mode == "run":
        return min(1.0, thread_mm / pitch_mm)
    return band_coverage(swing, step, pitch_mm, thread_mm)


def tone_to_coverage(lum_lin, fabric, thread, pitch_mm: float, gamma: float = 1.0,
                     stretch=STRETCH_PCT, thread_mm: float = THREAD_WIDTH_MM, mask=None):
    """Per-pixel coverage from the photo's linear luminance.

    The photo's light..dark (its STRETCH_PCT percentiles) is mapped,
    linearly in light, onto what the rows can show: from all-lightest
    rows to solid thread.  On a dark fabric with a light thread the
    photo's light is the thread, so the same map runs the other way.
    gamma > 1 sews mid-tones heavier, < 1 lighter.  With a mask the
    percentiles are the subject's own (a white backdrop would otherwise
    set the photo's "white").
    """
    import numpy as np
    yf, yt = luminance(fabric), luminance(thread)
    if abs(yf - yt) < 0.02:
        raise ValueError("thread and fabric are the same tone: nothing would show")
    vals = lum_lin[mask] if mask is not None and mask.any() else lum_lin
    lo, hi = np.percentile(vals, stretch)
    if hi - lo < 0.02:
        # a flat picture has no range to stretch: take its tone as it is
        lo, hi = 0.0, 1.0
    n = np.clip((lum_lin - lo) / (hi - lo), 0.0, 1.0)  # 0 dark .. 1 light
    cmin, cmax = row_coverage_bounds(pitch_mm, thread_mm)
    y_light, y_dark = (yf + cmin * (yt - yf), yf + cmax * (yt - yf))
    if yt > yf:                                   # light thread on dark fabric
        y_light, y_dark = y_dark, y_light
    target = y_dark + n * (y_light - y_dark)
    c = (yf - target) / (yf - yt)
    if gamma != 1.0:
        u = (c - cmin) / (cmax - cmin)
        c = cmin + (cmax - cmin) * (1 - (1 - np.clip(u, 0, 1)) ** gamma)
    return np.clip(c, cmin, cmax)


def _sampler(arr, mm_per_px: float):
    """Bilinear sample of a 2-D array at (x, y) mm."""
    h, w = arr.shape

    def at(x, y):
        fx = min(max(x / mm_per_px - 0.5, 0.0), w - 1.0)
        fy = min(max(y / mm_per_px - 0.5, 0.0), h - 1.0)
        x0, y0 = int(fx), int(fy)
        x1, y1 = min(x0 + 1, w - 1), min(y0 + 1, h - 1)
        dx, dy = fx - x0, fy - y0
        return ((arr[y0, x0] * (1 - dx) + arr[y0, x1] * dx) * (1 - dy)
                + (arr[y1, x0] * (1 - dx) + arr[y1, x1] * dx) * dy)
    return at


def _rows(W: float, H: float, pitch: float, angle: float):
    """Row lines inside the W x H mm frame: [(v, u0, u1)], with
    d = along, n = across (SVG y down; angle CCW as seen)."""
    th = math.radians(angle)
    d = (math.cos(th), -math.sin(th))
    n = (math.sin(th), math.cos(th))
    corners = [(0, 0), (W, 0), (0, H), (W, H)]
    vs = [x * n[0] + y * n[1] for x, y in corners]
    v0, v1 = min(vs), max(vs)
    count = max(1, int((v1 - v0) / pitch))
    first = v0 + ((v1 - v0) - count * pitch) / 2 + pitch / 2
    lines = []
    for k in range(count):
        v = first + k * pitch
        lo, hi = -math.inf, math.inf
        inside = True
        for base, di, most in ((v * n[0], d[0], W), (v * n[1], d[1], H)):
            if abs(di) < 1e-9:
                inside &= 0 <= base <= most
            else:
                a, b = (0 - base) / di, (most - base) / di
                lo, hi = max(lo, min(a, b)), min(hi, max(a, b))
        if inside and hi - lo >= MIN_ROW_MM:
            lines.append((v, lo, hi))
    return lines, d, n


def _perimeter_pos(p, W, H):
    """Distance along the frame's edge, clockwise from (0, 0)."""
    x, y = p
    e = 1e-6
    if y <= e:
        return x
    if x >= W - e:
        return W + y
    if y >= H - e:
        return W + H + (W - x)
    return 2 * W + H + (H - y)


def _edge_walk(a, b, W, H):
    """Corner points passed going the short way round the frame a -> b."""
    per = 2 * (W + H)
    pa, pb = _perimeter_pos(a, W, H), _perimeter_pos(b, W, H)
    fwd = (pb - pa) % per
    corners = [(0.0, (0.0, 0.0)), (W, (W, 0.0)), (W + H, (W, H)), (2 * W + H, (0.0, H))]
    out = []
    if fwd <= per - fwd:
        for pos, c in sorted(corners, key=lambda pc: (pc[0] - pa) % per):
            if 1e-6 < (pos - pa) % per < fwd - 1e-6:
                out.append(c)
    else:
        back = per - fwd
        for pos, c in sorted(corners, key=lambda pc: (pa - pc[0]) % per):
            if 1e-6 < (pa - pos) % per < back - 1e-6:
                out.append(c)
    return out


def _run_to(out, b, run_mm):
    """Running stitches from out[-1] to b, none longer than run_mm."""
    a = out[-1]
    dist = math.hypot(b[0] - a[0], b[1] - a[1])
    if dist < 1e-9:
        return
    k = max(1, math.ceil(dist / run_mm - 1e-9))
    for i in range(1, k + 1):
        out.append((a[0] + (b[0] - a[0]) * i / k, a[1] + (b[1] - a[1]) * i / k))


GAP_MM = 1.5      # a row runs on over a gap in the subject shorter than this
BIT_MM = 1.5      # a bit of subject shorter than this on a row is not sewn
PIECE_MM = 8.0    # a piece with less row than this in all is not sewn
JOINS = ("frame", "trim")


def _row_segments(lines, d, n, mask, work_mm):
    """Per row, the (u0, u1) runs inside the subject (mask True), gaps
    under GAP_MM bridged, bits under BIT_MM dropped.  No mask: the row."""
    if mask is None:
        return [[(u0, u1)] for _v, u0, u1 in lines]
    h, w = mask.shape
    fine = 0.1
    out = []
    for v, u0, u1 in lines:
        runs, cur = [], None
        steps = max(1, int((u1 - u0) / fine))
        for i in range(steps + 1):
            u = u0 + (u1 - u0) * i / steps
            x, y = v * n[0] + u * d[0], v * n[1] + u * d[1]
            px = min(max(int(x / work_mm), 0), w - 1)
            py = min(max(int(y / work_mm), 0), h - 1)
            if mask[py, px]:
                cur = [u, u] if cur is None else [cur[0], u]
            elif cur is not None:
                runs.append(cur)
                cur = None
        if cur is not None:
            runs.append(cur)
        merged = []
        for r in runs:
            if merged and r[0] - merged[-1][1] < GAP_MM:
                merged[-1][1] = r[1]
            else:
                merged.append(list(r))
        out.append([(a, b) for a, b in merged if b - a >= BIT_MM])
    return out


def sew_pieces(cov, work_mm: float, W: float, H: float, pitch_mm: float, angle: float, *,
               mask=None, join: str = "frame",
               min_swing_mm: float = MIN_SWING_MM, satin_step_mm: float = SATIN_STEP_MM,
               run_mm: float = RUN_MM, pull_comp_mm: float = PULL_COMP_MM):
    """Coverage map (numpy, work_mm per px) -> (pieces, rows, row length mm
    per mode).  A piece is one line of needle points (mm): sewn without a
    break, its pieces joined by the engine's jump (and trim).

    join "frame" (no mask): every row, alternating, joined along the
    frame's edge: one piece, no trims; the joins show as a running-stitch
    border.  join "trim": each row its own piece, all sewn the same way
    (so each move to the next row is a jump the engine trims), no border,
    a trim and a tie-in/off per row.  With a mask (True = subject): rows only where the
    subject is; a row's next piece of subject is the next row's run that
    overlaps it, reached along a row's own line (back over the stitches
    just sewn, or ahead under the ones about to be), so no thread crosses
    bare fabric; a run with no such neighbour starts a new piece.
    """
    if join not in JOINS:
        raise ValueError(f"join must be one of {JOINS}")
    # what the rows can resolve across themselves is one pitch: tone
    # finer than that is averaged over the band the row covers
    import numpy as np
    from scipy.ndimage import gaussian_filter
    sig = pitch_mm / 4 / work_mm
    if mask is None:
        cov_rows = gaussian_filter(cov, sig)
    else:
        # the subject's own tone only: blurring bare background into it
        # lightened every row end along the outline (normalised convolution)
        m = mask.astype(float)
        cov_rows = gaussian_filter(cov * m, sig) / np.maximum(gaussian_filter(m, sig), 1e-6)
    at = _sampler(cov_rows, work_mm)
    lines, d, n = _rows(W, H, pitch_mm, angle)
    if not lines:
        raise ValueError("picture too small for one row at this pitch")
    kw = dict(min_swing_mm=min_swing_mm, satin_step_mm=satin_step_mm, run_mm=run_mm)
    lengths = {"satin": 0.0, "zigzag": 0.0, "run": 0.0}

    def clamp(p):
        return (min(max(p[0], 0.0), W), min(max(p[1], 0.0), H))

    def on(k, u, off=0.0):
        v = lines[k][0]
        return clamp((v * n[0] + u * d[0] + off * n[0], v * n[1] + u * d[1] + off * n[1]))

    def sew_run(k, start, end):
        """Row k from u=start to u=end: [points], first point on the line."""
        sign = 1 if end >= start else -1
        row = [on(k, start)]
        u, side = start, 1.0
        while True:
            mode, swing, step = stitch_for(at(*on(k, u + sign * satin_step_mm / 2)),
                                           pitch_mm, **kw)
            # the step is decided at its middle: re-read there
            mode, swing, step = stitch_for(at(*on(k, u + sign * step / 2)), pitch_mm, **kw)
            if (end - (u + sign * step)) * sign < max(step / 2, MIN_STITCH_MM):
                break
            u += sign * step
            lengths[mode] += step
            if mode == "satin":
                swing = min(swing + pull_comp_mm, pitch_mm)
            row.append(on(k, u, side * swing / 2))
            if swing > 0:
                side = -side
        _run_to(row, on(k, end), run_mm)
        return row

    segs = _row_segments(lines, d, n, mask, work_mm)
    pieces: list = []
    if mask is None and join == "frame":
        out: list = []
        for k, (_v, u0, u1) in enumerate(lines):
            row = sew_run(k, u0, u1) if k % 2 == 0 else sew_run(k, u1, u0)
            if out:
                # along the frame's edge from the last row's end
                for c in _edge_walk(out[-1], row[0], W, H):
                    _run_to(out, c, run_mm)
                _run_to(out, row[0], run_mm)
                out.extend(row[1:])
            else:
                out.extend(row)
        pieces = [out]
    elif mask is None:
        # every row the same way: alternating, the next row would start a
        # pitch from the last one's end, under the engine's 3 mm collapse_len,
        # and be stitched to it (the border again, with locks) instead of
        # jumped and trimmed
        for k, (_v, u0, u1) in enumerate(lines):
            pieces.append(sew_run(k, u0, u1))
    else:
        h, w = mask.shape

        def inside(p):
            px = min(max(int(p[0] / work_mm), 0), w - 1)
            py = min(max(int(p[1] / work_mm), 0), h - 1)
            return bool(mask[py, px])

        unused = {(k, i) for k, row in enumerate(segs) for i in range(len(row))}
        while unused:
            k, i = min(unused, key=lambda ki: (ki[0], segs[ki[0]][ki[1]][0]))
            unused.discard((k, i))
            a, b = segs[k][i]
            fwd = True
            out = sew_run(k, a, b)
            row_mm = b - a
            while True:
                end_u = b if fwd else a
                nxt = None
                if k + 1 < len(segs):
                    cands = [(j, s) for j, s in enumerate(segs[k + 1])
                             if (k + 1, j) in unused
                             and min(b, s[1]) - max(a, s[0]) >= BIT_MM / 2]
                    if cands:
                        nxt = min(cands, key=lambda js: abs((js[1][1] if fwd else js[1][0]) - end_u))
                if nxt is None:
                    break
                j, (a2, b2) = nxt
                start2 = b2 if fwd else a2              # the next row runs back
                # cross where both rows are sewn: the nearer of the two ends
                cross = min(end_u, start2) if fwd else max(end_u, start2)
                mid = on(k, cross)
                mid2 = on(k + 1, cross)
                if not inside(((mid[0] + mid2[0]) / 2, (mid[1] + mid2[1]) / 2)):
                    break
                unused.discard((k + 1, j))
                _run_to(out, mid, run_mm)               # back over row k
                _run_to(out, mid2, run_mm)              # across
                _run_to(out, on(k + 1, start2), run_mm)  # ahead, under row k+1
                out.extend(sew_run(k + 1, start2, a2 if fwd else b2)[1:])
                k, a, b, fwd = k + 1, a2, b2, not fwd
                row_mm += b2 - a2
            if row_mm >= PIECE_MM:
                pieces.append(out)
        if not pieces:
            raise ValueError("nothing to sew: the subject is smaller than one piece of rows")
        pieces = _order_pieces(pieces)
    return [_merge_short(p) for p in pieces], len(lines), lengths


def _order_pieces(pieces):
    """Nearest-next order, each piece turned to start nearer the last end."""
    left = list(pieces)
    out = [left.pop(0)]
    while left:
        e = out[-1][-1]
        best = min(range(len(left)), key=lambda i: min(
            math.dist(e, left[i][0]), math.dist(e, left[i][-1])))
        p = left.pop(best)
        out.append(p if math.dist(e, p[0]) <= math.dist(e, p[-1]) else p[::-1])
    return out


def _merge_short(out):
    """Nothing shorter than the engine keeps (min_stitch_len): merge."""
    pts = [out[0]]
    for p in out[1:]:
        if math.hypot(p[0] - pts[-1][0], p[1] - pts[-1][1]) >= MIN_STITCH_MM:
            pts.append(p)
    if pts[-1] != out[-1] and len(pts) > 1:
        pts[-1] = out[-1]
    return pts


def sew(cov, work_mm: float, W: float, H: float, pitch_mm: float, angle: float, **kw):
    """The whole frame as one line: (needle points mm, rows, row length mm
    per mode).  sew_pieces with join "frame" and no mask."""
    pieces, rows, lengths = sew_pieces(cov, work_mm, W, H, pitch_mm, angle, **kw)
    assert len(pieces) == 1
    return pieces[0], rows, lengths


BACKGROUND_DE = 12.0    # CIE76: how far from the surround a pixel can be and
                        # still be background (a flat studio backdrop)
SUBJECT_MIN_MM2 = 8.0   # subject specks smaller than this are background
# A plain surround: at least this share of the border pixels within the
# tolerance of their median.  The horse silhouette and the logo read 1.0;
# the cameraman (sky and grass) and the coffee cup (table) read under it
# and took half the picture away as "background" before the check.
PLAIN_BORDER_SHARE = 0.7


def subject_mask(image_path, size_px, work_mm: float = WORK_MM,
                 tolerance_de: float = BACKGROUND_DE):
    """(mask, how): True where the photo's subject is, at the working size.

    A picture with transparency: its opaque pixels ("alpha").  Otherwise
    the plain surround its edges are in ("surround"): pixels within
    tolerance_de of the border's median colour (CIE76, after a light blur)
    AND connected to the border; anything inside the subject that happens
    to match stays subject.  Specks under SUBJECT_MIN_MM2 are dropped and
    pinholes under it filled.  -> (None, "none") when nothing is found:
    no transparency and no plain surround (a border under
    PLAIN_BORDER_SHARE alike, or under 2 % of the picture background).
    """
    import numpy as np
    from PIL import Image, ImageFilter
    from scipy import ndimage

    from cli_anything_inkstitch.trace.image_import import srgb_to_lab
    from cli_anything_inkstitch.trace.raster import open_image, paper_with_clear_edge
    im = open_image(image_path)
    W, H = size_px
    how = "surround"
    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
        rgba = im.convert("RGBA")
        flat = Image.new("RGB", rgba.size, (255, 255, 255))
        flat.paste(rgba, mask=rgba.getchannel("A"))
        alpha = np.asarray(rgba.resize((W, H), Image.BILINEAR))[..., 3]
        if paper_with_clear_edge(np.asarray(flat), np.asarray(rgba)[..., 3] < 128):
            im = flat           # a white page: its paper is the surround
        elif alpha.min() < 128:
            mask, how = alpha >= 128, "alpha"
    if how == "surround":
        rgb = im.convert("RGB").resize((W, H), Image.LANCZOS)
        rgb = rgb.filter(ImageFilter.GaussianBlur(0.5 / work_mm))
        lab = srgb_to_lab(np.asarray(rgb))
        border = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
        ref = np.median(border, axis=0)
        if np.mean(np.linalg.norm(border - ref, axis=-1) < tolerance_de) < PLAIN_BORDER_SHARE:
            # a photo whose edges are scenery (camera: sky above, grass
            # below) has no surround to take away: its median is neither
            return None, "none"
        near = np.linalg.norm(lab - ref, axis=-1) < tolerance_de
        lbl, _n = ndimage.label(near)
        edge = set(np.unique(np.concatenate([lbl[0], lbl[-1], lbl[:, 0], lbl[:, -1]]))) - {0}
        mask = ~np.isin(lbl, list(edge))
    min_px = SUBJECT_MIN_MM2 / work_mm ** 2
    lbl, n = ndimage.label(mask)
    if n:
        sizes = ndimage.sum(mask, lbl, range(1, n + 1))
        mask = np.isin(lbl, [i + 1 for i, sz in enumerate(sizes) if sz >= min_px])
    holes, n = ndimage.label(~mask)
    if n:
        sizes = ndimage.sum(~mask, holes, range(1, n + 1))
        mask = mask | np.isin(holes, [i + 1 for i, sz in enumerate(sizes) if sz < min_px])
    bg = 1 - mask.mean()
    if bg < 0.02:
        return None, "none"
    if not mask.any():
        raise ValueError("no subject found: the whole picture reads as background "
                         "(lower the background tolerance)")
    return mask, how


def engrave(image_path, width_mm=None, height_mm=None, *, thread=None,
            fabric="#ffffff", pitch_mm: float = DEFAULT_PITCH_MM,
            angle: float = DEFAULT_ANGLE, gamma: float = 1.0,
            blur_mm: float = BLUR_MM, min_swing_mm: float = MIN_SWING_MM,
            satin_step_mm: float = SATIN_STEP_MM, run_mm: float = RUN_MM,
            pull_comp_mm: float = PULL_COMP_MM, join: str = "frame",
            remove_background: bool = False,
            background_tolerance: float = BACKGROUND_DE,
            work_mm: float = WORK_MM) -> EngraveResult:
    """Photo -> EngraveResult (lines of needle points in mm, sewing order).

    remove_background: sew the subject only (subject_mask), its background
    left bare; the rows are then cut where the subject ends (sew_pieces).
    """
    import numpy as np
    from PIL import Image

    from cli_anything_inkstitch.trace.photo_stitch import load_working
    lo, hi = PITCH_RANGE_MM
    if not lo <= pitch_mm <= hi:
        raise ValueError(f"row pitch {pitch_mm} mm is outside {lo}-{hi} mm")
    if not 0.2 <= min_swing_mm < pitch_mm - THREAD_WIDTH_MM:
        raise ValueError("min swing must be at least 0.2 mm and leave a thread's "
                         "width of the row pitch")
    if not 0.1 <= satin_step_mm <= 1.0:
        raise ValueError("satin step must be 0.1-1.0 mm")
    if not 1.0 <= run_mm <= 6.0:
        raise ValueError("run length must be 1-6 mm")
    if not 0 <= pull_comp_mm <= 1.0:
        raise ValueError("pull compensation must be 0-1 mm")
    img, width_mm, height_mm = load_working(image_path, width_mm, height_mm,
                                            work_mm, blur_mm, gray=True)
    fab = parse_hex(fabric) if isinstance(fabric, str) else tuple(fabric)
    if thread is None:
        thr = (0, 0, 0) if luminance(fab) > 0.18 else (255, 255, 255)
    else:
        thr = parse_hex(thread) if isinstance(thread, str) else tuple(thread)
    lin = _to_linear(np.asarray(img.convert("RGB")))
    lum = lin @ np.array([0.2126, 0.7152, 0.0722])
    mask, how = (subject_mask(image_path, img.size, work_mm, background_tolerance)
                 if remove_background else (None, "none"))
    cov = tone_to_coverage(lum, fab, thr, pitch_mm, gamma, mask=mask)
    pieces, rows, lengths = sew_pieces(
        cov, work_mm, width_mm, height_mm, pitch_mm, angle, mask=mask, join=join,
        min_swing_mm=min_swing_mm, satin_step_mm=satin_step_mm, run_mm=run_mm,
        pull_comp_mm=pull_comp_mm)
    if mask is not None:
        cov = np.where(mask, cov, 0.0)          # bare fabric
    yf_lin = _to_linear(np.array(fab, dtype=np.uint8))
    yt_lin = _to_linear(np.array(thr, dtype=np.uint8))
    pred = _to_srgb8(yf_lin * (1 - cov[..., None]) + yt_lin * cov[..., None])
    return EngraveResult(size=img.size, mm_per_px=work_mm, fabric=fab, thread=thr,
                         pitch_mm=pitch_mm, angle=angle, pieces_mm=pieces, rows=rows,
                         mask=mask, join=join, background=how,
                         coverage=cov, source=img.convert("RGB"),
                         predicted=Image.fromarray(pred, "RGB"),
                         lengths_mm={k: round(v, 1) for k, v in lengths.items()})


def build_document(result: EngraveResult):
    """EngraveResult -> etree tree in px user units: one manual-stitch stroke
    per piece (one, unless rows are trimmed or the background is bare)."""
    W, H = result.size
    width_mm, height_mm = W * result.mm_per_px, H * result.mm_per_px
    out = etree.Element(f"{{{SVG_NS}}}svg", nsmap={
        None: SVG_NS, "inkstitch": INKSTITCH_NS, "inkscape": INKSCAPE_NS})
    out.set("width", f"{width_mm:g}mm")
    out.set("height", f"{height_mm:g}mm")
    out.set("viewBox", f"0 0 {width_mm * PX_PER_MM:.3f} {height_mm * PX_PER_MM:.3f}")
    meta = etree.SubElement(out, f"{{{SVG_NS}}}metadata")
    stamp_current_version(meta)
    hexc = hex_of(result.thread)
    g = etree.SubElement(out, f"{{{SVG_NS}}}g")
    g.set("id", "engraving")
    g.set(f"{{{INKSCAPE_NS}}}label", f"engraving {hexc}")
    k = PX_PER_MM
    for i, pts in enumerate(result.pieces_mm, 1):
        el = etree.SubElement(g, f"{{{SVG_NS}}}path")
        el.set("id", f"engrave_{i}")
        el.set("d", "M " + " L ".join(f"{x * k:.3f} {y * k:.3f}" for x, y in pts))
        el.set("style", f"fill:none;stroke:{hexc};stroke-width:0.5")
        el.set(f"{{{INKSCAPE_NS}}}label",
               f"{hexc} engraving {i}/{len(result.pieces_mm)} @{result.pitch_mm:g}mm")
        # readers: module docstring (Stroke.stroke_method, force_lock_stitches)
        el.set(f"{{{INKSTITCH_NS}}}stroke_method", "manual_stitch")
        el.set(f"{{{INKSTITCH_NS}}}force_lock_stitches", "true")
    return etree.ElementTree(out)


def summary(result: EngraveResult) -> dict:
    pts = result.points_mm
    seg = [math.hypot(b[0] - a[0], b[1] - a[1])
           for piece in result.pieces_mm for a, b in zip(piece, piece[1:])]
    total = sum(result.lengths_mm.values()) or 1.0
    return {
        "size_mm": [round(result.size[0] * result.mm_per_px, 2),
                    round(result.size[1] * result.mm_per_px, 2)],
        "fabric": hex_of(result.fabric),
        "thread": hex_of(result.thread),
        "rows": result.rows,
        "row_pitch_mm": result.pitch_mm,
        "angle": result.angle,
        "needle_points": len(pts),
        "pieces": len(result.pieces_mm),
        "join": result.join,
        "background": result.background,
        "subject_share": (round(float(result.mask.mean()), 3)
                          if result.mask is not None else 1.0),
        "longest_stitch_mm": round(max(seg), 2) if seg else 0.0,
        "row_share": {k: round(v / total, 3) for k, v in result.lengths_mm.items()},
        "coverage_range": [round(v, 3) for v in row_coverage_bounds(result.pitch_mm)],
    }


def preview_png(result: EngraveResult, out_path, scale: int = 2) -> None:
    """Source (resampled, blurred) | predicted thread-on-fabric mix."""
    from cli_anything_inkstitch.trace.photo_stitch import preview_png as _pp
    _pp(result, out_path, scale)


def fidelity(result: EngraveResult, render) -> dict:
    """Median Delta-E source / prediction / engine render, seen from arm's
    length (photo_stitch.fidelity; the view blur here is one row pitch, the
    scale at which an engraving's rows blend)."""
    from cli_anything_inkstitch.trace import photo_stitch as ps
    return ps.fidelity(result, render, view_blur_mm=max(ps.VIEW_BLUR_MM, result.pitch_mm))
