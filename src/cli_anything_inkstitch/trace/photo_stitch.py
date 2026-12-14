"""Photo stitch (P8-8) and layered thread painting (P8-9): photo -> fills.

A photo has no flat regions to trace, so tone is carried by *thread
coverage*: how much of the fabric a fill's rows hide.  A tatami fill with
rows ``s`` mm apart covers about THREAD_WIDTH_MM / s of its area (the
engine's own render thread, 0.37 mm), and the eye mixes thread and fabric
at viewing distance.  So a pixel's colour is approximated by

    fabric * (1 - c) + thread * c        (linear light)

for one of a few coverage levels ``c``, each level a fill at the row
spacing that gives it.  The pipeline:

1. resample the photo to WORK_MM per pixel at the requested size and blur
   it (BLUR_MM): photo noise otherwise becomes confetti no fill can sew;
2. build the candidate colours -- fabric, plus every (thread, level) mix
   (``photo_stitch``), or, for layered painting, every pair of threads
   stacked at two levels (``paint``, P8-9: two sparse layers crossing at
   different angles mix optically, so two threads make colours neither
   has);
3. give each pixel its nearest candidate (CIE Lab; grayscale compares L*
   only), giving a label map;
4. merge regions too small or thin to sew into the neighbour that looks
   most like them (merge_regions: the P5-3 size rule, nearest-colour
   instead of majority-border);
5. trace every label (image_import.trace_layers: blur + marching
   squares) and write one tatami fill per region, one group per thread,
   underlay off (underlay is extra coverage the tone model does not
   count, and would make the sparse levels read as solid).

Engine contract (CLAUDE.md rule 1) -- every attribute written here is read
by ``lib/elements/fill_stitch.py FillStitch``:

* ``inkstitch:fill_method`` -> ``FillStitch.fill_method``
  (``get_param('fill_method', 'tatami_fill')``, a combo: the value is the
  option id string, not an index);
* ``inkstitch:row_spacing_mm`` -> ``FillStitch.row_spacing``
  (``get_float_param('row_spacing_mm', 0.25)``, mm -> px by the ``_mm``
  suffix in ``lib/elements/element.py get_float_param``);
* ``inkstitch:angle`` -> ``FillStitch.angle`` (degrees, counter-clockwise,
  0 = horizontal; ``math.radians(get_float_param('angle', 0))``);
* ``inkstitch:fill_underlay`` -> ``FillStitch.fill_underlay``
  (``get_boolean_param``: 'true'/'false' strings);
* ``inkstitch:max_stitch_length_mm`` -> ``FillStitch.max_stitch_length``
  (``get_float_param('max_stitch_length_mm', 4)``), 3 mm;
* ``inkstitch:underpath`` -> ``FillStitch.underpath``
  (``get_boolean_param('underpath', True)``), off for sparse levels;
* the thread colour is the path's ``fill`` style
  (``FillStitch.color`` -> ``get_style('fill')``).
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

from lxml import etree

from cli_anything_inkstitch.svg.document import stamp_current_version
from cli_anything_inkstitch.embroidery.coverage import THREAD_WIDTH_MM
from cli_anything_inkstitch.trace.lineart import INKSTITCH_NS, PX_PER_MM, SVG_NS

# Fill stitch length of every tone region (see the region writer).
PHOTO_STITCH_LEN_MM = 3.0

from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS  # noqa: E402,F401  one namespace constant

# Coverage of a 20 x 20 mm tatami square (underlay off, underpath off,
# angle 45, engine defaults otherwise) by its own plan, measured with
# embroidery/coverage.py on the engine's 3.3.0 plan
# (docs/evidence/P8-8/calibrate.py; control: 0.30 mm reads 1.000).  The
# simple model w / s (w = the 0.37 mm render thread) holds to within 0.02
# from 0.4 mm out; denser, rows overlap and it saturates sooner than linear
# interpolation says (0.367 mm measured 0.981 where 0.30/0.40 interpolate
# to 0.936 -- the reason 0.37 is in the table).  With underpath ON the
# sparse end reads higher (2.4 mm: 0.173), the interior travel adding
# thread; sparse photo levels are written with it off.  2.4 mm is the
# sparsest level: past it rows read as separate lines, not a tone (3.2 mm
# measured 0.113).  These are measurements: re-run calibrate.py before
# changing them.
MEASURED_COVERAGE = (          # (row spacing mm, coverage)
    (0.30, 1.000), (0.37, 0.973), (0.40, 0.902), (0.45, 0.802),
    (0.50, 0.722), (0.60, 0.602), (0.80, 0.451), (1.00, 0.361),
    (1.20, 0.301), (1.60, 0.225), (2.00, 0.180), (2.40, 0.149),
)
FULL_SPACING_MM = MEASURED_COVERAGE[0][0]
SPARSEST_SPACING_MM = MEASURED_COVERAGE[-1][0]
MIN_COVERAGE = MEASURED_COVERAGE[-1][1]

WORK_MM = 0.25          # working raster: 4 px per mm (finer than a row)
BLUR_MM = 0.5           # Gaussian sigma before labelling
# Regions smaller than this are merged (P5-3 speck rule).  A region has to
# hold a few rows at the sparsest spacing to show its tone at all: 2.4 mm
# rows in a 1.4 mm^2 region (the engine's Small Fill size) leave it bare.
MIN_AREA_MM2 = 6.0
MIN_WIDTH_MM = 1.0
DEFAULT_LEVELS = 6
SPACING_STEP_MM = 0.05     # row spacings closer than this are one level
DEFAULT_ANGLE = 45.0
# The engine sews a fill under 20 px^2 as a running stitch round its outline
# (lib/elements/fill_stitch.py validation_warnings, SmallShapeWarning,
# ``self.shape.area < 20``): a pinched-off sliver of a region.  Dropped.
SMALL_FILL_PX2 = 20.0
# Layered painting: a stacked pair has to beat the best single thread by
# this much (CIE76) to be chosen.  Unpenalised, the astronaut's mottled
# backdrop became a patchwork of three-thread sparse stacks, each ringed by
# its own edge travel (docs/evidence/P8-9).
LAYER_PENALTY_DE = 4.0
UNDERPATH_MIN_COVERAGE = 0.9   # sparser fills travel round the edge


def spacing_for(coverage: float) -> float:
    """Row spacing (mm) whose measured coverage is `coverage` (interpolated)."""
    c = min(1.0, max(MIN_COVERAGE, coverage))
    pts = MEASURED_COVERAGE
    for (s0, c0), (s1, c1) in itertools.pairwise(pts):
        if c1 <= c <= c0:
            t = 0.0 if c0 == c1 else (c0 - c) / (c0 - c1)
            return round(s0 + t * (s1 - s0), 3)
    return SPARSEST_SPACING_MM


def coverage_levels(n: int, thread=(0, 0, 0), fabric=(255, 255, 255)) -> list[float]:
    """n coverage levels for `thread` on `fabric`, evenly spaced in how
    different they look from the fabric (CIE76 Delta-E of the mix), from
    the sparsest fill to solid.

    Even steps in coverage would not do: lightness is roughly a cube root
    of light, so black on white at 0.17 / 0.45 / 0.72 / 1.0 coverage reads
    as L* 93 / 79 / 60 / 0 -- every mid-to-dark tone of a photo lands on
    one level (seen on the cameraman photo, all shadows one flat black).
    Levels whose row spacings come out within SPACING_STEP_MM of each
    other are merged: the machine cannot sew the difference.
    """
    import numpy as np
    if n < 1:
        raise ValueError("levels must be >= 1")
    if n == 1:
        return [1.0]
    cs = np.linspace(MIN_COVERAGE, 1.0, 400)
    lf = _to_linear(np.asarray(fabric))
    lt = _to_linear(np.asarray(thread))
    flab = _lab_from_linear(lf)
    de = np.linalg.norm(_lab_from_linear(lf[None] * (1 - cs[:, None]) + lt[None] * cs[:, None])
                        - flab, axis=1)
    de = np.maximum.accumulate(de)
    targets = np.linspace(de[0], de[-1], n)
    out = []
    for t in targets:
        c = float(cs[min(len(cs) - 1, int(np.searchsorted(de, t - 1e-9)))])
        if not out or spacing_for(out[-1]) - spacing_for(c) >= SPACING_STEP_MM:
            out.append(round(c, 3))
    if out[-1] != 1.0:
        out[-1] = 1.0
    return out


# ---- colour helpers -------------------------------------------------------------

def _to_linear(rgb):
    import numpy as np
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _to_srgb8(lin):
    import numpy as np
    c = np.clip(np.asarray(lin, dtype=np.float64), 0, 1)
    c = np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055)
    return np.clip(np.round(c * 255), 0, 255).astype(np.uint8)


def _lab_from_linear(lin):
    from cli_anything_inkstitch.trace.image_import import srgb_to_lab
    return srgb_to_lab(_to_srgb8(lin))


def parse_hex(s: str) -> tuple:
    s = s.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        raise ValueError(f"not a #rrggbb colour: {s!r}")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def hex_of(rgb) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(int(v) for v in rgb))


def luminance(rgb) -> float:
    import numpy as np
    return float(_to_linear(np.asarray(rgb)) @ [0.2126, 0.7152, 0.0722])


# ---- data -----------------------------------------------------------------------

@dataclass
class Region:
    thread: int                 # index into PhotoResult.threads
    coverage: float
    spacing_mm: float
    angle: float
    d: str                      # source-px path data (traced)
    area_px: int = 0
    centroid: tuple = (0.0, 0.0)


@dataclass
class PhotoResult:
    size: tuple                         # working raster (w, h) px
    mm_per_px: float
    fabric: tuple
    threads: list                       # rgb, sew order
    levels: list                        # coverage levels, per thread
    regions: list = field(default_factory=list)
    predicted: object = None            # PIL RGB: the candidate colour per pixel
    source: object = None               # PIL RGB: working raster after blur
    specks: int = 0
    layered: bool = False
    snapped: list = field(default_factory=list)   # palette matches


# ---- raster stage ---------------------------------------------------------------

def load_working(image_path, width_mm=None, height_mm=None,
                 work_mm: float = WORK_MM, blur_mm: float = BLUR_MM,
                 gray: bool = False):
    """(PIL RGB image at work_mm per px, blurred; width_mm, height_mm)."""
    from PIL import Image, ImageFilter

    from cli_anything_inkstitch.trace.image_import import load_flat
    rgb, _clear = load_flat(image_path)
    w, h = rgb.size
    if width_mm is None and height_mm is None:
        raise ValueError("one of width_mm/height_mm is required")
    if width_mm is None:
        width_mm = height_mm * w / h
    if height_mm is None:
        height_mm = width_mm * h / w
    W = max(8, round(width_mm / work_mm))
    H = max(8, round(height_mm / work_mm))
    img = rgb.resize((W, H), Image.LANCZOS)
    if gray:
        img = img.convert("L").convert("RGB")
    if blur_mm > 0:
        img = img.filter(ImageFilter.GaussianBlur(blur_mm / work_mm))
    return img, width_mm, height_mm


def pick_threads(img, fabric, n: int, seed: int = 0) -> list:
    """n thread colours for a photo on `fabric`.

    k-means (in Lab, image_import.kmeans_colors) finds the photo's main
    colours, but a cluster centre is a *mix*: the sewn colour is the
    thread at full coverage.  So each centre is pushed out along the
    fabric -> centre line (in linear light) to where the 95th percentile
    of its own pixels sits: that is the colour the cluster needs at
    solid coverage.  Pixels within a few Delta-E of the fabric are left
    out (they sew nothing).
    """
    import numpy as np

    from cli_anything_inkstitch.trace.image_import import kmeans_colors, srgb_to_lab
    arr = np.asarray(img, dtype=np.uint8).reshape(-1, 3)
    lab = srgb_to_lab(arr)
    flab = srgb_to_lab(np.asarray(fabric, dtype=np.uint8))
    keep = np.linalg.norm(lab - flab, axis=1) > 8
    if keep.sum() < n:
        keep[:] = True
    q = (arr[keep] // 4).astype(np.int64)
    key = q[:, 0] * 4096 + q[:, 1] * 64 + q[:, 2]
    uniq, inv, counts = np.unique(key, return_inverse=True, return_counts=True)
    reps = np.zeros((len(uniq), 3))
    np.add.at(reps, inv, arr[keep].astype(np.float64))
    reps /= counts[:, None]
    # sqrt weights: by pixel count the k-means spends every thread on the
    # dominant hue (six browns for a tabby; green eyes, pink nose lost);
    # by unique colour alone it chases noise
    centers = kmeans_colors(srgb_to_lab(reps), np.sqrt(counts.astype(np.float64)), n, seed=seed)
    lbl_u = np.argmin(((srgb_to_lab(reps)[:, None, :] - centers[None]) ** 2).sum(-1), 1)
    lin_f = _to_linear(np.asarray(fabric))
    lin_px = _to_linear(reps)
    out = []
    for j in range(len(centers)):
        sel = lbl_u == j
        if not sel.any():
            continue
        w = counts[sel].astype(np.float64)
        c = np.average(lin_px[sel], axis=0, weights=w) - lin_f
        nn = float(c @ c)
        if nn < 1e-9:
            continue
        t = (lin_px[sel] - lin_f) @ c / nn
        order = np.argsort(t)
        cum = np.cumsum(w[order]) / w.sum()
        tmax = max(1.0, float(t[order][np.searchsorted(cum, 0.95)]))
        thread = np.clip(lin_f + c * tmax, 0, 1)   # out of gamut: clip
        out.append(tuple(int(v) for v in _to_srgb8(thread)))
    # dedupe near-identical threads
    uniq_out = []
    for t in out:
        if all(sum((a - b) ** 2 for a, b in zip(t, u)) > 64 for u in uniq_out):
            uniq_out.append(t)
    return uniq_out


def sew_order(threads, fabric) -> list:
    """Threads in sew order: the one closest to the fabric first, so the
    strongest colour lies on top (and, in layered paint, is the top layer
    the mix model puts there)."""
    fl = luminance(fabric)
    return sorted(threads, key=lambda t: abs(luminance(t) - fl))


def _candidates_single(fabric, threads, levels):
    """[(label colour linear rgb, {thread: coverage})]; label 0 = fabric.
    levels[j]: thread j's coverage levels."""
    import numpy as np
    lf = _to_linear(np.asarray(fabric))
    out = [(lf, {})]
    for j, t in enumerate(threads):
        lt = _to_linear(np.asarray(t))
        for c in levels[j]:
            out.append((lf * (1 - c) + lt * c, {j: c}))
    return out


def _candidates_layered(fabric, threads, levels):
    """Single-thread mixes plus every pair of threads stacked.

    Thread j is sewn before thread k (j < k, sew order), so k lies on top:
    of the light reaching the eye, a share b comes from k, a*(1-b) from j
    and (1-a)*(1-b) from the fabric.  Layers cross at different angles,
    so their rows are independent and the shares multiply.
    """
    import numpy as np
    out = _candidates_single(fabric, threads, levels)
    lf = _to_linear(np.asarray(fabric))
    lin = [_to_linear(np.asarray(t)) for t in threads]
    for j in range(len(threads)):
        for k in range(j + 1, len(threads)):
            for a in levels[j]:
                for b in levels[k]:
                    if a >= 1.0:
                        continue        # a solid bottom layer: nothing shows through
                    col = lf * (1 - a) * (1 - b) + lin[j] * a * (1 - b) + lin[k] * b
                    out.append((col, {j: a, k: b}))
    return out


def label_pixels(img, candidates, gray: bool = False, penalty=None, k: int = 12):
    """Nearest candidate per pixel (Lab; L* only for grayscale). -> int array.

    penalty: per-candidate Delta-E added before choosing (layered painting
    charges a stacked pair LAYER_PENALTY_DE, so two threads are stacked
    only where they match clearly better than one)."""
    import numpy as np
    from scipy.spatial import cKDTree

    from cli_anything_inkstitch.trace.image_import import srgb_to_lab
    cand_lab = np.array([_lab_from_linear(c) for c, _ in candidates])
    px = srgb_to_lab(np.asarray(img, dtype=np.uint8))
    H, W = px.shape[:2]
    if gray:
        cand_lab = cand_lab[:, :1]
        px = px[..., :1]
    tree = cKDTree(cand_lab)
    flat = px.reshape(-1, px.shape[-1])
    if penalty is None or not np.any(penalty):
        _d, idx = tree.query(flat)
        return idx.reshape(H, W)
    k = min(k, len(candidates))
    d, idx = tree.query(flat, k=k)
    d = d.reshape(len(flat), k) + np.asarray(penalty)[idx.reshape(len(flat), k)]
    best = idx.reshape(len(flat), k)[np.arange(len(flat)), np.argmin(d, axis=1)]
    return best.reshape(H, W)


# ---- direction (P8-9 thread painting) -------------------------------------------

def region_angle(gray, mask, fallback: float, min_coherence: float = 0.3) -> float:
    """Stitch angle (engine degrees: CCW, 0 = horizontal) along the image's
    strokes inside `mask`, from the structure tensor; `fallback` where the
    region has no dominant direction (coherence under min_coherence).

    The gradient points across an edge; stitches lie along it, so the
    angle is the gradient's + 90.  Image y runs down and the engine's
    angle counter-clockwise (lib/elements/fill_stitch.py ``angle``), so
    the sign flips.
    """
    import numpy as np
    gy, gx = np.gradient(gray)
    m = mask.astype(bool)
    if m.sum() < 4:
        return fallback
    jxx = float((gx[m] ** 2).sum())
    jyy = float((gy[m] ** 2).sum())
    jxy = float((gx[m] * gy[m]).sum())
    tr = jxx + jyy
    if tr <= 1e-9:
        return fallback
    coh = math.sqrt((jxx - jyy) ** 2 + 4 * jxy ** 2) / tr
    if coh < min_coherence:
        return fallback
    theta_grad = 0.5 * math.atan2(2 * jxy, jxx - jyy)      # image coords
    along = theta_grad + math.pi / 2
    deg = -math.degrees(along)                               # y down -> CCW
    deg = (deg + 90) % 180 - 90
    return round(deg, 1)


# ---- labels -> regions -------------------------------------------------------------

def _trace_component(sub, x0, y0, smooth_px):
    """Outlines of one connected region (bool array at offset x0, y0) as
    absolute ds in source px, one per outer ring with its holes: blur +
    marching squares, as image_import.trace_layers (no corner sharpening:
    a photo has none).  One d per shell, because the blur can pinch a thin
    neck into two shells, and one fill element over two shells is what the
    engine warns "Unconnected" about (lib/elements/fill_stitch.py
    validation_warnings, UnconnectedWarning: a MultiPolygon shape)."""
    import numpy as np
    from PIL import Image, ImageFilter

    from cli_anything_inkstitch.trace.image_import import (
        _rings_d,
        iso_contours,
        nest_rings,
    )
    pad = 2 + int(np.ceil(3 * smooth_px))
    img = Image.fromarray(np.pad(sub.astype(np.uint8) * 255, pad), "L")
    if smooth_px > 0:
        img = img.filter(ImageFilter.GaussianBlur(smooth_px))
    f = np.asarray(img, dtype=np.float64) / 255.0
    ox, oy = x0 - pad, y0 - pad
    rings = [[(x + ox, y + oy) for x, y in r] for r in iso_contours(f)]
    return [_rings_d([shell] + holes) for shell, holes in nest_rings(rings)]


def merge_regions(lbl, dist, min_area_px: float, min_width_px: float,
                  passes: int = 6):
    """Merge regions too small or thin to sew into the neighbour that looks
    most like them.  -> (new label array, number merged).

    The P5-3 rule (image_import.merge_specks) gives a speck the colour most
    of its border has, which is right for a logo -- a speck there is noise
    in a flat colour.  In a photo the neighbours are other tones of the
    same gradient, and majority-of-border cascaded: on the astronaut the
    pink face, made of many small light-tone regions, was absorbed whole
    into the hair's brown.  Here a speck joins the neighbour whose colour
    is nearest (dist[a][b], e.g. Delta-E between candidate mixes), ties
    broken by shared border.  Smallest first; label 0 (fabric) merges too.
    """
    import numpy as np
    from scipy import ndimage
    lbl = np.asarray(lbl).astype(np.int32).copy()
    dist = np.asarray(dist, dtype=np.float64)
    eight = np.ones((3, 3), dtype=bool)
    size = max(1, 2 * round((min_width_px - 1) / 2) + 1)
    square = np.ones((size, size), dtype=bool)
    merged = 0
    for _pass in range(passes):
        cands = []
        for c in np.unique(lbl):
            m = lbl == c
            comp, n = ndimage.label(m, structure=eight)
            if n == 0:
                continue
            areas = np.bincount(comp.ravel())[1:]
            if size > 1:
                opened = ndimage.binary_opening(m, structure=square)
                keeps = np.bincount(comp[opened].ravel(), minlength=n + 1)[1:]
            else:
                keeps = areas
            for j, sl in enumerate(ndimage.find_objects(comp)):
                if sl is None or not (areas[j] < min_area_px or keeps[j] == 0):
                    continue
                grow = (slice(max(0, sl[0].start - 1), sl[0].stop + 1),
                        slice(max(0, sl[1].start - 1), sl[1].stop + 1))
                cands.append((int(areas[j]), int(c), grow, comp[grow] == j + 1))
        if not cands:
            break
        changed = False
        for _area, c, sl, mine in sorted(cands, key=lambda t: t[0]):
            win = lbl[sl]
            mine = mine & (win == c)
            if not mine.any():
                continue
            ring = ndimage.binary_dilation(mine, structure=eight) & ~mine
            around = win[ring]
            around = around[around != c]
            if around.size == 0:
                continue
            labs, counts = np.unique(around, return_counts=True)
            best = min(range(len(labs)), key=lambda i: (dist[c, labs[i]], -counts[i]))
            win[mine] = labs[best]
            merged += 1
            changed = True
        if not changed:
            break
    return lbl, merged


def _trace_label_map(lbl, n_labels, smooth_px=1.0):
    """Trace every connected region of every label >= 1.

    -> [(label, d, area_px, (cx, cy), mask)].  mask is (bbox slice, bool
    sub-mask), for the direction estimate."""
    import numpy as np
    from scipy import ndimage
    eight = np.ones((3, 3), dtype=bool)
    out = []
    for label in range(1, n_labels):
        comp, n = ndimage.label(lbl == label, structure=eight)
        if n == 0:
            continue
        for k, sl in enumerate(ndimage.find_objects(comp), start=1):
            if sl is None:
                continue
            sub = comp[sl] == k
            ds = [d for d in _trace_component(sub, sl[1].start, sl[0].start, smooth_px)
                  if d.strip()]
            if not ds:
                continue
            ys, xs = np.nonzero(sub)
            cent = (float(xs.mean() + sl[1].start), float(ys.mean() + sl[0].start))
            area = int(sub.sum())
            for d in ds:
                out.append((label, d, area // len(ds), cent, (sl, sub)))
    return out


def _route(regions):
    """Greedy nearest-neighbour order of regions by centroid (less travel)."""
    if not regions:
        return []
    left = list(regions)
    left.sort(key=lambda r: (r.centroid[1], r.centroid[0]))
    out = [left.pop(0)]
    while left:
        x, y = out[-1].centroid
        k = min(range(len(left)),
                key=lambda i: (left[i].centroid[0] - x) ** 2 + (left[i].centroid[1] - y) ** 2)
        out.append(left.pop(k))
    return out


def photo_stitch(image_path, width_mm=None, height_mm=None, *, threads=None,
                 n_threads: int = 1, fabric="#ffffff", levels: int = DEFAULT_LEVELS,
                 gray: bool = False, layered: bool = False,
                 angle: float = DEFAULT_ANGLE, follow_direction: bool = False,
                 blur_mm: float = BLUR_MM, work_mm: float = WORK_MM,
                 min_area_mm2: float = MIN_AREA_MM2,
                 min_width_mm: float = MIN_WIDTH_MM,
                 palette_threads=None) -> PhotoResult:
    """Whole pipeline -> PhotoResult (regions in working-raster px).

    gray: compare tone only (grayscale photo stitch, P8-8); threads default
    to black on a light fabric, white on a dark one.  layered: P8-9 --
    allow two threads stacked per pixel, each thread at its own angle.
    follow_direction: P8-9 thread painting -- each region's rows follow
    the photo's strokes (structure tensor), `angle` where it has none.
    """
    import numpy as np
    img, width_mm, height_mm = load_working(image_path, width_mm, height_mm,
                                            work_mm, blur_mm, gray)
    fab = parse_hex(fabric) if isinstance(fabric, str) else tuple(fabric)
    if threads:
        ths = [parse_hex(t) if isinstance(t, str) else tuple(t) for t in threads]
    elif gray:
        ths = [(0, 0, 0)] if luminance(fab) > 0.18 else [(255, 255, 255)]
    else:
        ths = pick_threads(img, fab, n_threads)
    if not ths:
        raise ValueError("no thread colours (is the photo all fabric colour?)")
    snapped = []
    if palette_threads:
        # snap BEFORE the mixes are built: the tone model has to use the
        # colour that will actually be sewn
        from cli_anything_inkstitch.embroidery.thread_match import nearest_threads
        picks = []
        for t, (i, de) in zip(ths, nearest_threads(ths, palette_threads)):
            if i not in [p for p, _ in picks]:
                picks.append((i, de))
                snapped.append(dict(palette_threads[i], source=hex_of(t),
                                    delta_e94=round(de, 2)))
        ths = [parse_hex(palette_threads[i]["hex"]) for i, _ in picks]
    ths = sew_order(ths, fab)
    lv = [coverage_levels(levels, t, fab) for t in ths]
    cands = (_candidates_layered if layered else _candidates_single)(fab, ths, lv)
    penalty = None
    if layered:
        penalty = np.array([LAYER_PENALTY_DE if len(mix) > 1 else 0.0 for _c, mix in cands])
    lab_idx = label_pixels(img, cands, gray=gray, penalty=penalty)
    min_area_px = min_area_mm2 / work_mm ** 2
    min_width_px = min_width_mm / work_mm
    # merge on the candidate map, before splitting by thread: a thread's
    # regions are then unions of whole candidate regions, all sewable
    cand_lab = np.array([_lab_from_linear(c) for c, _ in cands])
    if gray:
        cand_lab = cand_lab[:, :1]
    dist = np.linalg.norm(cand_lab[:, None, :] - cand_lab[None], axis=-1)
    nspk = 0
    if min_area_px > 0 or min_width_px > 0:
        lab_idx, nspk = merge_regions(lab_idx, dist, min_area_px, min_width_px)
    from PIL import Image
    predicted = _to_srgb8(np.stack([c for c, _ in cands])[lab_idx])
    result = PhotoResult(size=img.size, mm_per_px=work_mm, fabric=fab, threads=ths,
                         levels=lv, predicted=Image.fromarray(predicted, "RGB"),
                         source=img, layered=layered, specks=nspk, snapped=snapped)
    gray_arr = np.asarray(img.convert("L"), dtype=np.float64) / 255.0
    nthreads = len(ths)
    # layered: every thread its own row angle, 180/K apart.  The stacking
    # model needs crossing rows: two 0.6 mm layers at 0 and 90 deg render
    # within Delta-E 3.4 of it, the same two both at 45 deg 23.3 -- parallel
    # rows fall between each other instead of covering
    # (docs/evidence/P8-9/stacking.py).  Kept in follow-direction mode too.
    offsets = [j * 180.0 / nthreads if layered else 0.0 for j in range(nthreads)]

    def make(thread, cov, d, area, cent, mask):
        a = angle
        if follow_direction and mask is not None:
            sl, sub = mask
            a = region_angle(gray_arr[sl], sub, a)
        a = (a + offsets[thread] + 90) % 180 - 90
        return Region(thread=thread, coverage=cov, spacing_mm=spacing_for(cov),
                      angle=round(a, 1), d=d, area_px=area, centroid=cent)

    regions = []
    for j in range(nthreads):
        # thread j's level per pixel (0 = none): in single mode a pixel has
        # one thread; in layered mode it can have two, each traced as its
        # own layer
        level_of = {c: i + 1 for i, c in enumerate(lv[j])}
        lut = np.zeros(len(cands), dtype=np.int32)
        for ci, (_c, mix) in enumerate(cands):
            if j in mix:
                lut[ci] = level_of[mix[j]]
        per = lut[lab_idx]
        if layered and (min_area_px > 0 or min_width_px > 0):
            # a thread's own level map is cut up wherever the pixel's
            # partner thread changes, even when this thread's level does
            # not: merge again, by coverage difference (each sparse region
            # is ringed by its own edge travel, so fragments read as
            # outlines).  Small on its own (astronaut, 6 threads: 384 -> 371
            # regions); LAYER_PENALTY_DE did most of it (-> 215)
            covs = np.array([0.0] + list(lv[j]))
            per, n2 = merge_regions(per, np.abs(covs[:, None] - covs[None]),
                                    min_area_px, min_width_px)
            result.specks += n2
        for label, d, area, cent, mask in _trace_label_map(per, 1 + len(lv[j])):
            regions.append(make(j, lv[j][label - 1], d, area, cent, mask))
    ordered = []
    for j in range(nthreads):
        ordered += _route([r for r in regions if r.thread == j])
    result.regions = ordered
    if not ordered:
        raise ValueError("nothing to stitch: the photo matched the fabric everywhere")
    return result


# ---- document -----------------------------------------------------------------------

def build_document(result: PhotoResult, simplify_mm: float = 0.1):
    """PhotoResult -> etree tree in px user units (viewBox = mm * 96/25.4).

    One <g> per thread in sew order; one tatami fill per region.
    """
    from cli_anything_inkstitch.svg.geometry import transform_d
    from cli_anything_inkstitch.trace.image_import import QUANT_PX, simplify_d
    W, H = result.size
    width_mm, height_mm = W * result.mm_per_px, H * result.mm_per_px
    k = result.mm_per_px * PX_PER_MM          # source px -> document px
    out = etree.Element(f"{{{SVG_NS}}}svg", nsmap={
        None: SVG_NS, "inkstitch": INKSTITCH_NS, "inkscape": INKSCAPE_NS,
        "xlink": "http://www.w3.org/1999/xlink"})
    out.set("width", f"{width_mm:g}mm")
    out.set("height", f"{height_mm:g}mm")
    out.set("viewBox", f"0 0 {width_mm * PX_PER_MM:.3f} {height_mm * PX_PER_MM:.3f}")
    meta = etree.SubElement(out, f"{{{SVG_NS}}}metadata")
    stamp_current_version(meta)
    groups = {}
    n = 0
    tol = max(simplify_mm * PX_PER_MM, QUANT_PX * k)
    for r in result.regions:
        g = groups.get(r.thread)
        hexc = hex_of(result.threads[r.thread])
        if g is None:
            g = etree.SubElement(out, f"{{{SVG_NS}}}g")
            g.set("id", f"thread_{r.thread + 1}")
            g.set(f"{{{INKSCAPE_NS}}}label", f"thread {r.thread + 1} {hexc}")
            groups[r.thread] = g
        d = transform_d(r.d, (k, 0, 0, k, 0, 0))
        if simplify_mm > 0:
            fitted, _b, _a = simplify_d(d, tol)
            # a refit can fold a narrow neck over itself, which the engine
            # reports as "Border crosses itself"
            # (lib/elements/fill_stitch.py BorderCrossWarning): keep the
            # traced outline there
            if _valid_area(fitted):
                d = fitted
        pieces = [d] if _valid_area(d) else _repair(d)
        for d in pieces:
            shape = _shape(d)
            if shape is None or shape.area < SMALL_FILL_PX2:
                continue
            n += 1
            _fill_path(g, n, d, hexc, r)
    if n == 0:
        raise ValueError("trace produced no paths")
    return etree.ElementTree(out)


def _fill_path(g, n, d, hexc, r):
    el = etree.SubElement(g, f"{{{SVG_NS}}}path")
    el.set("id", f"photo_{n}")
    el.set("d", d)
    el.set("style", f"fill:{hexc};stroke:none")
    el.set(f"{{{INKSCAPE_NS}}}label",
           f"{hexc} {round(r.coverage * 100)}% @{r.spacing_mm}mm")
    # readers: lib/elements/fill_stitch.py FillStitch (module docstring)
    el.set(f"{{{INKSTITCH_NS}}}fill_method", "tatami_fill")
    el.set(f"{{{INKSTITCH_NS}}}row_spacing_mm", f"{r.spacing_mm:g}")
    el.set(f"{{{INKSTITCH_NS}}}angle", f"{r.angle:g}")
    el.set(f"{{{INKSTITCH_NS}}}fill_underlay", "false")
    # FillStitch.max_stitch_length (get_float_param('max_stitch_length_mm',
    # 4)). Written out since the document is stamped as current (version
    # 4): before, its stale "3" stamp made the engine upgrade every run
    # (lib/update.py _update_to_four), which set 3 mm on each fill. The
    # reviewed photo stitches and paintings (P8-8, P8-9) sewed at 3 mm;
    # keep that, now on purpose.
    el.set(f"{{{INKSTITCH_NS}}}max_stitch_length_mm", f"{PHOTO_STITCH_LEN_MM:g}")
    if r.coverage < UNDERPATH_MIN_COVERAGE:
        # FillStitch.underpath (get_boolean_param('underpath', True)):
        # travel inside the shape is hidden under the rows of a dense fill
        # but lies across the open fabric of a sparse one -- long dark
        # arcs over the cameraman's sky.  Off, the travel follows the
        # outline (lib/stitches/tatami_fill.py build_travel_graph), where
        # the next tone's edge meets it.
        el.set(f"{{{INKSTITCH_NS}}}underpath", "false")


def _shape(d: str):
    """The shape the engine builds from d: first ring the shell, the rest
    holes (as lib/elements/fill_stitch.py ``original_shape``)."""
    from shapely.geometry import Polygon

    from cli_anything_inkstitch.svg.path import split_subpaths
    from cli_anything_inkstitch.svg.path import flatten_path
    rings = [flatten_path(sub, 8) for sub in split_subpaths(d)]
    rings = [r for r in rings if len(r) >= 3]
    if not rings:
        return None
    try:
        return Polygon(rings[0], rings[1:])
    except Exception:  # noqa: BLE001 - degenerate ring
        return None


def _valid_area(d: str) -> bool:
    shape = _shape(d)
    return shape is not None and shape.is_valid and not shape.is_empty


def _repair(d: str) -> list:
    """An invalid outline as valid pieces (shapely buffer(0)), one d each.
    The engine would warn "Border crosses itself" / "Unconnected" (a hole
    outside its shell) on the original: lib/elements/fill_stitch.py
    validation_warnings."""
    shape = _shape(d)
    if shape is None:
        return []
    fixed = shape.buffer(0)
    out = []
    for poly in getattr(fixed, "geoms", [fixed]):
        if poly.geom_type != "Polygon" or poly.is_empty or poly.area <= 0:
            continue
        rings = [list(poly.exterior.coords)[:-1]] + [list(h.coords)[:-1] for h in poly.interiors]
        out.append(" ".join("M " + " L ".join(f"{x:.3f} {y:.3f}" for x, y in r) + " Z"
                            for r in rings))
    return out


def summary(result: PhotoResult) -> dict:
    mm2 = result.mm_per_px ** 2
    threads = []
    for j, t in enumerate(result.threads):
        rs = [r for r in result.regions if r.thread == j]
        by = {}
        for r in rs:
            row = by.setdefault(r.coverage, {"coverage": r.coverage,
                                             "row_spacing_mm": r.spacing_mm,
                                             "regions": 0, "area_mm2": 0.0})
            row["regions"] += 1
            row["area_mm2"] += r.area_px * mm2
        levels = [dict(v, area_mm2=round(v["area_mm2"], 1))
                  for _c, v in sorted(by.items())]
        row = {"group": f"thread_{j + 1}", "color": hex_of(t),
               "coverage_levels": result.levels[j],
               "regions": len(rs), "levels": levels}
        for m in result.snapped:
            if m["hex"].lower() == hex_of(t):
                row["thread"] = {"name": m.get("name"), "number": m.get("number"),
                                 "source_color": m["source"], "delta_e94": m["delta_e94"]}
        threads.append(row)
    return {
        "size_mm": [round(result.size[0] * result.mm_per_px, 2),
                    round(result.size[1] * result.mm_per_px, 2)],
        "fabric": hex_of(result.fabric),
        "layered": result.layered,
        "regions": len(result.regions),
        "specks_merged": result.specks,
        "threads": threads,
    }


def preview_png(result: PhotoResult, out_path, scale: int = 2) -> None:
    """Source (resampled, blurred) | predicted thread-on-fabric mix."""
    from PIL import Image
    a = result.source.convert("RGB")
    b = result.predicted
    W, H = a.size
    sheet = Image.new("RGB", (W * 2 + 8, H), (128, 128, 128))
    sheet.paste(a, (0, 0))
    sheet.paste(b, (W + 8, 0))
    if scale != 1:
        sheet = sheet.resize((sheet.width * scale, sheet.height * scale), Image.NEAREST)
    sheet.save(str(out_path))


# ---- checks against the engine's plan ------------------------------------------------

def visible_on_white(rgb) -> tuple:
    """The colour the engine draws a thread in its stitch-plan render:
    lightness capped at 0.85 so white thread shows on a white page
    (lib/threads/color.py ThreadColor.visible_on_white, used by
    lib/svg/rendering.py for the plan layer).  White comes back #D8D8D8."""
    import colorsys
    h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in rgb))
    return tuple(round(v * 255) for v in colorsys.hls_to_rgb(h, min(l, 0.85), s))


def plan_blocks(svg_path: str, binary: str, threads=None):
    """The engine's stitch plan for svg_path: [{"color", "paths"}] in user units.

    The plan layer carries each thread as the engine *draws* it
    (visible_on_white: any thread lighter than HLS 0.85 is darkened).  Give
    the design's threads and each block gets back the thread it sews: a
    render of white thread on navy otherwise came out light grey, 11 Delta-E
    off (docs/evidence/P9-2m)."""
    from cli_anything_inkstitch.artifact.design_model import (
        _render_plan,
        extract_stitch_blocks,
    )
    blocks = extract_stitch_blocks(_render_plan(binary, svg_path, None))["blocks"]
    out = []
    for b in blocks:
        paths = [p["points"] if isinstance(p, dict) else p for p in b["paths"]]
        color = b.get("color") or "#000000"
        if threads:
            seen = parse_hex(color)
            color = hex_of(min(threads, key=lambda t: sum(
                (a - b) ** 2 for a, b in zip(visible_on_white(t), seen))))
        out.append({"color": color, "paths": paths})
    return out


def render_plan(blocks, size_mm, fabric, px_per_mm: float = 8.0, uu_per_mm: float = PX_PER_MM):
    """The plan drawn as thread on fabric: every stitch section a line
    THREAD_WIDTH_MM wide (the engine's own render thread, the same width
    embroidery/coverage.py measures with), in its block's colour, in sew
    order.  Supersampled 3x and averaged down in *linear* light: an sRGB
    average of black thread and white fabric reads 128 (linear 0.21, not
    0.5) and made every render look a tone darker than the plan is
    (Delta-E 9 against the prediction on the cameraman; 3.6 in linear).
    -> PIL RGB."""
    from PIL import Image, ImageDraw
    ss = 3
    W = round(size_mm[0] * px_per_mm * ss)
    H = round(size_mm[1] * px_per_mm * ss)
    img = Image.new("RGB", (W, H), tuple(fabric))
    dr = ImageDraw.Draw(img)
    k = px_per_mm * ss / uu_per_mm
    wpx = max(1, round(THREAD_WIDTH_MM * px_per_mm * ss))
    r = (wpx - 1) / 2     # PIL ellipse bounds are inclusive: a wpx disc
    for b in blocks:
        col = parse_hex(b["color"]) if isinstance(b["color"], str) else b["color"]
        for path in b["paths"]:
            pts = [(x * k, y * k) for x, y in path]
            if len(pts) >= 2:
                dr.line(pts, fill=col, width=wpx)
            for x, y in pts:
                dr.ellipse([x - r, y - r, x + r, y + r], fill=col)
    import numpy as np
    w, h = W // ss, H // ss
    lin = _to_linear(np.asarray(img))[:h * ss, :w * ss]
    lin = lin.reshape(h, ss, w, ss, 3).mean(axis=(1, 3))
    return Image.fromarray(_to_srgb8(lin), "RGB")


def measure_levels(tree, blocks, uu_per_mm: float = PX_PER_MM, inset_mm: float = 0.6):
    """Measured thread coverage of each (thread, level) in the engine's plan.

    For every photo_* fill, the region shrunk by inset_mm (an outline
    shared with a neighbour is covered by both sides' edge travel) is
    compared with the stitch sections of its own thread colour
    (embroidery/coverage.py coverage_grid, 1 mm cells wholly inside).
    -> [{"color", "target", "row_spacing_mm", "measured", "cells"}].
    """
    from collections import defaultdict

    from cli_anything_inkstitch.embroidery import coverage as cov
    by_color = defaultdict(list)
    for b in blocks:
        by_color[parse_hex(b["color"])].extend(b["paths"])

    def plan_paths(color_hex):
        # the plan carries the colour through the engine's thread model,
        # which can move a channel by one (#a28175 -> #A28174): nearest
        want = parse_hex(color_hex)
        key = min(by_color, key=lambda c: sum((a - b) ** 2 for a, b in zip(c, want)))
        return by_color[key]
    acc = defaultdict(list)
    for el in tree.getroot().iter(f"{{{SVG_NS}}}path"):
        if not (el.get("id") or "").startswith("photo_"):
            continue
        shape = _shape(el.get("d"))
        if shape is None:
            continue
        area = shape.buffer(-inset_mm * uu_per_mm)
        if area.is_empty or area.area < (2 * uu_per_mm) ** 2:
            continue
        color = (el.get("style") or "").split("fill:")[1].split(";")[0].lower()
        spacing = float(el.get(f"{{{INKSTITCH_NS}}}row_spacing_mm"))
        g = cov.coverage_grid(plan_paths(color), area, uu_per_mm, 1.0)
        if g is None:
            continue
        vals = [g.covered[r][c] for r in range(g.rows) for c in range(g.cols)
                if g.inside[r][c] >= 0.999]
        acc[(color, spacing)].extend(vals)
    out = []
    for (color, spacing), vals in sorted(acc.items()):
        if not vals:
            continue
        out.append({"color": color, "row_spacing_mm": spacing,
                    "target": round(_coverage_at(spacing), 3),
                    "measured": round(sum(vals) / len(vals), 3), "cells": len(vals)})
    return out


def _coverage_at(spacing: float) -> float:
    pts = MEASURED_COVERAGE
    if spacing <= pts[0][0]:
        return pts[0][1]
    for (s0, c0), (s1, c1) in itertools.pairwise(pts):
        if s0 <= spacing <= s1:
            return c0 + (spacing - s0) / (s1 - s0) * (c1 - c0)
    return pts[-1][1]


VIEW_BLUR_MM = 1.0   # compare as seen from arm's length: rows blend at ~1 mm


def fidelity(result: PhotoResult, render, view_blur_mm: float = VIEW_BLUR_MM) -> dict:
    """Median CIE76 Delta-E, after a VIEW_BLUR_MM blur in linear light,
    between the source, the prediction (the tone model's thread-on-fabric
    mix) and the render of the engine's plan.

    render_vs_prediction checks the engine sews what the model assumed
    (rows, coverage, travel); prediction_vs_source is what the chosen
    threads and levels can reach at all.  Controls (docs/evidence/P8-8):
    the cameraman in black on white gives 3.5 / 5.8, and the same render
    averaged down in sRGB instead of linear light gave 9.2 -- the bias
    render_plan exists to avoid."""
    import numpy as np
    from scipy.ndimage import gaussian_filter

    from cli_anything_inkstitch.trace.image_import import srgb_to_lab
    W, H = result.size
    R = _to_linear(np.asarray(render.convert("RGB")))
    k = R.shape[1] // W
    R = R[:H * k, :W * k].reshape(H, k, W, k, 3).mean(axis=(1, 3))
    sig = view_blur_mm / result.mm_per_px

    def lab(lin):
        return srgb_to_lab(_to_srgb8(gaussian_filter(lin, (sig, sig, 0))))
    r, p, s = (lab(R), lab(_to_linear(np.asarray(result.predicted))),
               lab(_to_linear(np.asarray(result.source.convert("RGB")))))

    def med(a, b):
        return round(float(np.median(np.linalg.norm(a - b, axis=-1))), 1)
    return {"render_vs_prediction": med(r, p), "render_vs_source": med(r, s),
            "prediction_vs_source": med(p, s), "view_blur_mm": view_blur_mm}
