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

Engine contract (CLAUDE.md rule 1).  The whole picture is ONE stroke
element sewn as a manual stitch -- every node a needle point:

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
    points_mm: list                 # needle points, sewing order, mm
    rows: int = 0
    coverage: object = None         # numpy (h, w): the target coverage per px
    source: object = None           # PIL RGB working raster
    predicted: object = None        # PIL RGB: thread mixed over fabric at coverage
    lengths_mm: dict = field(default_factory=dict)   # row length per mode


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
                     stretch=STRETCH_PCT, thread_mm: float = THREAD_WIDTH_MM):
    """Per-pixel coverage from the photo's linear luminance.

    The photo's light..dark (its STRETCH_PCT percentiles) is mapped,
    linearly in light, onto what the rows can show: from all-lightest
    rows to solid thread.  On a dark fabric with a light thread the
    photo's light is the thread, so the same map runs the other way.
    gamma > 1 sews mid-tones heavier, < 1 lighter.
    """
    import numpy as np
    yf, yt = luminance(fabric), luminance(thread)
    if abs(yf - yt) < 0.02:
        raise ValueError("thread and fabric are the same tone: nothing would show")
    lo, hi = np.percentile(lum_lin, stretch)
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


def sew(cov, work_mm: float, W: float, H: float, pitch_mm: float, angle: float, *,
        min_swing_mm: float = MIN_SWING_MM, satin_step_mm: float = SATIN_STEP_MM,
        run_mm: float = RUN_MM, pull_comp_mm: float = PULL_COMP_MM):
    """Coverage map (numpy, work_mm per px) -> (needle points mm, rows,
    row length mm per mode).  Rows alternate direction and are joined
    along the frame's edge."""
    # what the rows can resolve across themselves is one pitch: tone
    # finer than that is averaged over the band the row covers
    from scipy.ndimage import gaussian_filter
    cov_rows = gaussian_filter(cov, pitch_mm / 4 / work_mm)
    at = _sampler(cov_rows, work_mm)
    lines, d, n = _rows(W, H, pitch_mm, angle)
    if not lines:
        raise ValueError("picture too small for one row at this pitch")
    kw = dict(min_swing_mm=min_swing_mm, satin_step_mm=satin_step_mm, run_mm=run_mm)

    def clamp(p):
        return (min(max(p[0], 0.0), W), min(max(p[1], 0.0), H))

    lengths = {"satin": 0.0, "zigzag": 0.0, "run": 0.0}
    out: list = []
    for k, (v, u0, u1) in enumerate(lines):
        base = (v * n[0], v * n[1])

        def on(u, off=0.0):
            return clamp((base[0] + u * d[0] + off * n[0], base[1] + u * d[1] + off * n[1]))
        sign = 1 if k % 2 == 0 else -1
        start, end = (u0, u1) if sign > 0 else (u1, u0)
        row = [on(start)]
        u, side = start, 1.0
        while True:
            mode, swing, step = stitch_for(at(*on(u + sign * satin_step_mm / 2)),
                                           pitch_mm, **kw)
            # the step is decided at its middle: re-read there
            mode, swing, step = stitch_for(at(*on(u + sign * step / 2)), pitch_mm, **kw)
            if (end - (u + sign * step)) * sign < max(step / 2, MIN_STITCH_MM):
                break
            u += sign * step
            lengths[mode] += step
            if mode == "satin":
                swing = min(swing + pull_comp_mm, pitch_mm)
            row.append(on(u, side * swing / 2))
            if swing > 0:
                side = -side
        _run_to(row, on(end), run_mm)
        if out:
            # along the frame's edge from the last row's end
            for c in _edge_walk(out[-1], row[0], W, H):
                _run_to(out, c, run_mm)
            _run_to(out, row[0], run_mm)
            out.extend(row[1:])
        else:
            out.extend(row)
    # nothing shorter than the engine keeps (min_stitch_len): merge
    pts = [out[0]]
    for p in out[1:]:
        if math.hypot(p[0] - pts[-1][0], p[1] - pts[-1][1]) >= MIN_STITCH_MM:
            pts.append(p)
    if pts[-1] != out[-1]:
        pts[-1] = out[-1]
    return pts, len(lines), lengths


def engrave(image_path, width_mm=None, height_mm=None, *, thread=None,
            fabric="#ffffff", pitch_mm: float = DEFAULT_PITCH_MM,
            angle: float = DEFAULT_ANGLE, gamma: float = 1.0,
            blur_mm: float = BLUR_MM, min_swing_mm: float = MIN_SWING_MM,
            satin_step_mm: float = SATIN_STEP_MM, run_mm: float = RUN_MM,
            pull_comp_mm: float = PULL_COMP_MM,
            work_mm: float = WORK_MM) -> EngraveResult:
    """Photo -> EngraveResult (needle points in mm, sewing order)."""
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
    cov = tone_to_coverage(lum, fab, thr, pitch_mm, gamma)
    pts, rows, lengths = sew(cov, work_mm, width_mm, height_mm, pitch_mm, angle,
                             min_swing_mm=min_swing_mm, satin_step_mm=satin_step_mm,
                             run_mm=run_mm, pull_comp_mm=pull_comp_mm)
    yf_lin = _to_linear(np.array(fab, dtype=np.uint8))
    yt_lin = _to_linear(np.array(thr, dtype=np.uint8))
    pred = _to_srgb8(yf_lin * (1 - cov[..., None]) + yt_lin * cov[..., None])
    return EngraveResult(size=img.size, mm_per_px=work_mm, fabric=fab, thread=thr,
                         pitch_mm=pitch_mm, angle=angle, points_mm=pts, rows=rows,
                         coverage=cov, source=img.convert("RGB"),
                         predicted=Image.fromarray(pred, "RGB"),
                         lengths_mm={k: round(v, 1) for k, v in lengths.items()})


def build_document(result: EngraveResult):
    """EngraveResult -> etree tree in px user units: one manual-stitch stroke."""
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
    el = etree.SubElement(g, f"{{{SVG_NS}}}path")
    el.set("id", "engrave_1")
    k = PX_PER_MM
    pts = result.points_mm
    el.set("d", "M " + " L ".join(f"{x * k:.3f} {y * k:.3f}" for x, y in pts))
    el.set("style", f"fill:none;stroke:{hexc};stroke-width:0.5")
    el.set(f"{{{INKSCAPE_NS}}}label",
           f"{hexc} engraving, {result.rows} rows @{result.pitch_mm:g}mm")
    # readers: module docstring (Stroke.stroke_method, force_lock_stitches)
    el.set(f"{{{INKSTITCH_NS}}}stroke_method", "manual_stitch")
    el.set(f"{{{INKSTITCH_NS}}}force_lock_stitches", "true")
    return etree.ElementTree(out)


def summary(result: EngraveResult) -> dict:
    pts = result.points_mm
    seg = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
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
