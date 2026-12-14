# SPDX-License-Identifier: Apache-2.0
# Derived from stitchpilot (same author, Apache-2.0), moved here so the column planner has one home.
# Public names, signatures and return types are kept as they were there, so code written against it
# keeps working; new behaviour goes behind new parameters whose defaults reproduce the old output.
"""Satin columns from a font's letter outlines, for digitizing with EmbroideryStudio's Column A tool.

ES's own lettering decides where each letter's columns start, end and overlap. Puff needs that under
control: each column end perforates the foam, and two ends on one spot cut it through. Here each letter
is described as strokes, in sewing order. A stroke is a centreline in the letter's ink box (u, v from
0 to 1, v up). Its two edges (rails) are found by casting rays from the centreline, perpendicular to
it, to the letter's outline. Where a ray runs on into another stroke (a leg at the crossbar of an H),
it's much longer than its neighbours, and the edge is interpolated across: so strokes butt along the
line where their edges would be, and don't overlap.

Ends: a stroke's first and last pair are cut perpendicular to the centreline, or along a vertical or
horizontal line, so a diagonal can butt square against a leg.

Everything here is geometry, in mm, y up. `ops/columns.py` turns pairs into clicks.
"""

from __future__ import annotations

import functools
import math
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

DEFAULT_SPACING_MM = 2.5     # between pairs along a curved column
TIE_REL = 1e-9               # values this close (relative, or absolute below 1) are a float tie, decided by geometry (P1-27a)
OUTLIER = 1.35               # a ray this much longer than the median for its side ran into another stroke
OUTLIER_STRAIGHT = 1.05      # straight strokes (legs, bars) keep one width, so a little longer already means that
END_INSET_MM = 0.02          # end samples sit this far inside, so rays don't run along an edge


@dataclass
class Stroke:
    path: list[tuple[float, float]]
    smooth: bool = False
    closed: bool = False
    start_cut: str = "perpendicular"     # or "vertical", "horizontal"
    end_cut: str = "perpendicular"


@dataclass
class Column:
    pairs: list[tuple[tuple[float, float], tuple[float, float]]]   # (left, right) edge points, mm
    curve: list[bool]                                               # right-click (curve) points
    closed: bool = False
    ring_end: int | None = None      # a ring's closing pair (same as pairs[0]); later pairs are its overlap
    overlap_mm: float = 0.0          # how far a ring sews on past its start, along its centre
    # The pairs as clicked into ES, when they differ from the planned shape: ends pushed past the
    # baseline or cap line against pull-in (compensate_pull_in). Checks use `pairs`, the font's shape.
    sew_pairs: list | None = None

    def quads(self):
        from shapely.geometry import Polygon

        out = []
        for (l0, r0), (l1, r1) in zip(self.pairs, self.pairs[1:]):
            q = Polygon([l0, l1, r1, r0])
            if not q.is_valid:
                q = q.buffer(0)
            out.append(q)
        return out

    def shape(self):
        from shapely.ops import unary_union

        return unary_union(self.quads())

    def curved_shape(self, per_seg: int = 6):
        """The column as EmbroideryStudio sews it: between two curve points each edge is a smooth
        curve through them, not the straight chord `shape` uses. On a round top (an O, a 2, a 6) the
        chords cut up to 0.14 mm2 off the letter that the sewn satin covers."""
        from shapely.geometry import Polygon
        from shapely.ops import unary_union

        n = len(self.pairs)
        if n < 3:
            return self.shape()
        side = [np.array([p[k] for p in self.pairs], float) for k in (0, 1)]
        last = self.ring_end if self.closed and self.ring_end else None

        def before(i):
            if i > 0:
                return i - 1
            return last - 1 if last else None

        dense = [[], []]
        for i in range(n - 1):
            curved = self.curve[i] and self.curve[i + 1]
            b = before(i)
            a = i + 2 if i + 2 < n else (1 if last and i + 1 == last else None)
            for k in (0, 1):
                p1, p2 = side[k][i], side[k][i + 1]
                if not curved:
                    dense[k].append([p1])
                    continue
                p0 = side[k][b] if b is not None and self.curve[b] else 2 * p1 - p2
                p3 = side[k][a] if a is not None and self.curve[a] else 2 * p2 - p1
                t = np.arange(per_seg)[:, None] / per_seg
                dense[k].append(0.5 * (2 * p1 + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                                       + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
        ls = np.vstack(dense[0] + [side[0][-1:]])
        rs = np.vstack(dense[1] + [side[1][-1:]])
        quads = []
        for l0, r0, l1, r1 in zip(ls, rs, ls[1:], rs[1:]):
            q = Polygon([l0, l1, r1, r0])
            quads.append(q if q.is_valid else q.buffer(0))
        return unary_union(quads)


@dataclass
class Cap:
    """A short satin across an open column end, its stitches running along the column: a line of
    close needle holes right at the end edge, which perforates puff foam there and covers its cut."""
    column: int                       # index in the letter's columns
    end: str                          # "start" or "end"
    pairs: list[tuple[tuple[float, float], tuple[float, float]]]   # two (outer, inner) pairs, mm
    width_mm: float = 0.0

    def shape(self):
        from shapely.geometry import Polygon

        (o0, i0), (o1, i1) = self.pairs
        return Polygon([o0, i0, i1, o1])

    @property
    def centre(self) -> tuple[float, float]:
        return tuple(np.mean([p for pr in self.pairs for p in pr], axis=0))


@dataclass
class Letter:
    char: str
    columns: list[Column]
    outline: list[np.ndarray]        # closed contours, mm
    box: tuple[float, float, float, float]   # ink box x0, y0, x1, y1, mm
    strokes: list[Stroke] = field(default_factory=list)
    caps: list[Cap] = field(default_factory=list)            # in sewing order, after the columns
    runs: list[np.ndarray] = field(default_factory=list)     # outline paths in sewing order, after the caps
    butt_overlap: float = 0.2                                # how far butting ends reach in (BUTT_OVERLAP_MM)

    def glyph(self):
        """The letter's filled shape (outer contours minus counters)."""
        from shapely.geometry import Polygon

        polys = [Polygon(c) for c in self.outline if len(c) >= 3]
        polys = [p if p.is_valid else p.buffer(0) for p in polys]    # art outlines can touch themselves
        polys.sort(key=lambda p: -p.area)
        shape = None
        for p in polys:
            if shape is None:
                shape = p
            elif shape.contains(p.representative_point()):
                shape = shape.difference(p)
            else:
                shape = shape.union(p)
        return shape


# ---------------------------------------------------------------- fonts


# planner/ is self-contained (tests/planner/test_planner_smoke.py), so it keeps
# its own copy of engine_output.read_machine_file: JEF needs these read
# settings or pyembroidery invents a trim per long satin stitch
# (engine_output.JEF_READ_SETTINGS, P1-5). Keep the two in step.
_JEF_READ_SETTINGS = {"trims": True, "trim_at": 3, "trim_distance": None}


def _read_machine_file(path):
    import pyembroidery
    ext = str(path).rsplit(".", 1)[-1].lower()
    return pyembroidery.read(str(path), _JEF_READ_SETTINGS if ext == "jef" else None)

def find_font_file(name: str, dirs: list[Path] | None = None) -> Path:
    """The TTF/OTF whose full name (or family + style) is `name`, e.g. "Lato Black"."""
    from fontTools.ttLib import TTFont

    import os
    dirs = dirs or [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
                    Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Windows/Fonts"]
    want = name.strip().lower()
    for d in dirs:
        if not d.is_dir():
            continue
        for p in sorted(d.iterdir()):
            if p.suffix.lower() not in (".ttf", ".otf"):
                continue
            try:
                names = TTFont(str(p), lazy=True)["name"]
            except Exception:  # noqa: BLE001 - unreadable font files are skipped
                continue
            full = (names.getDebugName(4) or "").lower()
            fam = f"{names.getDebugName(16) or names.getDebugName(1) or ''} {names.getDebugName(17) or names.getDebugName(2) or ''}"
            if want in (full, fam.strip().lower(), fam.replace(" Regular", "").strip().lower()):
                return p
    raise FileNotFoundError(f"no font file named {name!r} in {', '.join(str(d) for d in dirs)}")


class _Flatten:
    """fontTools pen that flattens curves into polylines."""

    def __init__(self, steps: int = 12):
        from fontTools.pens.basePen import BasePen

        outer = self

        class Pen(BasePen):
            def _moveTo(self, p):
                outer.cur = [p]

            def _lineTo(self, p):
                outer.cur.append(p)

            def _curveToOne(self, a, b, c):
                p0 = outer.cur[-1]
                for i in range(1, steps + 1):
                    t = i / steps
                    outer.cur.append(tuple((1 - t) ** 3 * p0[k] + 3 * (1 - t) ** 2 * t * a[k] + 3 * (1 - t) * t * t * b[k]
                                           + t ** 3 * c[k] for k in (0, 1)))

            def _qCurveToOne(self, a, b):
                p0 = outer.cur[-1]
                for i in range(1, steps + 1):
                    t = i / steps
                    outer.cur.append(tuple((1 - t) ** 2 * p0[k] + 2 * (1 - t) * t * a[k] + t * t * b[k] for k in (0, 1)))

            def _closePath(self):
                outer.contours.append(outer.cur)
                outer.cur = []

            _endPath = _closePath

        self.contours: list = []
        self.cur: list = []
        self.Pen = Pen


# Opening a font re-parses its tables (cmap, glyf): ~10% of a census run went to opening the same
# file again for every letter. One parsed font per file is kept, keyed by path, mtime and size so an
# edited file is read again; a lock serialises the lazy table loads (the artifact server plans from
# request threads). Glyphs are cached in font units, before scaling, so the result is bit-identical
# to drawing the glyph afresh (the flattening below never depends on the scale).
_FONT_LOCK = threading.RLock()


def font_key(font_path: str | Path) -> tuple[str, int, int]:
    st = os.stat(font_path)
    return str(font_path), st.st_mtime_ns, st.st_size


@functools.lru_cache(maxsize=16)
def _open_font(key: tuple[str, int, int]):
    from fontTools.ttLib import TTFont

    return TTFont(key[0], fontNumber=0)


@functools.lru_cache(maxsize=8192)
def _glyph_units(key: tuple[str, int, int], char: str) -> tuple[tuple[np.ndarray, ...], float, float]:
    """(contours, advance, capital height), all in font units; ValueError as glyph_outline."""
    name = Path(key[0]).name
    with _FONT_LOCK:
        f = _open_font(key)
        gs, cmap = f.getGlyphSet(), f.getBestCmap()
        if ord(char) not in cmap:
            raise ValueError(f"{name} has no glyph for {char!r}")
        cap = getattr(f["OS/2"], "sCapHeight", 0) or 0
        if not cap:
            raise ValueError(f"{name} doesn't say how tall its capitals are")
        fl = _Flatten()
        gs[cmap[ord(char)]].draw(fl.Pen(gs))
        adv = f["hmtx"][cmap[ord(char)]][0]
    contours = tuple(np.array(c, float) for c in fl.contours if len(c) >= 3)
    for c in contours:
        c.flags.writeable = False
    return contours, adv, cap


def glyph_outline(font_path: str | Path, char: str, height_mm: float) -> tuple[list[np.ndarray], float, float]:
    """The character's contours in mm (origin at the glyph's origin, y up), scaled so the font's
    capital height is `height_mm` (ES's lettering Height). Returns (contours, advance_mm, scale)."""
    contours, adv, cap = _glyph_units(font_key(font_path), char)
    k = height_mm / cap
    return [c * k for c in contours], adv * k, k


# ---------------------------------------------------------------- centrelines

def _catmull_rom(pts: np.ndarray, closed: bool, per_seg: int = 24) -> np.ndarray:
    if closed:
        ext = np.vstack([pts[-1:], pts, pts[:2]])
    else:
        ext = np.vstack([2 * pts[0] - pts[1], pts, 2 * pts[-1] - pts[-2]])
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for j in range(per_seg):
            t = j / per_seg
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(pts[0] if closed else pts[-1])
    return np.array(out)


def _resample(line: np.ndarray, spacing: float) -> np.ndarray:
    seg = np.hypot(*np.diff(line, axis=0).T)
    s = np.concatenate([[0], np.cumsum(seg)])
    n = max(1, int(round(s[-1] / spacing)))
    t = np.linspace(0, s[-1], n + 1)
    return np.column_stack([np.interp(t, s, line[:, 0]), np.interp(t, s, line[:, 1])])


def _seam_on_side(pts: np.ndarray) -> np.ndarray:
    """A ring starts (and, after its overlap, ends) on its left side at about mid-height: the seam's
    small bump hides in the curve's side, where a top seam on a cap stood out as a lump (a stitch-out
    of an O at 1.2 mm overlap). Same points, same direction, another first point."""
    mid = (pts[:, 1].min() + pts[:, 1].max()) / 2
    span = (pts[:, 0].max() - pts[:, 0].min()) or 1.0
    k = int(np.argmin(pts[:, 0] + 0.25 * span * np.abs(pts[:, 1] - mid) / ((pts[:, 1].max() - pts[:, 1].min()) or 1)))
    return np.vstack([pts[k:], pts[:k]])


def centreline(stroke: Stroke, box: tuple[float, float, float, float], spacing: float) -> np.ndarray:
    x0, y0, x1, y1 = box
    pts = np.array([(x0 + u * (x1 - x0), y0 + v * (y1 - y0)) for u, v in stroke.path], float)
    if stroke.closed and len(pts) >= 3:
        pts = _seam_on_side(pts)
    if stroke.smooth and len(pts) >= 3:
        line = _catmull_rom(pts, stroke.closed)
    else:
        line = np.vstack([pts, pts[:1]]) if stroke.closed else pts
    if not stroke.closed and len(line) >= 2:   # keep end samples just inside the ink
        for end, nxt in ((0, 1), (-1, -2)):
            d = line[nxt] - line[end]
            line[end] = line[end] + d / (np.hypot(*d) or 1) * END_INSET_MM
    return _resample(line, spacing)


# ---------------------------------------------------------------- rails

def _ray(boundary, p: np.ndarray, d: np.ndarray, far: float) -> float | None:
    """Distance from p along unit vector d to the first crossing of the outline."""
    from shapely.geometry import LineString

    hit = boundary.intersection(LineString([tuple(p), tuple(p + d * far)]))
    best = None
    for g in getattr(hit, "geoms", [hit]):
        for c in getattr(g, "coords", []):
            t = float(np.dot(np.array(c) - p, d))
            if t > 1e-6 and (best is None or t < best):
                best = t
    return best


RAY_FAR = 4.5                # a ray this many times the stroke's median ray, jumped to, ran on past the stroke
                             # (the D's were ~6x; at 3x an R's leg-to-bowl rays went too, and a spur showed)
JUMP_FRACTION = 0.3          # a ray this much longer than its neighbour (or JUMP_MM) jumped into another stroke
JUMP_MM = 0.5


def _jumped(a: np.ndarray, long_: np.ndarray) -> np.ndarray:
    """Of the long rays, those that ran into another stroke: each run of long rays must start or
    end with a jump from its neighbour. A run the rays grow into gradually is the stroke itself
    widening (a tapering swoosh, a flaring torso), and its edge is kept."""
    out = long_.copy()
    n = len(a)
    i = 0
    while i < n:
        if not long_[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and long_[j + 1]:
            j += 1
        steps = []
        for inside, outside in ((i, i - 1), (j, j + 1)):
            if 0 <= outside < n and not np.isnan(a[outside]) and not np.isnan(a[inside]):
                steps.append(a[inside] - a[outside] > max(JUMP_FRACTION * a[outside], JUMP_MM))
        if steps and not any(steps):
            out[i:j + 1] = False
        i = j + 1
    return out


def _fill(d: list[float | None], keep: set[int], also_bad: np.ndarray | None, line: np.ndarray,
          dirs: np.ndarray, outlier: float = OUTLIER, into: np.ndarray | None = None,
          seam: float = 0.0, clamp=frozenset()) -> np.ndarray:
    """Edge points along one side. Missing and too-long rays (they ran on into another stroke) are
    replaced by interpolating the edge points of the good ones, so the edge runs straight across the
    gap. `keep` are indices never treated as outliers (cut ends); `also_bad` marks rays that landed
    past the stroke's own end cut; `into` (when the letter's other strokes are known) marks rays that
    run a good way through another stroke: only those long rays are replaced."""
    a = np.array([np.nan if v is None else v for v in d], float)
    if outlier == OUTLIER_STRAIGHT and len(line) >= 2:
        fitted = _fit_straight_edge(a, keep, also_bad, line, dirs, clamp)
        if fitted is not None:
            return fitted
        if _curved_edge(a, keep, also_bad):
            return _fill(d, keep, also_bad, line, dirs, OUTLIER, into, seam)
        # Near a slanted cut the rays lean towards the cut, so they're longer for the same width.
        # Compare and fill widths across the stroke, not along the rays: otherwise a ray that reaches
        # the letter's corner looks too long, is replaced by the plain width, and the end narrows to a
        # wedge that stops short of the corner (an N's diagonal at its legs).
        t = line[-1] - line[0]
        t = t / (np.hypot(*t) or 1)
        cos = np.abs(dirs @ np.array([-t[1], t[0]]))
        cos = np.where(cos < 0.2, 0.2, cos)
        perp = a * cos
        pool = [perp[i] for i in range(len(a)) if i not in keep] if len(a) > len(keep) else list(perp)
        med = np.nanpercentile(pool, 25)
        bad = np.isnan(perp) | ((perp > outlier * med) & ~np.isin(np.arange(len(a)), list(keep)))
        if also_bad is not None:
            bad |= also_bad
        if bad.all():
            raise ValueError("no edge found for a stroke: is its centreline inside the letter?")
        a[bad] = med / cos[bad]
        return line + dirs * a[:, None]
    pool = [a[i] for i in range(len(a)) if i not in keep] if len(a) > len(keep) else list(a)
    # A straight stroke can have other strokes along more than half of one side (an E's stem), so
    # its width is taken from the shorter rays.
    med = np.nanpercentile(pool, 25) if outlier == OUTLIER_STRAIGHT else np.nanmedian(pool)
    long_ = (a > outlier * med) & ~np.isin(np.arange(len(a)), list(keep))
    if outlier != OUTLIER_STRAIGHT:
        # ...that run through another stroke, or jump from their neighbour to far past the stroke's
        # width: a D's top bar, where its slanted stem meets it, cast rays down beside the stem to the
        # bottom bar (4 mm to 25 mm), and those rungs covered the stem (370 mm2 of overlap). Not every
        # jump: at a crossing (an X) the rays widen into the other stroke's ink and are its real edge.
        jumped = _jumped(a, long_)
        if into is not None:
            long_ = long_ & (into | (jumped & (a > RAY_FAR * med)))
        else:
            long_ = jumped
    bad = np.isnan(a) | long_
    if also_bad is not None:
        bad |= also_bad
    if bad.all():
        raise ValueError("no edge found for a stroke: is its centreline inside the letter?")
    idx = np.arange(len(a))
    good = idx[~bad]
    if outlier == OUTLIER_STRAIGHT:
        # A leg or bar keeps its width across the stroke it meets.
        a[bad] = med
        return line + dirs * a[:, None]
    # Before the first good ray and after the last, keep the nearest good distance along the ray's own
    # direction (a leg's end beside a bar); between good rays, run the edge straight across.
    a[bad] = np.interp(idx[bad], good, a[~bad])
    pts = line + dirs * a[:, None]
    inner = bad & (idx > good[0]) & (idx < good[-1])
    for k in (0, 1):
        pts[inner, k] = np.interp(idx[inner], good, pts[~bad, k])
    return pts


EDGE_FIT_TOL_MM = 0.12      # a straight stroke's edge point this close to the fitted edge line is on it
EDGE_FIT_MIN_SHARE = 0.6     # the fitted line must hold at least this share of the rays


def _curved_edge(a: np.ndarray, keep: set[int], also_bad: np.ndarray | None) -> bool:
    """Whether a straight stroke's rays change smoothly along it with no jump (a round dot's edge),
    rather than jumping where they run into another stroke: then the edge is followed ray by ray."""
    # Not the two rays at each end: a round end's edge turns steeply there.
    idx = [i for i in range(2, len(a) - 2) if i not in keep and not np.isnan(a[i])
           and not (also_bad is not None and also_bad[i])]
    if len(idx) < 4:
        return False
    v = a[idx]
    jumps = np.abs(np.diff(v))
    return bool(jumps.max() <= max(0.25 * np.median(v), 0.3))


def _fit_straight_edge(a: np.ndarray, keep: set[int], also_bad: np.ndarray | None, line: np.ndarray,
                       dirs: np.ndarray, clamp=frozenset()) -> np.ndarray | None:
    """One side of a straight stroke whose edge is a straight line, not necessarily parallel to the
    centreline (a leg that tapers, a diagonal of a thick-thin W). The line is fitted to the rays that
    land on it; rays that run past it (into another stroke) end on it instead. Rays that stop short
    of it keep their own point: the edge really is narrower there (a notch shaped by the next stroke).
    None when no line holds enough of the rays (the caller falls back to a constant width)."""
    n = len(a)
    hits = line + dirs * np.nan_to_num(a)[:, None]
    ok = ~np.isnan(a)
    if also_bad is not None:
        ok &= ~also_bad
    inner = np.array([i not in keep for i in range(n)])
    cand = ok & inner
    if cand.sum() < 3:
        return None
    t = line[-1] - line[0]
    t = t / (np.hypot(*t) or 1)
    nrm = np.array([-t[1], t[0]])
    # Fit offset = c0 + c1 * s (s along the stroke, offset across it) to the inner rays, trimming
    # those far off the line; start from the shortest-quarter rays, which are on the stroke's own edge.
    s = (hits - line[0]) @ t
    off = (hits - line[0]) @ nrm
    perp = np.abs(off)
    base = np.nanpercentile(perp[cand], 25)
    use = cand & (perp <= base * 1.15 + EDGE_FIT_TOL_MM)
    coef = None
    for _ in range(6):
        if use.sum() < 2:
            return None
        coef = np.polyfit(s[use], off[use], 1) if np.ptp(s[use]) > 1e-6 else np.array([0.0, np.mean(off[use])])
        res = np.abs(off - np.polyval(coef, s))
        new = cand & (res <= EDGE_FIT_TOL_MM)
        if (new == use).all():
            break
        use = new
    # The line must hold most of the rays that aren't plainly into another stroke: a round dot's or
    # bulging stroke's edge isn't a line, and is followed ray by ray instead.
    plain = cand & (perp <= 1.5 * base + EDGE_FIT_TOL_MM)
    if use.sum() < max(2, EDGE_FIT_MIN_SHARE * plain.sum()):
        return None
    pred = np.polyval(coef, s)
    # Each ray against the line: past it (or missing, or past a cut) ends on the line.
    out = hits.copy()
    sign = np.sign(np.nanmedian(off[use])) or 1.0
    for i in range(n):
        # A cut end's ray is kept as it lands, except at an end inside the letter (butting another
        # stroke), where the outline flares into the stroke it meets (a bar's rounded fillets into the
        # stem): there it ends on the stroke's own edge line too.
        past = (not ok[i]) or ((inner[i] or i in clamp) and sign * (off[i] - pred[i]) > EDGE_FIT_TOL_MM)
        if not past:
            continue
        # where the ray from line[i] along dirs[i] crosses offset = c0 + c1 * s
        p0, d = line[i], dirs[i]
        s0, o0 = (p0 - line[0]) @ t, (p0 - line[0]) @ nrm
        ds, do = d @ t, d @ nrm
        den = do - coef[0] * ds
        if abs(den) < 1e-6:
            return None
        k = (coef[0] * s0 + coef[1] - o0) / den
        if k <= 0:
            return None
        out[i] = p0 + d * k
    return out


def _cut_dir(kind: str, normal: np.ndarray) -> np.ndarray:
    if kind == "vertical":
        v = np.array([0.0, 1.0])
    elif kind == "horizontal":
        v = np.array([-1.0, 0.0])
    elif kind == "perpendicular":
        return normal
    elif kind.startswith("angle:"):        # along a line at this many degrees from horizontal
        a = math.radians(float(kind.split(":", 1)[1]))
        v = np.array([math.cos(a), math.sin(a)])
    else:
        raise ValueError(f"unknown cut {kind!r}")
    return v if np.dot(v, normal) >= 0 else -v


STRAIGHT_TOLERANCE_MM = 0.1
STRAIGHT_SAMPLE_MM = 0.5
STRAIGHT_MIN_SAMPLES = 16      # samples along even a short straight stroke
STRAIGHT_MIN_STEP_MM = 0.15
STRAIGHT_TURN_TOL_DEG = 4.0    # a straight stroke keeps a pair where its stitch is this far off a steady turn
BUTT_OVERLAP_MM = 0.2
RING_OVERLAP_MM = 0.3        # a ring sews on past its start this far: pull-in opened a butted seam (O on fleece),
                             # and 1.2 (or 0.8) mm made a lump at the seam (O on a cap)
CUT_LINE_MM = 0.1            # a ray landing within this of an end's cut line hit the cut, not the edge
CUT_REACH = 3.0              # ...checked only this many stroke widths from that end
END_RAY_REACH = 1.6          # an end's ray along its cut longer than this many times the stroke's own reach
                             # across the cut ran into another stroke
BLEND_FRACTION = 0.18       # a slanted end's angle turns square over this share of the letter's height
BLEND_SPREAD = 0.25          # ...or longer, so the outer edge's stitches open up by at most this share
BUTT_MIN_INSIDE_MM = 0.5     # an end whose middle is this far inside the outline butts another stroke


TUCK_MIN_DEG = 8.0           # a straight stroke's slanted butting end turns at least this far from square...
TUCK_MAX_DEG = 62.0          # ...and at most this far (beyond, the tuck would reach through the other stroke)
TUCK_REACH = 0.85            # the tuck reaches at most this share of the stroke's width past the cut line
TUCK_INSIDE = 0.5            # an end this share of the stroke's half width inside the outline butts another
TUCK_INSIDE_MIN_MM = 0.15


def _tuck_butting_ends(line: np.ndarray, stroke: Stroke, boundary):
    """A straight stroke whose end butts another stroke along a slanted cut (an N's diagonal into its
    legs, an A's crossbar, an A's leg into the other at the apex): cut square instead, and run the end
    on into the other stroke until the square end is wholly inside it. Its stitches then keep one angle
    along the whole stroke: turning them to the slant over a blend fanned the diagonal of a 5.75 mm N
    by 34 degrees, the wiggle a render review flagged. Returns (line, stroke with the new cuts, the
    tucked ends)."""
    from dataclasses import replace

    from shapely.geometry import Point

    tucked = set()
    # The end is named -1, not len(line) - 1: tucking the start first prepends a point, and the end's
    # old index then named the point before it. A stroke tucked at both ends had its end extension
    # measured from that point and appended after the real end, so the centreline doubled back and
    # the end's rung, cast square to the reversed tangent, swapped sides and ran 2.5 mm along the
    # stroke it butts (Caladea "X" 8 mm: both arms meeting the diagonal; a 1.06 mm pinch, P1-26d).
    cuts = {0: stroke.start_cut, -1: stroke.end_cut}
    d = line[-1] - line[0]
    L = float(np.hypot(*d))
    if L < 1e-6:
        return line, stroke, tucked
    t = d / L
    normal = np.array([-t[1], t[0]])
    for end, cut in cuts.items():
        if cut == "perpendicular":
            continue
        # the stroke's half width near that end, from the outline either side a little way in
        q = line[end] + (t if end == 0 else -t) * min(L / 3, 1.0)
        half = boundary.distance(Point(q))
        # Butting, not free: the end's middle is well inside the letter, relative to the stroke's own
        # width (a 5.75 mm A's crossbar ends 0.46 mm in: under any fixed limit that suits 20 mm letters).
        if boundary.distance(Point(line[end])) <= max(TUCK_INSIDE_MIN_MM, TUCK_INSIDE * half):
            continue
        c = _cut_dir(cut, normal)
        turn = math.degrees(math.acos(min(1.0, abs(float(np.dot(c, normal))))))
        if not TUCK_MIN_DEG <= turn <= TUCK_MAX_DEG:
            continue
        ext = min(half * math.tan(math.radians(turn)), TUCK_REACH * 2 * half)
        sign = -1.0 if end == 0 else 1.0
        new_end = line[end] + sign * t * ext
        line = np.vstack([new_end, line]) if end == 0 else np.vstack([line, new_end])
        tucked.add("start" if end == 0 else "end")
    if tucked:
        stroke = replace(stroke, start_cut="perpendicular" if "start" in tucked else stroke.start_cut,
                         end_cut="perpendicular" if "end" in tucked else stroke.end_cut)
    return line, stroke, tucked


CLIP_FREE_MM = 0.3           # a straight stroke's end this close to the outline is free (on a flat line)
CLIP_MIN_DEG = 8.0           # ...and its cut this far off square is clipped rather than turned
CLIP_MAX_DEG = 70.0
CLIP_RAIL_MM = 0.15          # ...its fitted rails meet the cut within this of the end's own corners
CLIP_RAIL_LOOSE = 0.6        # ...or one of them, the other within this share of the stroke's width
CLIP_LINE_MM = 0.1           # ...on the baseline or cap height: within this of the letter's bottom or top
CLIP_SQUARE_MM = 0.7         # square rungs down to this width; then the last pair along the cut line,
CLIP_TIP_MM = 0.45           # ...this long, to the far corner
CLIP_TIP_GAP_MM = 0.05       # ...ending at least this short of where the last square rung meets the cut
CLIP_APEX = 0.5              # an end within this share of its width of another stroke is an apex: left as is
CLIP_ON_EDGE_MM = 0.12       # a free end's cut lies along the outline: its rung's middle is this close to it


def _clipped_ends(stroke: Stroke, line: np.ndarray, boundary) -> list[str]:
    """A straight stroke's free ends cut along a slanted line of the outline (a slanted leg on the
    baseline: an R's or A's foot). Flat lettering clips these instead of turning the stitches to the
    cut: a render review read the turned last rungs as a separate flat strip with a 0.3-0.4 mm step."""
    from shapely.geometry import Point

    out = []
    if len(line) < 2:
        return out
    d = line[-1] - line[0]
    L = float(np.hypot(*d))
    if L < 1e-6:
        return out
    normal = np.array([-d[1], d[0]]) / L
    for end, cut, name in ((0, stroke.start_cut, "start"), (-1, stroke.end_cut, "end")):
        # on the baseline or the cap height: a level cut (an end cut along a curve, such as an R's leg
        # against its bowl, isn't a flat line to clip by)
        if cut != "horizontal" or boundary.distance(Point(line[end])) > CLIP_FREE_MM:
            continue
        c = _cut_dir(cut, normal)
        turn = math.degrees(math.acos(min(1.0, abs(float(np.dot(c, normal))))))
        if CLIP_MIN_DEG <= turn <= CLIP_MAX_DEG:
            out.append(name)
    return out


def _line_hit(p, d, a, b):
    """Where the line through p along d meets the line through a and b (None if parallel)."""
    p, d, a, b = (np.asarray(v, float) for v in (p, d, a, b))
    e = b - a
    den = d[0] * e[1] - d[1] * e[0]
    if abs(den) < 1e-12:
        return None
    s = ((a - p)[0] * e[1] - (a - p)[1] * e[0]) / den
    return p + s * d


def _clip_ends(pairs: list, left: np.ndarray, right: np.ndarray, ends: list[str], boundary=None,
               others=None, sides: dict | None = None) -> list:
    """A straight column's free slanted ends rebuilt with the stitches square to the stroke all the
    way: a square rung where the cut begins (its near corner), and a short square rung at the far
    corner. ES fills between two parallel rungs at that one angle, its edges running along the cut
    and the far rail, so the end lies flat along the outline without the stitches turning. The
    rails are fitted to the middle of the stroke's edges; the corners are where they meet the cut."""
    n = len(left)
    if n < 4 or len(pairs) < 2:
        return pairs
    mid = list(range(n // 4, max(n // 4 + 2, 3 * n // 4 + 1)))

    def fit(pts):
        q = np.asarray(pts, float)
        c = q.mean(axis=0)
        u, s, vt = np.linalg.svd(q - c)
        return c, vt[0]

    lc, ld = fit(left[mid])
    rc, rd = fit(right[mid])
    t = (left[-1] + right[-1]) / 2 - (left[0] + right[0]) / 2
    if np.hypot(*t) < 1e-6:
        return pairs
    t = t / np.hypot(*t)
    nrm = np.array([-t[1], t[0]])
    width = abs(float((rc - lc) @ nrm))

    def rail_hit(c, d, a, b):
        return _line_hit(c, d, a, b)

    out = list(pairs)
    for end in ends:
        k = -1 if end == "end" else 0
        sgn = 1.0 if end == "end" else -1.0
        ca, cb = np.asarray(left[k], float), np.asarray(right[k], float)
        if np.hypot(*(cb - ca)) < 1e-6:
            continue
        if boundary is not None:
            from shapely.geometry import Point

            # the end's cut lies along the outline (a foot on the baseline), not across the letter's
            # inside (an end that meets another stroke, close to the outline only because it's small)
            if boundary.distance(Point((ca + cb) / 2)) > CLIP_ON_EDGE_MM:
                continue
            # ...and on the letter's baseline or cap height, not a level edge inside it (the bottom of
            # an R's counter, where its leg starts)
            bx0, by0, bx1, by1 = boundary.bounds
            y = float((ca[1] + cb[1]) / 2)
            if min(abs(y - by0), abs(y - by1)) > CLIP_LINE_MM:
                continue
        # Not an apex: another stroke meeting this end (an A's legs at its top) keeps the font's shape
        # there as planned.
        if others is not None and not others.is_empty:
            from shapely.geometry import Point

            if others.distance(Point((ca + cb) / 2)) < CLIP_APEX * width:
                continue
        A = rail_hit(lc, ld, ca, cb)          # the left rail meets the cut
        B = rail_hit(rc, rd, ca, cb)          # the right rail meets the cut
        if A is None or B is None:
            continue
        # The fitted rails must be the stroke's own edges at this end: they meet the cut where the
        # end's own corners are (an R's leg whose edge runs into its bowl's curve isn't a straight leg).
        # One side may run into another stroke at this end (an A's right leg at the apex, beside the left
        # leg): that side only has to be roughly where the stroke's edge would be.
        da, db = math.dist(A, ca), math.dist(B, cb)
        if min(da, db) > CLIP_RAIL_MM or max(da, db) > CLIP_RAIL_LOOSE * width:
            continue
        near_left = sgn * float(A @ t) <= sgn * float(B @ t)
        near, far = (A, B) if near_left else (B, A)
        p_near, p_far = sgn * float(near @ t), sgn * float(far @ t)
        if p_far - p_near < 0.05:
            continue

        def rung(p):
            """Square to the stroke at p (along this end): the near corner's rail is past the cut
            there, so that side ends on the cut."""
            centre = lc + t * (sgn * p - float(lc @ t))
            a = _line_hit(centre, nrm, lc, lc + ld)
            b = _line_hit(centre, nrm, rc, rc + rd)
            cut = _line_hit(centre, nrm, ca, cb)
            if a is None or b is None or cut is None:
                return None
            if near_left:
                a = cut
            else:
                b = cut
            return (tuple(a), tuple(b))

        def proj(pr):
            return max(sgn * float(np.asarray(pr[0]) @ t), sgn * float(np.asarray(pr[1]) @ t))

        def square(pr):
            v = np.subtract(pr[1], pr[0])
            return abs(float(v @ t)) / (np.hypot(*v) or 1) < math.sin(math.radians(5))

        body = out[:-1] if end == "end" else out[1:]
        # the turned rungs dropped are this end's own: in the half of the stroke nearest it (a short
        # leg's other end keeps its turn)
        half_way = (sgn * float(((left[0] + right[0]) / 2) @ t) + sgn * float(((left[-1] + right[-1]) / 2) @ t)) / 2
        keep = [pr for pr in body if proj(pr) < p_near - 1e-6
                and (square(pr) or proj(pr) < max(half_way, p_near - 3 * width))]
        if not keep:
            keep = [out[0] if end == "end" else out[-1]]
        first = rung(p_near)
        if first is None:
            continue
        # the near corner's rung is full width: both rails
        first = (tuple(_line_hit(lc + t * (sgn * p_near - float(lc @ t)), nrm, lc, lc + ld)),
                 tuple(_line_hit(lc + t * (sgn * p_near - float(lc @ t)), nrm, rc, rc + rd)))
        # Square rungs down to where the satin is CLIP_SQUARE_MM wide; then the column's last pair lies
        # along the cut itself, CLIP_TIP_MM long, ending at the far corner. So the end's edge is the
        # outline's line (flat on the baseline, as the font is) all the way to the corner; only the
        # last short stitches turn. A square last rung stood the foot's far side off the line: the
        # foot read 9-12 degrees off flat on a 5.75 mm cap line.
        full = float(np.hypot(*np.subtract(first[1], first[0])))
        if full <= CLIP_SQUARE_MM:
            continue
        p_last = p_near + (p_far - p_near) * (1 - CLIP_SQUARE_MM / full)
        last = rung(p_last)
        if last is None:
            continue
        along = (far - near) / (np.hypot(*(far - near)) or 1)
        # The tip pair is CLIP_TIP_MM long, or half the cut on a short one, but never shorter than the
        # stretch of cut the square rungs leave bare allows: art_columns.trim_tips drops end pairs under
        # 0.4 mm as satin points, and dropping this one ended the column on the square rung. A 5.87 mm
        # Futura Condensed A's left foot (0.78 mm cut, 0.39 mm tip) then stood 9.8 deg off the baseline
        # with its outer corner bare.
        cut_len = float(np.hypot(*(far - near)))
        last_on_cut = np.asarray(last[0] if near_left else last[1], float)
        room = float(np.hypot(*(far - last_on_cut))) - CLIP_TIP_GAP_MM
        tip = far - along * max(min(CLIP_TIP_MM, 0.5 * cut_len), min(CLIP_TIP_MM, room))
        final = (tuple(tip), tuple(far)) if near_left else (tuple(far), tuple(tip))
        tail = [first, last, final]
        if boundary is not None:
            rounded = _round_near_corner(first, p_near, p_last, near_left, sgn, t, nrm, lc, ld, rc, rd, rung, boundary)
            if rounded is not None:
                p_top, corner = rounded
                keep = [pr for pr in keep if proj(pr) < p_top - 1e-6] or keep[:1]
                tail = corner + [last, final]
        if sides is not None:
            sides[end] = near_left
        out = keep + tail if end == "end" else tail[::-1] + keep
    return out

CORNER_ROUND_MM = 0.1        # a clipped end's near corner further than this off the outline is rounded
CORNER_ON_MM = 0.03          # ...and a point this close to the outline is on it
CORNER_SEARCH_MM = 1.5       # ...and its rounding is looked for this far along the rail and the cut
CORNER_STEP_MM = 0.01


def _round_near_corner(first, p_near, p_last, near_left, sgn, t, nrm, lc, ld, rc, rd, rung, boundary):
    """A clipped end whose near corner the font rounds (Lato Black's 7's foot): the corner where the
    rail meets the cut stood 0.13 mm2 out past the letter. Three square rungs follow the rounding
    instead: where the near rail leaves it, one halfway with its near end on the outline, and one
    where it meets the cut. All square to the stroke (an end's rungs stay square: turning one tilted
    an A's foot), so the column's near edge runs round the corner in two short chords.
    Returns (where the first of them is, along the stroke; the rungs), or None for a sharp corner."""
    from shapely.geometry import Point

    k = 0 if near_left else 1
    if boundary.distance(Point(first[k])) <= CORNER_ROUND_MM:
        return None

    def full(p):
        c = lc + t * (sgn * p - float(lc @ t))
        a = _line_hit(c, nrm, lc, lc + ld)
        b = _line_hit(c, nrm, rc, rc + rd)
        return None if a is None or b is None else (np.asarray(a, float), np.asarray(b, float))

    steps = np.arange(CORNER_STEP_MM, CORNER_SEARCH_MM, CORNER_STEP_MM)
    p_top = next((p_near - s for s in steps
                  if (r := full(p_near - s)) is not None and boundary.distance(Point(r[k])) <= CORNER_ON_MM), None)
    p_bot = next((p_near + s for s in steps
                  if p_near + s < p_last and (r := rung(p_near + s)) is not None
                  and boundary.distance(Point(r[k])) <= CORNER_ON_MM), None)
    if p_top is None or p_bot is None:
        return None
    mid = full((p_top + p_bot) / 2)
    if mid is None:
        return None
    # the halfway rung's near end: along it, from the far rail, to where the outline is
    far_pt, near_pt = mid[1 - k], mid[k]
    span = float(np.hypot(*(near_pt - far_pt)))
    u = (near_pt - far_pt) / (span or 1)
    hit = None
    for s in np.arange(0.5 * span, span + CORNER_SEARCH_MM, CORNER_STEP_MM):
        q = far_pt + u * s
        if boundary.distance(Point(q)) <= CORNER_ON_MM:
            hit = q
            break
    if hit is None:
        return None
    top = full(p_top)
    mid_pair = (tuple(hit), tuple(far_pt)) if k == 0 else (tuple(far_pt), tuple(hit))
    return p_top, [(tuple(top[0]), tuple(top[1])), mid_pair, rung(p_bot)]


def tuck_order(strokes: list[Stroke], outline: list[np.ndarray], box) -> list[Stroke]:
    """Strokes reordered so each one that tucks an end into another (see _tuck_butting_ends) sews
    before it: the tucked end then lies under that stroke's satin, not on top of it (an N's diagonal
    before its legs). Otherwise the order is kept."""
    from shapely.geometry import LineString, MultiLineString, Point

    boundary = MultiLineString([np.vstack([c, c[:1]]) for c in outline])
    lines = [centreline(s, box, 0.25) for s in strokes]
    before: dict[int, set[int]] = {j: set() for j in range(len(strokes))}
    for i, s in enumerate(strokes):
        if s.smooth or s.closed or len(s.path) != 2:
            continue
        _, _, tucked = _tuck_butting_ends(lines[i], s, boundary)
        for end in tucked:
            p = Point(lines[i][0 if end == "start" else -1])
            others = [(LineString(lines[j]).distance(p), j) for j in range(len(strokes))
                      if j != i and len(lines[j]) >= 2]
            if others:
                before[min(others)[1]].add(i)
    out, placed, busy = [], set(), set()

    def place(j):
        if j in placed or j in busy:
            return
        busy.add(j)
        for i in sorted(before[j]):
            place(i)
        busy.discard(j)
        placed.add(j)
        out.append(strokes[j])

    for j in range(len(strokes)):
        place(j)
    return out


def _simplify(pairs, tol: float):
    """A straight stroke's pairs, keeping only those where an edge bends by more than `tol` (corner
    points in ES): a leg whose end is shaped by the next stroke keeps that shape."""
    def off(p, a, b):
        p, a, b = map(np.asarray, (p, a, b))
        d = b - a
        n = np.hypot(*d)
        return np.hypot(*(p - a)) if n == 0 else abs(d[0] * (p - a)[1] - d[1] * (p - a)[0]) / n

    def stitch(m):
        v = np.subtract(pairs[m][1], pairs[m][0])
        return v / (np.hypot(*v) or 1)

    def mid(m):
        return (np.asarray(pairs[m][0]) + np.asarray(pairs[m][1])) / 2

    def turn_off(m, i, j):
        """Degrees the stitch at m is off a steady turn from i's stitch to j's (by place along)."""
        a, b, p = mid(i), mid(j), mid(m)
        L = np.hypot(*(b - a))
        f = 0.0 if L == 0 else float(np.clip(np.dot(p - a, b - a) / (L * L), 0, 1))
        want = stitch(i) * (1 - f) + stitch(j) * f
        want = want / (np.hypot(*want) or 1)
        return float(np.degrees(np.arccos(np.clip(abs(np.dot(want, stitch(m))), -1, 1))))

    # Also kept: pairs where the stitch turns (a slanted end's angle blending back to square). Dropping
    # them turns the stitches in one step at the end, a fan with open rungs (a K's leg on the baseline).
    keep = {0, len(pairs) - 1}
    stack = [(0, len(pairs) - 1)]
    while stack:
        i, j = stack.pop()
        errs = []
        for m in range(i + 1, j):
            e = max(off(pairs[m][0], pairs[i][0], pairs[j][0]), off(pairs[m][1], pairs[i][1], pairs[j][1])) / tol
            errs.append((max(e, turn_off(m, i, j) / STRAIGHT_TURN_TOL_DEG), m))
        worst, k = 0.0, None
        if errs:
            # The worst pair, with near-equal errors a tie broken by place, not by float noise (P1-27a:
            # along a straight edge every pair is off by the same rounding-level amount, and which one
            # came out worst decided Lato Regular "X" 15 mm's rungs, 14, 13 or 12 of them, on a 1e-12
            # nudge). Of the tied, the one nearest the middle of the span.
            top = max(e for e, _ in errs)
            worst, k = top, min((m for e, m in errs if e >= top - TIE_REL * max(1.0, top)),
                                key=lambda m: (abs(2 * m - i - j), m))
        if k is not None and worst > 1.0:
            keep.add(k)
            stack += [(i, k), (k, j)]
    return [pairs[i] for i in sorted(keep)]


def _extend_ring(pairs: list, overlap: float) -> list:
    """Pairs that carry a closed ring on past its start (pairs[0] == pairs[-1]) by `overlap` mm along
    its centre: the start's pairs again, the last one cut short to the exact length."""
    if overlap <= 0:
        return []
    mids = [np.mean(np.array(p), axis=0) for p in pairs]
    extra, s = [], 0.0
    for k in range(1, len(pairs) - 1):
        step = float(np.hypot(*(mids[k] - mids[k - 1])))
        if s + step >= overlap:
            t = (overlap - s) / (step or 1)
            (l0, r0), (l1, r1) = (np.array(q) for q in pairs[k - 1]), (np.array(q) for q in pairs[k])
            extra.append((tuple(l0 + (l1 - l0) * t), tuple(r0 + (r1 - r0) * t)))
            return extra
        extra.append(pairs[k])
        s += step
    return extra


INTO_OTHER = 0.12            # a ray with this share of its length inside another stroke ran into it
SHORT_END_RAY = 0.5          # a square end's ray shorter than this share of its neighbour's left through the end
SHORT_END_OUTSIDE_MM = 0.2   # ...and is lengthened only if its new end is at most this far off the ink
REGION_REACH = 0.5          # a stroke's area runs on past its ends by this many half widths


def stroke_regions(strokes: list[Stroke], outline: list[np.ndarray], box, spacing: float = DEFAULT_SPACING_MM):
    """Each stroke's rough area: its centreline widened by most of its half width (the centreline's
    distance to the outline, clear of its ends). Used to tell a ray that ran into another stroke from
    one that reached the stroke's own widening edge."""
    from shapely.geometry import LineString, MultiLineString, Point

    boundary = MultiLineString([np.vstack([c, c[:1]]) for c in outline])
    out = []
    for s in strokes:
        line = centreline(s, box, spacing)
        if len(line) < 2:
            out.append(None)
            continue
        mid = line[len(line) // 4: max(len(line) // 4 + 1, 3 * len(line) // 4)]
        half = float(np.median([boundary.distance(Point(q)) for q in mid])) if len(mid) else 0.0
        if half <= 0:
            out.append(None)
            continue
        if not s.closed:
            # A butting stroke's centreline stops at the edge it meets, and a V's legs meet in a point
            # past both: its area runs on past its ends by its half width.
            ext = []
            for a_, b_ in ((line[0], line[1]), (line[-1], line[-2])):
                t = a_ - b_
                ext.append(a_ + t / (np.hypot(*t) or 1) * REGION_REACH * half)
            line = np.vstack([ext[0], line, ext[1]])
        out.append(LineString(line).buffer(0.8 * half))
    return out


def letter_columns(strokes: list[Stroke], outline: list[np.ndarray], box, spacing: float = DEFAULT_SPACING_MM,
                   ring_overlap: float = RING_OVERLAP_MM, butt_overlap: float = BUTT_OVERLAP_MM,
                   seam_overlap: float = 0.0, tuck: bool = False) -> list[Column]:
    """Every stroke's column, each knowing where the letter's other strokes are. seam_overlap: how far
    columns lying side by side reach into each other (flat work; 0 for puff, where it perforates the foam
    twice). tuck (flat work): straight strokes butting another at a slant end square, tucked into it."""
    from shapely.ops import unary_union

    regions = stroke_regions(strokes, outline, box, spacing)
    cols = []
    for k, s in enumerate(strokes):
        rest = [r for j, r in enumerate(regions) if j != k and r is not None]
        cols.append(stroke_column(s, outline, box, spacing, ring_overlap, butt_overlap,
                                  others=unary_union(rest) if rest else None, tuck=tuck))
    return overlap_seams(cols, outline, seam_overlap)


SEAM_TOUCH_MM = 0.15         # a rail point this far inside the outline isn't on it
SEAM_NEAR_MM = 1.5           # ...and this close to another column is on a seam with it


def overlap_seams(cols: list[Column], outline: list[np.ndarray], reach: float) -> list[Column]:
    """Where two columns lie side by side (a dancer's two strokes along the line between them), each
    edge on the seam reaches `reach` into the other, as a butting end does: pull draws each satin in,
    and edges that only meet open a gap. Rail points on the letter's own outline stay put."""
    from shapely.geometry import MultiLineString, Point

    if reach <= 0 or len(cols) < 2:
        return cols
    from shapely.geometry import LineString

    boundary = MultiLineString([np.vstack([c, c[:1]]) for c in outline])
    allp = np.vstack(outline)
    ink = Letter("?", [], outline, (allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max())).glyph()
    shapes = [c.shape() for c in cols]
    mids = [LineString([tuple((np.array(l) + np.array(r)) / 2) for l, r in c.pairs]) if len(c.pairs) >= 2 else None
            for c in cols]
    out = []
    for i, c in enumerate(cols):
        others = [j for j in range(len(cols)) if j != i and mids[j] is not None]
        pairs = []
        last = len(c.pairs) - 1
        for k, (l, r) in enumerate(c.pairs):
            l, r = np.array(l), np.array(r)
            new = []
            for p, q in ((l, r), (r, l)):
                pt = Point(p)
                # an open column's end pairs are its ends: a butting end already reaches in
                if not c.closed and k in (0, last):
                    new.append(tuple(p))
                    continue
                near = [j for j in others if shapes[j].distance(pt) <= SEAM_NEAR_MM]
                if mids[i] is not None and near and boundary.distance(pt) > SEAM_TOUCH_MM:
                    # The seam is where this column's centre and the other's are equally far: find it
                    # along the stitch (from the far rail q out past p), then reach past it.
                    v = (p - q) / (np.hypot(*(p - q)) or 1)
                    j = min(near, key=lambda k: shapes[k].distance(pt))

                    def side(x):
                        return mids[j].distance(Point(x)) - mids[i].distance(Point(x))

                    lo, hi = q + v * 0.05, p + v * SEAM_NEAR_MM
                    if side(lo) > 0 > side(hi):
                        for _ in range(30):
                            m = (lo + hi) / 2
                            lo, hi = (m, hi) if side(m) > 0 else (lo, m)
                        # Only outwards, onto a seam at or past this edge: where the halfway line is
                        # inside the column, the other one butts against it (a T's bar), and its end
                        # already reaches in.
                        cand = lo + v * reach
                        if np.dot(lo - p, v) >= -SEAM_TOUCH_MM and ink.distance(Point(cand)) <= 0.02:
                            p = cand
                new.append(tuple(p))
            pairs.append((new[0], new[1]))
        out.append(Column(pairs=pairs, curve=c.curve, closed=c.closed, ring_end=c.ring_end,
                          overlap_mm=c.overlap_mm))
    return out


def stroke_column(stroke: Stroke, outline: list[np.ndarray], box, spacing: float = DEFAULT_SPACING_MM,
                  ring_overlap: float = RING_OVERLAP_MM, butt_overlap: float = BUTT_OVERLAP_MM,
                  others=None, tuck: bool = False) -> Column:
    """The stroke's column. A slanted end cut that twists the satin (its stitches turning across one
    another as they blend back to square, on a short or tightly curved stroke) is cut square instead;
    any crossing left after that drops the pair that causes it. `others`: the letter's other strokes'
    areas (`stroke_regions`), when known."""
    from dataclasses import replace

    c = _stroke_column(stroke, outline, box, spacing, ring_overlap, butt_overlap, others, tuck)
    if stroke.closed or not _crossed_pairs(c):
        return c
    best = c
    for start, end in ((stroke.start_cut, "perpendicular"), ("perpendicular", stroke.end_cut),
                       ("perpendicular", "perpendicular")):
        if (start, end) == (stroke.start_cut, stroke.end_cut):
            continue
        alt = _stroke_column(replace(stroke, start_cut=start, end_cut=end), outline, box, spacing,
                             ring_overlap, butt_overlap, others, tuck)
        if _crossed_pairs(alt) < _crossed_pairs(best):
            best = alt
        if not _crossed_pairs(best):
            return best
    return _uncross(best)


FREE_END_MM = 0.3            # a centreline end this close to the outline is a free end (a tip)
END_DENSE_SPANS = 2         # within this many pair spacings of an open end, pairs come closer
END_DENSE_STEP_MM = 0.3      # ...this far apart: a tapering tip is trimmed where it gets too thin, not a
                             # whole spacing short of it (a dancer's 2 mm spacing left her arm tips 2 mm short)


def _dense_ends(line: np.ndarray, spacing: float, start: bool = True, end: bool = True) -> np.ndarray:
    """The centreline with extra samples near its start and/or end."""
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
    total = s[-1]
    reach = min(END_DENSE_SPANS * spacing, total / 3)
    if reach <= END_DENSE_STEP_MM or not (start or end):
        return line
    steps = np.arange(END_DENSE_STEP_MM, reach, END_DENSE_STEP_MM)
    extra = np.concatenate([steps if start else [], total - steps if end else []])
    t = np.unique(np.concatenate([s, extra]))
    return np.column_stack([np.interp(t, s, line[:, 0]), np.interp(t, s, line[:, 1])])


def edge_spread(c: Column) -> float:
    """How much farther the column's longer edge runs than its middle, at worst between two pairs
    (1.0: the edges run as far as the middle). EmbroideryStudio spaces a column's stitches evenly
    along its middle, so where the stitches fan (turning to a slanted end) the outer edge's needle
    points are this much farther apart."""
    segs = []
    for (l0, r0), (l1, r1) in zip(c.pairs, c.pairs[1:]):
        m0 = (np.asarray(l0) + np.asarray(r0)) / 2
        m1 = (np.asarray(l1) + np.asarray(r1)) / 2
        mid = float(np.hypot(*(m1 - m0)))
        if mid < SPREAD_MIN_STEP_MM:
            continue
        edge = max(float(np.hypot(*np.subtract(l1, l0))), float(np.hypot(*np.subtract(r1, r0))))
        segs.append((edge / mid, mid))
    # the worst spread kept up over at least SPREAD_SPAN_MM of the column (not one sliver of a segment)
    run = 0.0
    for ratio, mid in sorted(segs, reverse=True):
        run += mid
        if run >= SPREAD_SPAN_MM:
            return max(1.0, ratio)
    return 1.0


SPREAD_MIN_STEP_MM = 0.15     # pairs closer than this along the middle are a cut's end, not a fan
SPREAD_SPAN_MM = 0.5
SPACING_FLOOR_MM = 0.28        # a fanning column's spacing is tightened no further than this


def spacing_for(c: Column, stroke: Stroke | None, spacing_mm: float, floor_mm: float = SPACING_FLOOR_MM) -> float:
    """Satin spacing for a column so its outer edge, where its stitches fan, is no more open than
    `spacing_mm` (never denser than `floor_mm`). Only straight strokes: on a curve EmbroideryStudio
    already spaces at the outside edge (an O's outer edge measured 0.355 mm at 0.38)."""
    if stroke is not None and (stroke.smooth or stroke.closed or len(stroke.path) != 2):
        return spacing_mm
    return round(max(floor_mm, spacing_mm / edge_spread(c)), 2)


def _uncross(c: Column) -> Column:
    """Drop inner pairs whose stitch line crosses a neighbour's, until none do."""
    from shapely.geometry import LineString

    pairs, curve = list(c.pairs), list(c.curve)
    for _ in range(len(pairs)):
        hit = None
        for i in range(len(pairs) - 1):
            a, b = LineString(pairs[i]), LineString(pairs[i + 1])
            if a.length and b.length and a.crosses(b):
                hit = i
                break
        if hit is None or len(pairs) <= 2:
            break
        k = hit + 1 if hit + 1 < len(pairs) - 1 else hit
        if k == 0:
            break
        del pairs[k], curve[k]
    curve[0] = curve[-1] = False
    return Column(pairs=pairs, curve=curve, closed=c.closed, ring_end=c.ring_end, overlap_mm=c.overlap_mm)


def _stroke_column(stroke: Stroke, outline: list[np.ndarray], box, spacing: float = DEFAULT_SPACING_MM,
                   ring_overlap: float = RING_OVERLAP_MM, butt_overlap: float = BUTT_OVERLAP_MM,
                   others=None, tuck: bool = False) -> Column:
    from shapely.geometry import MultiLineString, Point

    boundary = MultiLineString([np.vstack([c, c[:1]]) for c in outline])
    straight = not stroke.smooth and len(stroke.path) == 2 and not stroke.closed
    # Straight strokes are sampled finely to find where their edges bend; most pairs are dropped after.
    step = spacing
    if straight:
        # fine enough to follow a small piece's edge too (a 2 mm dot): at least STRAIGHT_MIN_SAMPLES
        (u0, v0), (u1, v1) = stroke.path
        span = float(np.hypot((u1 - u0) * (box[2] - box[0]), (v1 - v0) * (box[3] - box[1])))
        step = min(STRAIGHT_SAMPLE_MM, max(STRAIGHT_MIN_STEP_MM, span / STRAIGHT_MIN_SAMPLES))
    line = centreline(stroke, box, step)
    if not straight and not stroke.closed and len(line) >= 3:
        # Only free square ends on the outline (a tip); a butting end keeps its pairs.
        free = [cut == "perpendicular" and boundary.distance(Point(line[k])) < FREE_END_MM
                for k, cut in ((0, stroke.start_cut), (-1, stroke.end_cut))]
        line = _dense_ends(line, spacing, *free)
    straight = not stroke.smooth and len(stroke.path) == 2 and not stroke.closed
    tucked = set()
    if tuck and straight and len(line) >= 2:
        line, stroke, tucked = _tuck_butting_ends(line, stroke, boundary)
    n = len(line)
    far = 4 * max(box[2] - box[0], box[3] - box[1])
    tang = np.gradient(line, axis=0)
    if stroke.closed:   # wrap the tangent at the join
        tang[0] = tang[-1] = line[1] - line[-2]
    tang /= np.hypot(*tang.T)[:, None]
    normal = np.column_stack([-tang[:, 1], tang[:, 0]])          # left of the direction of travel
    dirs = [normal[i] for i in range(n)]
    keep = set()
    if not stroke.closed:
        dirs[0] = _cut_dir(stroke.start_cut, normal[0])
        dirs[-1] = _cut_dir(stroke.end_cut, normal[-1])
        keep = {i for i, c in ((0, stroke.start_cut), (n - 1, stroke.end_cut)) if c != "perpendicular"}
        # From a slanted cut, the stitch angle turns gradually to square across the column: a sudden
        # turn makes neighbouring stitches cross, piling thread on one spot.
        s_along = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
        # The turn is spread over enough length that the outer edge's stitches open up no more than
        # BLEND_SPREAD (a wide stroke turning far needs longer: a K's leg turning to the baseline).
        width_est = 2 * float(np.median([boundary.distance(Point(q)) for q in line]))
        for end, cut in ((0, stroke.start_cut), (n - 1, stroke.end_cut)):
            if cut == "perpendicular":
                continue
            turn = float(np.arccos(np.clip(abs(np.dot(dirs[end], normal[end])), -1, 1)))
            blend = min(max(BLEND_FRACTION * (box[3] - box[1]), width_est / 2 * turn / BLEND_SPREAD),
                        s_along[-1] / 2)
            if blend <= 0:
                continue
            for i in range(1, n - 1):
                d = abs(s_along[i] - s_along[end])
                if d >= blend:
                    continue
                t = d / blend
                v = dirs[end] * (1 - t) + normal[i] * t
                dirs[i] = v / (np.hypot(*v) or 1)
    straight = not stroke.smooth and len(stroke.path) == 2 and not stroke.closed
    sides = []
    followed = False          # a straight stroke whose edge follows a curved outline (see _curved_edge)
    rays = {sign: [_ray(boundary, line[i], sign * dirs[i], far) for i in range(n)] for sign in (1, -1)}
    s_line = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
    both = [a + b for a, b in zip(rays[1], rays[-1]) if a is not None and b is not None]
    width = float(np.percentile(both, 25)) if both else far
    if not stroke.closed and both:
        # A slanted end's ray runs along its cut. Where the cut lies along another stroke's edge (a
        # 7's diagonal cut along the top of its bar), the ray runs on through that stroke to the far
        # outline: it's cut back to the width the stroke itself has across the cut.
        for end, cut in ((0, stroke.start_cut), (n - 1, stroke.end_cut)):
            if cut == "perpendicular":
                continue
            cos = max(abs(float(np.dot(dirs[end], normal[end]))), 0.3)
            # the stroke's width next to this end (a tapering stroke is much wider at one end)
            # (twice its nearer side: the other side's rays may run into the stroke the cut lies along)
            near = [2 * min(rays[1][i], rays[-1][i]) for i in (range(1, min(n - 1, 4)) if end == 0 else range(max(1, n - 4), n - 1))
                    if rays[1][i] is not None and rays[-1][i] is not None]
            expect = (float(np.median(near)) if near else width) / 2 / cos
            for sign in (1, -1):
                r = rays[sign][end]
                if r is not None and r > END_RAY_REACH * expect + EDGE_FIT_TOL_MM:
                    rays[sign][end] = expect
    if not stroke.closed and n >= 3:
        # A square end on an outline edge that isn't quite square to the stroke (a swoosh's flat
        # foot): one end ray leaves through that edge after a short way, and the end pair comes out
        # narrow, leaving a wedge bare. It reaches as far as its neighbour instead, but only where
        # that point is still on the ink: a round end (a dot, a head) narrows because it's round, and
        # widening it squares the circle off.
        ink = Letter("?", [], outline, box).glyph()
        for end, nxt, cut in ((0, 1, stroke.start_cut), (n - 1, n - 2, stroke.end_cut)):
            if cut != "perpendicular":
                continue
            for sign in (1, -1):
                r, q = rays[sign][end], rays[sign][nxt]
                if r is not None and q is not None and r < SHORT_END_RAY * q:
                    p = line[end] + sign * dirs[end] * q
                    if ink.distance(Point(p)) <= SHORT_END_OUTSIDE_MM:
                        rays[sign][end] = q
    for sign in (1, -1):
        d = rays[sign]
        behind = np.zeros(n, bool)
        if not stroke.closed:
            # A ray from near an end can land past that end's cut, on the next stroke's edge: a notch.
            # Only near the end: further along, a curved stroke (C) can come back round past its own
            # cut line, and those rays are its real edge.
            for end, t, cut in ((0, tang[0], stroke.start_cut), (n - 1, -tang[-1], stroke.end_cut)):
                if cut == "perpendicular":
                    continue
                c = dirs[end]
                m = t - np.dot(t, c) * c
                m /= np.hypot(*m) or 1
                for i in range(1, n - 1):
                    if abs(s_line[i] - s_line[end]) > CUT_REACH * width:
                        continue
                    # Past the cut, or on it: a ray that reaches the cut line has missed this side's edge.
                    if d[i] is not None and np.dot(line[i] + sign * dirs[i] * d[i] - line[end], m) < CUT_LINE_MM:
                        behind[i] = True
        into = None
        if others is not None:
            from shapely.geometry import LineString

            into = np.zeros(n, bool)
            for i in range(n):
                if d[i] is None or d[i] <= 1e-6:
                    continue
                seg = LineString([tuple(line[i]), tuple(line[i] + sign * dirs[i] * d[i])])
                into[i] = seg.intersection(others).length > INTO_OTHER * seg.length
        butting = set() if stroke.closed else {
            k for k in (0, n - 1) if k in keep and boundary.distance(Point(line[k])) > BUTT_MIN_INSIDE_MM}
        if straight:
            a_ = np.array([np.nan if v is None else v for v in d], float)
            if (_fit_straight_edge(a_, keep, behind, line, sign * np.array(dirs), butting) is None
                    and _curved_edge(a_, keep, behind)):
                followed = True
        sides.append(_fill(d, keep, behind, line, sign * np.array(dirs), OUTLIER_STRAIGHT if straight else OUTLIER,
                           into, clamp=butting))
    left, right = sides
    if not stroke.closed:
        # An end inside the letter butts another stroke. Clicks round to whole pixels (about 0.1 mm),
        # which can leave a hairline slit between the two, and an outline then runs into it: so the
        # end reaches `butt_overlap` into the stroke it meets.
        for end, t in ((0, -tang[0]), (n - 1, tang[-1])):
            mid = (left[end] + right[end]) / 2
            if boundary.distance(Point(mid)) > BUTT_MIN_INSIDE_MM:
                left[end] = left[end] + t * butt_overlap
                right[end] = right[end] + t * butt_overlap
    pairs = [(tuple(left[i]), tuple(right[i])) for i in range(n)]
    straight = not stroke.smooth and len(stroke.path) == 2 and not stroke.closed
    if straight and followed:
        # Its edge follows a curved outline (a round dot or head): pairs at the curve spacing, as curve
        # points, so the rails come out round, not as a polygon of corner points.
        k = max(1, int(round(spacing / STRAIGHT_SAMPLE_MM)))
        # every sample near the ends, where a round end narrows fast (the tips are trimmed finely there)
        idx = sorted(set(range(0, n, k)) | {n - 1} | set(range(min(n, k + 1))) | set(range(max(0, n - k - 1), n)))
        pairs = [pairs[i] for i in idx]
        curve = [False] + [True] * (len(pairs) - 2) + [False]
    elif straight:
        pairs = _simplify(pairs, STRAIGHT_TOLERANCE_MM)
        if tuck:
            clips = _clipped_ends(stroke, line, boundary)
            if clips:
                clip_sides: dict = {}
                pairs = _clip_ends(pairs, np.asarray(left), np.asarray(right), clips, boundary, others, clip_sides)
                # ES sews a column's pairs left, right, left, right... A clipped end sews its stitch along
                # the cut whole (near corner to far corner) only when the near corner is on the side
                # sewn second at that end: the right rail at the column's end, the left at its start.
                # The other way the cut is sewn in two pieces with a V between them: an A's left foot
                # (sewn from its foot) kinked where its right foot (sewn to its foot) lay flat. Swap the
                # rails when that puts more clipped ends the right way, so mirrored legs end alike.
                good = sum(1 for e, nl_ in clip_sides.items() if nl_ == (e == "start"))
                if len(clip_sides) - good > good:
                    pairs = [(r, l) for l, r in pairs]
        curve = [False] * len(pairs)
    else:
        curve = [False] + [True] * (len(pairs) - 2) + [False]
        if stroke.closed:
            pairs[-1] = pairs[0]
            extra = _extend_ring(pairs, ring_overlap)
            if extra:
                # The seam is now mid-column: the closing pair is a curve point, the new last one the end.
                ring_end = len(pairs) - 1
                curve[-1] = True
                pairs += extra
                curve += [True] * (len(extra) - 1) + [False]
                return Column(pairs=pairs, curve=curve, closed=True, ring_end=ring_end, overlap_mm=ring_overlap)
    return Column(pairs=pairs, curve=curve, closed=stroke.closed)


# ---------------------------------------------------------------- words

PULL_IN_SHARE = 0.22        # a satin stitch's end pulls in this share of the stitch's length (cap twill)
PULL_IN_BAND_MM = 0.6       # ends this close to the baseline or cap line are compensated...
PULL_IN_FULL_MM = 0.3       # ...fully within this (a bowl's run can sit 0.2 mm inside the line), fading out beyond
PULL_IN_UPRIGHT_DEG = 35.0  # ...if their stitch is within this of square to the line


def compensate_pull_in(letters: list[Letter], pull_comp_mm: float, share: float = PULL_IN_SHARE) -> int:
    """Flat lettering: a satin stitch that crosses the letter's baseline or cap line (a D's bowl along
    its bottom, an O's or S's bottom, an E's bars) pulls in by about `share` of its length, while a
    stroke's square end on the line (a stem: stitches along the line) doesn't. ES's pull compensation
    is a fixed amount, enough for short stitches only: on a 12.9 mm all-caps word the D's bowl (2.7 mm
    stitches, 0.25 mm compensation, planned 0.2 mm past the stem) sewed short of its stem, which read as
    the stem dipping below the line. At 5.75 mm (0.9 mm stitches) the same plan sewed flush.

    Each such end is pushed outward along its stitch by share x length - pull_comp_mm, fading out over
    PULL_IN_FULL_MM to PULL_IN_BAND_MM from the line. Set on `Column.sew_pairs`; `pairs` keep the font's shape for the
    plan checks. Returns how many ends moved."""
    moved = 0
    up = math.cos(math.radians(PULL_IN_UPRIGHT_DEG))
    for lt in letters:
        gx0, gy0, gx1, gy1 = lt.glyph().bounds
        for col in lt.columns:
            out, changed = [], False
            for a, b in col.pairs:
                a, b = np.asarray(a, float), np.asarray(b, float)
                v = b - a
                L = float(np.hypot(*v))
                # the longer stitch pulls in more too: ext = share x (L + ext) - pull_comp
                ext = (share * L - pull_comp_mm) / (1 - share) if share < 1 else 0.0
                if L < 1e-6 or ext <= 0 or abs(v[1]) / L < up:
                    out.append((tuple(a), tuple(b)))
                    continue
                pts = [a, b]
                for k in (0, 1):
                    p, q = pts[k], pts[1 - k]
                    for line, outward in ((gy0, -1.0), (gy1, 1.0)):
                        d = abs(p[1] - line)
                        # the end on the line's side of its stitch (moving it goes outward, off the letter)
                        if d < PULL_IN_BAND_MM and (p[1] - q[1]) * outward > 0:
                            u = (p - q) / L
                            fade = 1.0 if d <= PULL_IN_FULL_MM else (PULL_IN_BAND_MM - d) / (PULL_IN_BAND_MM - PULL_IN_FULL_MM)
                            pts[k] = p + u * ext * fade
                            moved += 1
                            changed = True
                            break
                out.append((tuple(pts[0]), tuple(pts[1])))
            col.sew_pairs = out if changed else None
    return moved


def sewing_order(letters: list[Letter], order: str = "left_to_right") -> list[Letter]:
    """The letters (left to right as planned) in the order they're sewn. center_out: the letter
    nearest the word's centre, then the ones to its right going outward, then the ones to its left
    going outward (caps: the fabric is pushed out from the middle rather than gathered)."""
    if order == "left_to_right" or len(letters) < 3:
        return list(letters)
    if order != "center_out":
        raise ValueError(f"unknown letter order {order!r}")
    x0, _, x1, _ = word_box(letters)
    mid = (x0 + x1) / 2
    centres = [(lt.glyph().bounds[0] + lt.glyph().bounds[2]) / 2 for lt in letters]
    k = min(range(len(letters)), key=lambda i: abs(centres[i] - mid))
    return [letters[k]] + letters[k + 1:] + letters[:k][::-1]


def word_columns(font_path: str | Path, text: str, height_mm: float, letter_spacing_pct: float | None,
                 strokes: dict[str, list[Stroke]], spacing: float = DEFAULT_SPACING_MM,
                 width_mm: float | None = None, ring_overlap: float = RING_OVERLAP_MM,
                 butt_overlap: float = BUTT_OVERLAP_MM, flat: bool = False) -> list[Letter]:
    """Every letter's columns, the word centred on (0, 0) by its ink box. lat: flat embroidery, not puff
    (slanted butting ends are tucked into the stroke they meet; see letter_columns). Letters advance by the
    font's advance widths plus `letter_spacing_pct` of the height (ES's Letter Spacing). Spaces advance
    only. With `width_mm`, the spacing is instead whatever makes the ink that wide."""
    if width_mm is not None:
        base = word_columns(font_path, text, height_mm, 0, strokes, spacing, None, ring_overlap, butt_overlap, flat)
        x0, _, x1, _ = word_box(base)
        gaps = len(text) - 1
        if gaps < 1:
            raise ValueError("a single letter's width comes from its height, not spacing")
        letter_spacing_pct = (width_mm - (x1 - x0)) / gaps / height_mm * 100
    letters, x = [], 0.0
    gap = (letter_spacing_pct or 0.0) / 100 * height_mm
    for ch in text:
        contours, adv, _ = glyph_outline(font_path, ch, height_mm)
        if ch.isspace() or not contours:
            x += adv + gap
            continue
        if ch not in strokes:
            raise ValueError(f"no strokes for {ch!r}: give its centrelines in the job's columns.strokes")
        moved = [c + [x, 0.0] for c in contours]
        allp = np.vstack(moved)
        box = (allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max())
        sts = tuck_order(strokes[ch], moved, box) if flat else strokes[ch]
        cols = letter_columns(sts, moved, box, spacing, ring_overlap, butt_overlap, tuck=flat)
        letters.append(Letter(ch, cols, moved, box, sts, butt_overlap=butt_overlap))
        x += adv + gap
    if not letters:
        raise ValueError("nothing to stitch")
    return _centre_word(letters)


def _centre_word(letters: list[Letter]) -> list[Letter]:
    """Move the word so its ink box is centred on (0, 0)."""
    x0, y0, x1, y1 = word_box(letters)
    dx, dy = -(x0 + x1) / 2, -(y0 + y1) / 2
    for lt in letters:
        lt.outline = [c + [dx, dy] for c in lt.outline]
        lt.box = (lt.box[0] + dx, lt.box[1] + dy, lt.box[2] + dx, lt.box[3] + dy)
        for c in lt.columns:
            c.pairs = [((l[0] + dx, l[1] + dy), (r[0] + dx, r[1] + dy)) for l, r in c.pairs]
    return letters


SVG_CURVE_STEPS = 16         # points per curved segment of an SVG letter outline


def svg_letter_outlines(svg_path: str | Path, fill: str) -> list[list[np.ndarray]]:
    """Each filled shape of colour `fill` in the SVG as one letter's contours, left to right, in SVG
    units with y up. A logo file can hold the same artwork twice, one copy on top of the other (an
    exporter's hidden layer): identical shapes count once."""
    from svgelements import SVG, Close, Color, Line, Move, Path as SvgPath, Shape

    want = Color(fill).hex.lower()
    seen, letters = set(), []
    for el in SVG.parse(str(svg_path)).elements():
        if not isinstance(el, Shape) or el.fill is None or el.fill.value is None or el.fill.hex.lower() != want:
            continue
        path = SvgPath(el)
        path.reify()
        if not len(path):
            continue
        key = tuple(round(v, 2) for v in path.bbox())
        if key in seen:
            continue
        seen.add(key)
        contours = []
        for sub in path.as_subpaths():
            pts = []
            for seg in SvgPath(sub):
                if isinstance(seg, Move):
                    pts.append((seg.end.x, seg.end.y))
                elif isinstance(seg, (Line, Close)):
                    if seg.end is not None:
                        pts.append((seg.end.x, seg.end.y))
                else:
                    pts += [(seg.point(t).x, seg.point(t).y) for t in np.linspace(0, 1, SVG_CURVE_STEPS + 1)[1:]]
            c = np.array(pts, float)
            c[:, 1] *= -1
            keep = np.concatenate([[True], np.hypot(*np.diff(c, axis=0).T) > 1e-6])   # repeated points
            c = c[keep]
            if len(c) >= 3:
                contours.append(c)
        if contours:
            letters.append(contours)
    letters.sort(key=lambda cs: min(c[:, 0].min() for c in cs))
    return letters


def svg_word_columns(svg_path: str | Path, fill: str, text: str, strokes: dict[str, list[Stroke]],
                     width_mm: float, spacing: float = DEFAULT_SPACING_MM, ring_overlap: float = RING_OVERLAP_MM,
                     butt_overlap: float = BUTT_OVERLAP_MM, auto: bool = True,
                     flat: bool = False) -> tuple[list[Letter], list[str]]:
    """Columns on letters drawn in an SVG (custom letterforms), instead of a font's. Each
    shape of colour `fill` is one letter of `text` (spaces skipped), left to right, scaled together so
    the word's ink is `width_mm` wide. Strokes are in each letter's ink box, so a stroke table measured
    on a similar font fits; letters with none get them worked out from the outline when `auto`.
    Returns the letters, centred on (0, 0), and the characters whose strokes were worked out."""
    chars = [c for c in text if not c.isspace()]
    shapes = svg_letter_outlines(svg_path, fill)
    if len(shapes) != len(chars):
        raise ValueError(f"{Path(svg_path).name} has {len(shapes)} shape(s) filled {fill}, and {text!r} has "
                         f"{len(chars)} letters: they must match one to one")
    x0 = min(c[:, 0].min() for cs in shapes for c in cs)
    x1 = max(c[:, 0].max() for cs in shapes for c in cs)
    k = width_mm / (x1 - x0)
    letters, worked_out = [], []
    for ch, contours in zip(chars, shapes):
        moved = [c * k for c in contours]
        allp = np.vstack(moved)
        box = (allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max())
        sts = strokes.get(ch)
        if sts is None:
            if not auto:
                raise ValueError(f"no strokes for {ch!r}")
            from .autostrokes import letter_strokes

            sts = letter_strokes(moved, box[3] - box[1], overlap_feet=flat)
            worked_out.append(ch)
        if flat:
            sts = tuck_order(sts, moved, box)
        cols = letter_columns(sts, moved, box, spacing, ring_overlap, butt_overlap, tuck=flat)
        letters.append(Letter(ch, cols, moved, box, sts, butt_overlap=butt_overlap))
    return _centre_word(letters), worked_out


def word_box(letters: list[Letter]) -> tuple[float, float, float, float]:
    return (min(lt.box[0] for lt in letters), min(lt.box[1] for lt in letters),
            max(lt.box[2] for lt in letters), max(lt.box[3] for lt in letters))


# ---------------------------------------------------------------- checks (the rest are in checks.py)

def _crossed_pairs(col: Column) -> int:
    """Neighbouring pairs whose stitch lines cross: the satin twists there, sewing a knot of stitches
    on one spot and leaving a gap beside it."""
    from shapely.geometry import LineString

    n = 0
    for (l0, r0), (l1, r1) in zip(col.pairs, col.pairs[1:]):
        a, b = LineString([l0, r0]), LineString([l1, r1])
        if a.length and b.length and a.crosses(b):
            n += 1
    return n


STRAY_MM = 1.0             # a needle point this far from every column is off the letters
SATIN_MIN_MM = 3.0         # a stitch at least this long is satin across a column (puff columns are wider)


# -- split out (M-4 B7): end caps, checks and built-in strokes live in sibling modules, re-exported
# here (the public names stitchpilot uses stay reachable as columns.X). Loaded at the end because
# they import staying names from this module. Relative imports keep the planner self-contained.
from . import builtin_tables  # noqa: E402
from . import checks  # noqa: E402
from . import caps  # noqa: E402

_SPLIT_MODULES = (builtin_tables, checks, caps)


def __getattr__(name):
    """Names moved to the split-out modules (back-compat re-export)."""
    for mod in _SPLIT_MODULES:
        if name in vars(mod):
            return vars(mod)[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
