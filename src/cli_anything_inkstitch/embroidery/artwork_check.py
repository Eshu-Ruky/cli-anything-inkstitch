"""Compare the stitching with the artwork it was made from (`artwork check`).

The other checks judge the stitches on their own terms: density, widths,
coverage of the *document's* shapes (embroidery/coverage.py). None of them can
see that the document itself lost a letter, grew a stray line or sews a part
in the wrong colour, because they never look at the original artwork. This
one draws the thread and lays it over the artwork.

1. The artwork becomes an RGB image and a mask of what should be stitched:
   everything but the background (transparent pixels, else the one colour that
   fills the border). An SVG is drawn with resvg, so no Inkscape is needed.
2. The thread is drawn 0.37 mm wide, the engine's own render thread
   (coverage.THREAD_WIDTH_MM), each stitch in its colour, in sewing order.
3. The artwork is placed on the design: by its page when both are the same
   document, else by the scale and shift with the best overlap (`fit`). Only
   uniform scale and shift: a mirrored, turned or stretched design is a
   mismatch and has to read as one.
4. Whatever differs by more than the tolerance is grouped into spots:
   ``missing`` (artwork with no thread near it), ``extra`` (thread away from
   the artwork, stray travel included) and ``color``.

Good stitching never follows the artwork exactly, so small differences are not
spots. Bare artwork is allowed 0.5 mm. Thread past the artwork is allowed
0.75 mm: pull compensation widens a design on purpose, by 0.4-0.5 mm a side on
a cap or a towel (fabric_presets.FABRICS), and half the thread's own 0.37 mm
lies outside its needle points. A hole of the artwork that sews shut (the
middle of an "e") is a spot however small the bulge that closed it.

``score`` rates the whole from 1 to 10 (see `rate`).

What it cannot tell: how the fabric will pull, whether a stitch direction
looks good, whether the density is right. It compares shapes and colours.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass, field
from pathlib import Path

from cli_anything_inkstitch.embroidery.coverage import THREAD_WIDTH_MM

RES_MM = THREAD_WIDTH_MM / 4       # the thread is exactly 4 pixels wide
MAX_SIDE_PX = 4000                 # a bigger design is compared more coarsely
TOLERANCE_MM = 0.5
EXTRA_TOLERANCE = 1.5              # thread past the artwork gets this many tolerances
BRIDGE_MM = 0.8               # a stitch over this much bare ground is thread between shapes
BRIDGE_END_MM = 0.25          # its two ends may lie this far past an edge
BRIDGE_DEPTH_MM = 0.35        # and this far from any artwork midway, or it only grazes an edge
HOLE_SHUT = 0.9                    # of a hole covered by thread: it reads as closed
MIN_SPOT_MM2 = 0.5
THIN_SHARE = 0.8                   # a shape covered less than this is sewn too thin
CLOSE_MM = 0.25                    # rows up to 0.5 mm of bare fabric apart read as solid
COLOR_DELTA_E = 30.0               # CIE76; a brand thread's nearest match stays under it
BACKGROUND_DELTA_E = 12.0          # JPEG noise around a flat background stays under it
BORDER_SHARE = 0.6                 # of the border one colour must fill to be the background
ART_PX = 2000                      # longest side an SVG is drawn at
FIT_COMP_MM = 0.4 + THREAD_WIDTH_MM / 2     # a usual pull compensation and half the thread
PAGE_IOU_SLACK = 0.02              # keep the page placement unless a fit beats it by this
SAME_SIZE = 0.02                   # a fitted scale this close to 1 is taken as 1

# the score (`rate`)
PASS_SCORE = 8.0
REACH_COST, AREA_COST, SHAPE_COST, EDGE_COST, SPOT_MAX = 25.0, 20.0, 3.0, 6.0, 6.0


@dataclass
class Art:
    rgb: object                    # (h, w, 3) uint8, on white
    mask: object                   # (h, w) bool: should be stitched
    background: tuple | None       # rgb read as background; None = transparency or none
    page_mm: tuple | None = None   # (width, height) when the file states a size


@dataclass
class Placement:
    mm_per_px: float
    x0: float                      # design mm of the artwork's top left corner
    y0: float
    how: str                       # "page" or "fit"
    iou: float


@dataclass
class Result:
    payload: dict
    images: dict = field(repr=False, default_factory=dict)


# ---- artwork -----------------------------------------------------------------

def _svg_page_mm(path: str):
    from lxml import etree

    from cli_anything_inkstitch.svg.units import PIXELS_PER_MM, parse_doc_length_px
    root = etree.parse(path).getroot()
    w, h = (parse_doc_length_px(root.get(k)) for k in ("width", "height"))
    if not w or not h:
        vb = (root.get("viewBox") or "").replace(",", " ").split()
        if len(vb) != 4:
            return None
        w, h = float(vb[2]), float(vb[3])
    return w / PIXELS_PER_MM, h / PIXELS_PER_MM


def load_art(path: str, background: str = "auto") -> Art:
    """Read the artwork (SVG, or any image PIL opens).

    background: "auto", "none" (stitch the whole picture) or "#rrggbb".
    Raises ValueError when the file cannot be read as artwork."""
    import numpy as np
    from PIL import Image, ImageOps, UnidentifiedImageError

    from cli_anything_inkstitch.trace.image_import import _parse_hex, srgb_to_lab
    from cli_anything_inkstitch.trace.raster import paper_with_clear_edge
    page = None
    if Path(path).suffix.lower() in (".svg", ".svgz"):
        import resvg_py
        if Path(path).suffix.lower() == ".svg":
            page = _svg_page_mm(path)
        size = {}
        if page:
            size = ({"width": ART_PX} if page[0] >= page[1] else {"height": ART_PX})
        # dpi: without one resvg reads a width in mm as zero and refuses the file
        img = Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_path=str(path), dpi=96, **size))))
    else:
        try:
            img = ImageOps.exif_transpose(Image.open(str(path)))
        except UnidentifiedImageError as e:
            raise ValueError(f"not an image: {path}") from e
    rgba = np.asarray(img.convert("RGBA"))
    alpha = rgba[..., 3:].astype(np.float32) / 255
    rgb = np.rint(rgba[..., :3] * alpha + 255 * (1 - alpha)).astype(np.uint8)
    solid = rgba[..., 3] >= 128
    border = np.concatenate([a.reshape(-1) for a in
                             (solid[0], solid[-1], solid[:, 0], solid[:, -1])])
    bg = None
    if background == "none":
        mask = solid
    elif background != "auto":
        bg = _parse_hex(background)
    elif paper_with_clear_edge(rgb, ~solid):     # as import-image reads it
        bg = (255, 255, 255)
    elif border.mean() > 1 - BORDER_SHARE:       # opaque up to the edge: look for one colour
        edge = np.concatenate([a.reshape(-1, 3) for a in (rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1])])
        vals, n = np.unique(edge // 8, axis=0, return_counts=True)
        guess = np.median(edge[(edge // 8 == vals[n.argmax()]).all(axis=1)], axis=0)
        near = np.linalg.norm(srgb_to_lab(edge) - srgb_to_lab(guess), axis=-1) < BACKGROUND_DELTA_E
        if near.mean() >= BORDER_SHARE:
            bg = tuple(int(v) for v in guess)
    mask = solid
    if bg is not None:
        mask = solid & (np.linalg.norm(srgb_to_lab(rgb) - srgb_to_lab(np.array(bg)), axis=-1)
                        >= BACKGROUND_DELTA_E)
    if not mask.any():
        raise ValueError("the artwork is all background: nothing in it to compare")
    return Art(rgb, mask, bg, page)


# ---- thread ------------------------------------------------------------------

def _to_grid(pts, x0, y0, res):
    return [((x - x0) / res, (y - y0) / res) for x, y in pts]


def draw_thread(blocks, x0, y0, w, h, res):
    """(h, w) uint8 image: 0 = no thread, n = palette colour n-1 on top.
    blocks: [(palette index, [polyline in mm, ...])] in sewing order."""
    import numpy as np
    from PIL import Image, ImageDraw
    img = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(img)
    width = max(1, round(THREAD_WIDTH_MM / res))
    for n, paths in blocks:
        for p in paths:
            if len(p) >= 2:
                draw.line(_to_grid(p, x0, y0, res), fill=n + 1, width=width)
    return np.asarray(img)


def _dist(mask):
    """Distance (px) of every pixel to the nearest True one; inf when none is."""
    import numpy as np
    from scipy.ndimage import distance_transform_edt
    return distance_transform_edt(~mask) if mask.any() else np.full(mask.shape, np.inf)


def _close(mask, r_px):
    import numpy as np
    k = int(r_px) + 2
    grown = _dist(np.pad(mask, k)) <= r_px
    return (_dist(~grown) > r_px)[k:-k, k:-k] | mask


# ---- placement ---------------------------------------------------------------

def _shrink(mask, w, h):
    import numpy as np
    from PIL import Image
    im = Image.fromarray(mask.astype(np.uint8) * 255).resize((max(1, w), max(1, h)), Image.BOX)
    return np.asarray(im, dtype=np.float32) / 255


def _best_shift(a, t):
    """(overlap score, dx, dy): where `a` sits best on `t`, over every shift.
    The score is intersection over union, for soft masks."""
    import numpy as np
    from scipy.fft import irfft2, next_fast_len, rfft2
    ah, aw = a.shape
    shape = (next_fast_len(t.shape[0] + ah), next_fast_len(t.shape[1] + aw))
    corr = irfft2(rfft2(t, shape) * np.conj(rfft2(a, shape)), shape)
    iy, ix = np.unravel_index(int(corr.argmax()), shape)
    inter = float(corr[iy, ix])
    dy = iy - shape[0] if iy >= t.shape[0] else iy
    dx = ix - shape[1] if ix >= t.shape[1] else ix
    return inter / (float((a * a).sum() + (t * t).sum()) - inter), int(dx), int(dy)


def fit(art_mask, thread, res, x0, y0, sizes=None) -> Placement:
    """Scale and shift with the best overlap of artwork and thread.

    Every shift is scored (FFT), for scales around the ratio of the two
    extents, coarse to fine. Matching extents alone would do for a perfect
    design; one with a part missing has other extents, and must still land
    where it belongs. `sizes`: only these mm-per-pixel values."""
    import numpy as np
    ys, xs = np.nonzero(art_mask)
    ax, ay = int(xs.min()), int(ys.min())
    a = art_mask[ay:ys.max() + 1, ax:xs.max() + 1]
    ty, tx = np.nonzero(thread)
    tw, th = (int(np.ptp(tx)) + 1) * res, (int(np.ptp(ty)) + 1) * res
    best = None

    def run(scales, side):
        nonlocal best
        cell = max(thread.shape) * res / side
        t = _shrink(thread, round(thread.shape[1] * res / cell), round(thread.shape[0] * res / cell))
        cx = thread.shape[1] * res / t.shape[1]
        cy = thread.shape[0] * res / t.shape[0]
        found = None
        for s in scales:
            m = _shrink(a, round(a.shape[1] * s / cx), round(a.shape[0] * s / cy))
            score, dx, dy = _best_shift(m, t)
            if found is None or score > found[0]:
                found = (score, s, x0 + dx * cx, y0 + dy * cy)
        best = found

    if sizes is None:
        ratios = sorted((tw / a.shape[1], th / a.shape[0]))
        lo, hi = ratios[0] / 1.35, ratios[1] * 1.35
        n = max(2, math.ceil(math.log(hi / lo) / math.log(1.02)))
        run([lo * (hi / lo) ** (i / n) for i in range(n + 1)] + ratios, 160)
        run([best[1] * (1 + d / 200) for d in range(-5, 6)], 480)
        run([best[1] * (1 + d / 1000) for d in range(-4, 5)], 960)
    else:
        run(sizes, 960)
    score, s, px, py = best
    return Placement(s, px - ax * s, py - ay * s, "fit", score)


def _place(art: Art, p: Placement, x0, y0, w, h, res):
    """The artwork (rgb, mask) on the design's pixel grid."""
    import numpy as np
    from PIL import Image
    ah, aw = art.mask.shape
    size = (max(1, round(aw * p.mm_per_px / res)), max(1, round(ah * p.mm_per_px / res)))
    at = (round((p.x0 - x0) / res), round((p.y0 - y0) / res))
    rgb = Image.new("RGB", (w, h), (255, 255, 255))
    rgb.paste(Image.fromarray(art.rgb).resize(size, Image.BICUBIC), at)
    mask = Image.new("L", (w, h), 0)
    mask.paste(Image.fromarray(art.mask.astype(np.uint8) * 255).resize(size, Image.BICUBIC), at)
    return np.asarray(rgb), np.asarray(mask) >= 128


# ---- the comparison ----------------------------------------------------------

def _spots(kind, candidates, seeds, reach_px, res, x0, y0, min_mm2):
    """Group a difference into spots. A spot starts where the difference is
    deeper than the tolerance (`seeds`) and takes in the shallower difference
    around it, so its area is the whole hole, not only its middle."""
    import numpy as np
    from scipy.ndimage import find_objects, label
    if not seeds.any():
        return [], np.zeros_like(seeds)
    zone = candidates & (_dist(seeds) <= reach_px + 1)
    lab, _n = label(zone, structure=np.ones((3, 3)))
    seeded = set(np.unique(lab[seeds]).tolist()) - {0}
    out, keep = [], np.zeros_like(seeds)
    for i, sl in enumerate(find_objects(lab), start=1):
        if i not in seeded:
            continue
        part = lab[sl] == i
        area = float(part.sum()) * res * res
        if area < min_mm2:
            continue
        keep[sl] |= part
        ys, xs = np.nonzero(part)
        oy, ox = sl[0].start, sl[1].start
        out.append({"kind": kind, "area_mm2": round(area, 2),
                    "bbox_mm": [round(x0 + (ox + xs.min()) * res, 2),
                                round(y0 + (oy + ys.min()) * res, 2),
                                round(x0 + (ox + xs.max() + 1) * res, 2),
                                round(y0 + (oy + ys.max() + 1) * res, 2)],
                    "_mask": (sl, part)})
    return out, keep


def _shut_holes(want, solid):
    """The holes of the artwork that thread covers (HOLE_SHUT of them)."""
    import numpy as np
    from scipy.ndimage import label
    lab, n = label(~want)
    if n < 2:
        return np.zeros_like(want)
    total = np.bincount(lab.ravel(), minlength=n + 1)
    covered = np.bincount(lab[solid].ravel(), minlength=n + 1)
    shut = covered >= HOLE_SHUT * total
    rim = np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]])
    shut[rim] = shut[0] = False              # open to the outside: not a hole
    return shut[lab]


def _bridges(order, want, d_want, sewn_extra, x0, y0, res):
    """Mask of the thread that single stitches carry over bare ground from one
    piece of artwork to the next, where the gap is too narrow to count as
    "far from the artwork": the threads between two letters. A stitch that only
    reaches past an edge ends on bare ground, so pull compensation is no bridge,
    and one that runs along an edge never gets away from it."""
    import numpy as np
    from PIL import Image, ImageDraw
    h, w = want.shape
    img = Image.new("1", (w, h), 0)
    draw = ImageDraw.Draw(img)
    width = max(1, round(THREAD_WIDTH_MM / res))
    shortest = BRIDGE_MM / res
    near = BRIDGE_END_MM / res
    for _n, paths in order:
        for p in paths:
            q = np.asarray(_to_grid(p, x0, y0, res))
            for k in np.nonzero(np.hypot(*np.diff(q, axis=0).T) >= shortest)[0] if len(q) > 1 else ():
                a, b = q[k], q[k + 1]
                n = int(np.hypot(*(b - a))) + 1
                at = a + (b - a) * np.linspace(0, 1, n + 1)[:, None]
                col = np.clip(at.astype(int), 0, (w - 1, h - 1))
                on = np.nonzero(d_want[col[:, 1], col[:, 0]] <= near)[0]
                for i in np.nonzero(np.diff(on) > shortest - 2 * near)[0]:
                    run = col[on[i]:on[i + 1] + 1]
                    if d_want[run[:, 1], run[:, 0]].max() * res >= BRIDGE_DEPTH_MM:
                        draw.line([tuple(at[on[i]]), tuple(at[on[i + 1]])], fill=1, width=width)
    return np.array(img, dtype=bool) & ~want & ~sewn_extra


def rate(spots, edge_match: float, diagonal_mm: float, art_mm2: float) -> float:
    """1-10: how much the stitches look like the artwork.

    10 less a deduction per spot and one for loose edges. A spot costs by how
    far across the design it reaches (a stray thread covers next to nothing
    and is the first thing one sees), by its share of the artwork, and by how
    much of its own shape it takes: the dot of an "i" is a speck of the design
    and all of the dot. The
    dearest spot counts in full, each further one half as much as the one
    before it, so twenty specks do not outweigh one lost letter.
    PASS_SCORE and the factors: docs/evidence/A-1/README.md."""
    cost = []
    for sp in spots:
        a, b, c, d = sp["bbox_mm"]
        # a long thin sliver along an edge is as big as the square of its
        # area and a little more, not as big as the box around it
        reach = min(math.hypot(c - a, d - b), 6 * math.sqrt(sp["area_mm2"]))
        cost.append(min(SPOT_MAX, REACH_COST * reach / diagonal_mm
                        + AREA_COST * sp["area_mm2"] / art_mm2
                        + SHAPE_COST * sp.get("of_shape", 0)))
    cost.sort(reverse=True)
    lost = sum(c / 2 ** i for i, c in enumerate(cost)) + EDGE_COST * (1 - edge_match)
    return round(max(1.0, 10.0 - lost), 1)


def _hex(rgb) -> str:
    return "#%02x%02x%02x" % tuple(int(v) for v in rgb)


def compare(art: Art, blocks, *, page_origin_mm=None, colors_known: bool = True,
            tolerance_mm: float = TOLERANCE_MM, min_spot_mm2: float = MIN_SPOT_MM2,
            align: str = "auto", _at: Placement | None = None) -> Result:
    """blocks: [{"color": "#rrggbb", "paths": [[(x, y) mm, ...], ...]}] in
    sewing order. page_origin_mm: design mm of the artwork page's top left
    corner when the design is drawn on that same page, else None.
    align: "auto", "page" (never move the artwork) or "fit".

    Pull compensation makes the whole design a little bigger than its artwork.
    A fit of unknown size answers that by enlarging the artwork, and every edge
    inside is then off by twice as much. So a fit that leaves differences is
    tried once more around the same middle, without a usual compensation
    (FIT_COMP_MM a side), and the better one counts."""
    import numpy as np
    from scipy.ndimage import distance_transform_edt, find_objects, label

    from cli_anything_inkstitch.trace.image_import import _parse_hex, srgb_to_lab
    pts = [q for b in blocks for p in b["paths"] for q in p]
    if not pts:
        raise ValueError("the design has no stitches")
    palette = sorted({b["color"].lower() for b in blocks})
    if len(palette) > 254:
        raise ValueError(f"too many thread colours to compare ({len(palette)})")
    order = [(palette.index(b["color"].lower()), b["paths"]) for b in blocks]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    tx0, ty0, tx1, ty1 = min(xs), min(ys), max(xs), max(ys)
    pad = 1.0
    res = max(RES_MM, max(tx1 - tx0, ty1 - ty0) / MAX_SIDE_PX)
    x0, y0 = tx0 - pad, ty0 - pad
    w, h = (math.ceil((b - a + pad) / res) for a, b in ((x0, tx1), (y0, ty1)))
    lut = np.array([(255, 255, 255)] + [_parse_hex(c) for c in palette], dtype=np.uint8)
    # Thread in the background's own colour, sewn where the artwork shows
    # background, looks like the artwork: not a difference, and no help in
    # placing it (a white backdrop sewn under a logo fills the whole page).
    like_bg = np.zeros(len(lut), dtype=bool)
    if colors_known and art.background is not None:
        like_bg = np.linalg.norm(srgb_to_lab(lut) - srgb_to_lab(np.array(art.background)),
                                 axis=-1) < BACKGROUND_DELTA_E
        like_bg[0] = False
    first = draw_thread(order, x0, y0, w, h, res)
    thread = (first > 0) & ~like_bg[first]
    if not thread.any():
        thread = first > 0
    thread = _close(thread, CLOSE_MM / res)

    # -- where the artwork goes
    page = None
    if art.page_mm and page_origin_mm is not None:
        s = art.page_mm[0] / art.mask.shape[1]
        page = Placement(s, *page_origin_mm, "page", 0.0)
        if align == "auto":
            # drawn on the design's own window, plus what falls outside it
            m = _place(art, page, x0, y0, w, h, res)[1]
            inter = float((m & thread).sum())
            total = float(art.mask.sum()) * (s / res) ** 2 + float(thread.sum())
            page.iou = inter / max(total - inter, 1.0)
    if _at is not None:
        place = _at
    elif align == "page":
        if page is None:
            raise ValueError("the artwork has no page in common with the design; "
                             "let it be fitted instead")
        place = page
    else:
        place = fit(art.mask, thread, res, x0, y0)
        if art.page_mm:
            s = art.page_mm[0] / art.mask.shape[1]
            if abs(place.mm_per_px / s - 1) <= SAME_SIZE:
                place = fit(art.mask, thread, res, x0, y0, sizes=[s])
        if align == "auto" and page is not None and page.iou >= place.iou - PAGE_IOU_SLACK:
            place = page
    free = _at is None and place.how == "fit" and not (art.page_mm and abs(
        place.mm_per_px * art.mask.shape[1] / art.page_mm[0] - 1) < 1e-6)

    # -- one grid that holds both
    ay, ax = np.nonzero(art.mask)
    s = place.mm_per_px
    x0 = min(tx0, place.x0 + ax.min() * s) - pad
    y0 = min(ty0, place.y0 + ay.min() * s) - pad
    x1 = max(tx1, place.x0 + (ax.max() + 1) * s) + pad
    y1 = max(ty1, place.y0 + (ay.max() + 1) * s) + pad
    res = max(RES_MM, max(x1 - x0, y1 - y0) / MAX_SIDE_PX)
    w, h = math.ceil((x1 - x0) / res), math.ceil((y1 - y0) / res)
    index = draw_thread(order, x0, y0, w, h, res)
    sewn = index > 0
    rgb, want = _place(art, place, x0, y0, w, h, res)
    if not want.any():
        raise ValueError("nothing is left of the artwork at this size")
    tol = tolerance_mm / res

    d_sewn, near = distance_transform_edt(~sewn, return_indices=True)
    top = lut[index[near[0], near[1]]]             # colour of the nearest thread
    backdrop = like_bg[index] & ~want
    sewn &= ~backdrop
    solid = _close(sewn, CLOSE_MM / res)
    d_want, d_solid = _dist(want), _dist(solid)

    missing, miss_px = _spots("missing", want & ~solid, want & (d_sewn > tol),
                              tol, res, x0, y0, min_spot_mm2)
    far = tol * EXTRA_TOLERANCE
    extra, extra_px = _spots("extra", solid & ~want, (sewn & (d_want > far)) | _shut_holes(want, solid),
                             far, res, x0, y0, min_spot_mm2)
    bridge_px = _bridges([(n, p) for n, p in order if not like_bg[n + 1]], want, d_want,
                         extra_px, x0, y0, res)
    short, bridge_px = _spots("extra", bridge_px, bridge_px, 0, res, x0, y0,
                              BRIDGE_MM * THREAD_WIDTH_MM / 2)
    for sp in short:
        sp["short_thread"] = True
    # colour: judged away from every edge, where art and thread both are solid
    # and the artwork's own antialiasing is out of the way
    wrong, wrong_px, color_match = [], np.zeros_like(want), None
    if colors_known:
        off = np.zeros(want.shape, dtype=np.float32)
        both = want & solid
        off[both] = np.linalg.norm(srgb_to_lab(rgb[both]) - srgb_to_lab(top[both]), axis=-1)
        bad = off > COLOR_DELTA_E
        # the tolerance at a border between two colours: a strip thinner than
        # it is a border sewn a little off, not a wrong colour
        core = _dist(~bad) > far / 2
        wrong, wrong_px = _spots("color", bad, core, far / 2, res, x0, y0, min_spot_mm2)
        color_match = 1 - float(wrong_px.sum()) / max(int(both.sum()), 1)
        for sp in wrong:
            sl, part = sp["_mask"]
            sp["art_color"] = _hex(np.median(rgb[sl][part], axis=0))
            c, n = np.unique(top[sl][part], axis=0, return_counts=True)
            sp["thread_color"] = _hex(c[n.argmax()])

    # how much of its own shape a spot takes: the dot of an "i" is all of it
    shapes, n_shapes = label(want, structure=np.ones((3, 3)))
    sizes = np.bincount(shapes.ravel())
    for sp in missing + wrong:
        sl, part = sp["_mask"]
        ids, n = np.unique(shapes[sl][part], return_counts=True)
        sp["of_shape"] = round(float((n[ids > 0] / sizes[ids[ids > 0]]).max(initial=0.0)), 2)
    # A bold letter sewn as a line: thread is near every point of it, so no
    # point of it is missing, and still it is not that letter.
    bare = want & ~solid & ~miss_px
    share = np.bincount(shapes[bare], minlength=n_shapes + 1) / sizes
    for i, sl in enumerate(find_objects(shapes), start=1):
        area = float(share[i] * sizes[i]) * res * res
        if share[i] <= 1 - THIN_SHARE or area < min_spot_mm2:
            continue
        part = bare[sl] & (shapes[sl] == i)
        miss_px[sl] |= part
        missing.append({"kind": "missing", "thin": True, "area_mm2": round(area, 2),
                        "bbox_mm": [round(x0 + sl[1].start * res, 2), round(y0 + sl[0].start * res, 2),
                                    round(x0 + sl[1].stop * res, 2), round(y0 + sl[0].stop * res, 2)],
                        "of_shape": 1.0, "_mask": (sl, part)})
    shut = _shut_holes(want, solid)
    for sp in extra:
        sl, part = sp["_mask"]
        if (shut[sl] & part).any():
            sp["closed_hole"] = True
            sp["of_shape"] = 0.5          # the letter is still there, only blurred

    # -- how close overall
    def edge(m):
        return m & (_dist(~m) <= 1)
    e_want, e_solid = edge(want), edge(solid)
    to_solid, to_want = _dist(e_solid)[e_want] * res, _dist(e_want)[e_solid] * res

    def f1(a, b):
        return 2 * a * b / (a + b) if a + b else 0.0
    shape_match = f1(float((d_solid[want] <= tol).mean()),
                     float((d_want[solid] <= far).mean()) if solid.any() else 0.0)
    edge_match = f1(float((to_solid <= tolerance_mm * EXTRA_TOLERANCE).mean()),
                    float((to_want <= tolerance_mm * EXTRA_TOLERANCE).mean()) if e_solid.any() else 0.0)
    spots = sorted(missing + extra + short + wrong, key=lambda g: -g["area_mm2"])
    for i, sp in enumerate(spots, start=1):
        sp["n"] = i
    masks = [sp.pop("_mask") for sp in spots]
    placed = {"how": place.how, "x_mm": round(place.x0, 2), "y_mm": round(place.y0, 2),
              "width_mm": round(place.mm_per_px * art.mask.shape[1], 2),
              "height_mm": round(place.mm_per_px * art.mask.shape[0], 2),
              "overlap": round(float((want & solid).sum() / (want | solid).sum()), 3)}
    if art.page_mm:
        placed["scale"] = round(place.mm_per_px * art.mask.shape[1] / art.page_mm[0], 3)
    ys, xs = np.nonzero(want)
    diagonal = math.hypot(np.ptp(xs) + 1, np.ptp(ys) + 1) * res
    score = rate(spots, edge_match, diagonal, float(want.sum()) * res * res)
    payload = {
        "score": score,
        "passed": score >= PASS_SCORE,
        "shape_match": round(100 * shape_match, 1),
        "edge_match": round(100 * edge_match, 1),
        "color_match": None if color_match is None else round(100 * color_match, 1),
        "edge_error_mm": (round(float(np.median(np.concatenate([to_solid, to_want]))), 2)
                          if e_solid.any() else None),
        "spots": spots,
        "counts": {"missing": len(missing), "extra": len(extra) + len(short), "color": len(wrong)},
        "placement": placed,
        "background": None if art.background is None else _hex(art.background),
        "backdrop_sewn_mm2": round(float(backdrop.sum()) * res * res, 1),
        "tolerance_mm": tolerance_mm,
    }
    result = Result(payload, {"rgb": rgb, "want": want, "index": index, "lut": lut,
                            "missing": miss_px, "extra": extra_px, "bridges": bridge_px, "color": wrong_px,
                            "origin": (x0, y0), "res": res, "masks": masks})
    if free and spots:
        smaller = 1 - 2 * FIT_COMP_MM / (max(np.ptp(xs), np.ptp(ys)) * res)
        if smaller > 0.5:
            mx, my = (ax.min() + ax.max() + 1) / 2, (ay.min() + ay.max() + 1) / 2
            at = Placement(s * smaller, place.x0 + mx * s * (1 - smaller),
                           place.y0 + my * s * (1 - smaller), "fit", place.iou)
            other = compare(art, blocks, colors_known=colors_known, tolerance_mm=tolerance_mm,
                            min_spot_mm2=min_spot_mm2, _at=at)
            if other.payload["score"] > score:
                return other
    return result


# ---- picture -----------------------------------------------------------------

MARKS = {"missing": (214, 39, 40), "extra": (31, 90, 220), "color": (240, 140, 0)}


def render(result: Result, out: str, panel_px: int = 900) -> None:
    """Artwork | stitches | differences, side by side, spots numbered."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    im = result.images
    h, w = im["want"].shape
    fabric = (236, 236, 236)
    art = np.where(im["want"][..., None], im["rgb"], np.uint8(fabric[0]))
    sewn = im["lut"].copy()
    sewn[0] = fabric
    sewn = sewn[im["index"]]
    diff = np.full((h, w, 3), 255, dtype=np.uint8)
    diff[im["want"]] = (215, 215, 215)
    diff[im["index"] > 0] = (180, 180, 180)
    for k, rgb in MARKS.items():
        diff[im[k]] = rgb
    diff[im["bridges"]] = MARKS["extra"]
    f = min(panel_px / max(w, h), 4.0)
    size = (max(1, round(w * f)), max(1, round(h * f)))
    font = ImageFont.load_default(18)
    gap, head, foot = 16, 34, 30
    sheet = Image.new("RGB", (3 * size[0] + 4 * gap, size[1] + head + foot), (255, 255, 255))
    draw = ImageDraw.Draw(sheet)
    for i, (title, a) in enumerate((("Artwork", art), ("Stitches", sewn), ("Differences", diff))):
        x = gap + i * (size[0] + gap)
        sheet.paste(Image.fromarray(a).resize(size, Image.LANCZOS if f < 1 else Image.NEAREST), (x, head))
        draw.text((x, 8), title, fill=(0, 0, 0), font=font)
    left = gap + 2 * (size[0] + gap)
    x0, y0 = im["origin"]
    k = f / im["res"]
    for sp in result.payload["spots"][:40]:
        a, b, c, d = sp["bbox_mm"]
        box = [left + (a - x0) * k - 4, head + (b - y0) * k - 4,
               left + (c - x0) * k + 4, head + (d - y0) * k + 4]
        draw.rectangle(box, outline=MARKS[sp["kind"]], width=2)
        draw.text((min(box[2] + 3, sheet.width - 24), max(box[1] - 4, head)), str(sp["n"]),
                  fill=(0, 0, 0), font=font)
    x = left
    for k_, label in (("missing", "missing"), ("extra", "extra thread"), ("color", "wrong colour")):
        draw.rectangle([x, sheet.height - 22, x + 14, sheet.height - 8], fill=MARKS[k_])
        draw.text((x + 20, sheet.height - 27), label, fill=(0, 0, 0), font=font)
        x += 30 + draw.textlength(label, font=font) + 10
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)


# ---- stitches ----------------------------------------------------------------

def file_blocks(path: str):
    """(blocks, colours known) of a machine file. Untrimmed travel is thread
    on the fabric, so it is drawn; a move with the thread cut is not."""
    from cli_anything_inkstitch.embroidery.needle_path import read_pattern, thread_blocks
    pattern = read_pattern(path)
    if pattern is None:
        raise ValueError(f"cannot read the machine file {path}")
    raw = thread_blocks(pattern, Path(path).suffix.lstrip(".").lower())
    blocks = [{"color": b["color"], "paths": [[a, c] for a, c, kind in b["segments"]
                                              if kind != "jump"]} for b in raw]
    return blocks, len(pattern.threadlist) >= len(raw) > 0


def page_origin(art: Art, root):
    """Design mm of the page's top left corner when the artwork's page has the
    design's own size (the design was drawn over it), else None. A picture has
    no size of its own; one with the proportions of the page may be the one the
    page was made from (`document import-image`), so it takes the page's size,
    and `compare` still moves it when it fits better elsewhere."""
    from cli_anything_inkstitch.artifact.design_model import _uu_per_mm
    from cli_anything_inkstitch.svg.units import PIXELS_PER_MM, parse_doc_length_px
    size = [parse_doc_length_px(root.get(k)) for k in ("width", "height")]
    if None in size:
        return None
    if not art.page_mm:
        h, w = art.mask.shape
        mm = size[0] / PIXELS_PER_MM
        if abs(w / h - size[0] / size[1]) > 0.01 * w / h:
            return None
        art.page_mm = (mm, mm * h / w)
    if any(abs(a - b / PIXELS_PER_MM) > 0.01 * a for a, b in zip(art.page_mm, size)):
        return None
    vb = (root.get("viewBox") or "").replace(",", " ").split()
    uu = _uu_per_mm(root)
    return (float(vb[0]) / uu, float(vb[1]) / uu) if len(vb) == 4 else (0.0, 0.0)


def plan_blocks_mm(blocks, root, uu: float, loose=()):
    """The engine's plan (user units) as `compare` takes it: mm, each block in
    its elements' colour. `loose`: threads (a, b) in mm left lying by a
    needle-up move that was not trimmed."""
    from cli_anything_inkstitch.embroidery.simplify import element_color_of, element_colors, norm_hex
    colors = element_colors(root)
    out = []
    loose = list(loose)
    for b in blocks:
        paths = [p["points"] if isinstance(p, dict) else p for p in b["paths"]]
        # the plan draws white and other light thread darker
        color = norm_hex(b["color"]) or b["color"]
        mm = [[(x / uu, y / uu) for x, y in p] for p in paths]
        ends = {(round(p[-1][0], 3), round(p[-1][1], 3)) for p in mm}
        mm += [list(t) for t in loose if (round(t[0][0], 3), round(t[0][1], 3)) in ends]
        out.append({"color": element_color_of(color, colors), "paths": mm})
    return out


def project_blocks(project_file: str, root, binary_override=None):
    """The blocks of a project's plan, untrimmed threads included."""
    from cli_anything_inkstitch.artifact.design_model import _uu_per_mm, stitch_sequence
    uu = _uu_per_mm(root)
    blocks = stitch_sequence(project_file, binary_override=binary_override)["blocks"]
    loose = [((j[0] / uu, j[1] / uu), (j[2] / uu, j[3] / uu)) for b in blocks
             for j, cut in zip(b.get("jumps") or [], b.get("jumps_cut") or []) if not cut]
    return plan_blocks_mm(blocks, root, uu, loose)


def name_elements(spots, root) -> None:
    """Add `elements` to each spot: up to three ids whose box holds its
    middle, smallest first. A place to start looking, not a verdict."""
    from cli_anything_inkstitch.artifact.design_model import _uu_per_mm
    from cli_anything_inkstitch.svg.elements import design_elements
    from cli_anything_inkstitch.svg.geometry import element_bbox_in_root
    uu = _uu_per_mm(root)
    boxes = []
    for el in design_elements(root.getroottree()):
        bb = element_bbox_in_root(el)[0]
        if bb is not None and el.get("id"):
            boxes.append((bb, el.get("id")))
    for sp in spots:
        a, b, c, d = sp["bbox_mm"]
        x, y = (a + c) / 2 * uu, (b + d) / 2 * uu
        hit = sorted(((bb[2] - bb[0]) * (bb[3] - bb[1]), i) for bb, i in boxes
                     if bb[0] - uu <= x <= bb[2] + uu and bb[1] - uu <= y <= bb[3] + uu)
        sp["elements"] = [i for _area, i in hit[:3]]
