"""Sfumato (G-7): a photo drawn by thread that wanders.

Where photo stitch fills flat regions and an engraving keeps straight rows,
here each thread is a meandering running stitch: one line that turns and
crosses itself, close together where the picture needs that colour and far
apart where it does not. Several shades laid over each other blend, with no
rows or edges to see. The look is Embird Sfumato Stitch's; the method and code
here are our own.

**From picture to demand.** Each pixel is given a share of every thread so that
threads and bare fabric mix, in linear light (as photo_stitch), to the
picture's colour: non-negative least squares, the shares adding to at most
MAX_COVER (``thread_shares``). Threads sew light to dark, so a later one hides
part of an earlier one; the share asked of an earlier thread is raised for it.

**From demand to a line.** Lines laid at random cover ``c = 1 - exp(-L t)`` of
the fabric, with L the thread length per area and t its width, so a share c
needs ``L = -ln(1 - c) / t`` (less a measured factor, EVENNESS). ``wander`` lays stitches one at a time: from the
needle it tries a fan of directions and lengths, takes the one over the most
demand still unmet (with a liking for smooth turns), and takes what it laid out of the demand. The line so goes
where the picture is dark and stays there for as long as it needs. When nothing
near is left it goes to the nearest place that still wants thread, sewn when
the way is short, else as a jump that is trimmed.

Stitches are MIN_STEP_MM to MAX_STEP_MM long whatever the tone: darkness comes
from more passes, not from shorter stitches, which keeps the needle holes under
about 3 per mm2 in solid areas (dense, but in the range of a narrow satin).

**Engine contract** (CLAUDE.md rule 1), as trace/engrave.py: each unbroken line
is one stroke sewn as a manual stitch, every node a needle point:
``inkstitch:stroke_method="manual_stitch"`` (``lib/elements/stroke.py
Stroke.stroke_method``, ``Stroke._get_paths``) with
``inkstitch:force_lock_stitches="true"`` (``Stroke.to_stitch_groups``: "manual
stitch disables lock stitches unless they force them"). ``fill:none``, the
thread colour the path's ``stroke``.
"""

from __future__ import annotations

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

WORK_MM = 0.4               # demand raster; about one thread
BLUR_MM = 0.4
SMOOTH_MM = 0.4             # and of each thread's share
DEFAULT_THREADS = 6
MAX_COVER = 0.92            # thread share of the darkest place
# Lines that keep clear of each other need less thread than random ones for the
# same cover. Measured: on flat tones the share covered came out right with this
# factor (tests/test_sfumato.py::test_flat_tones_cover_what_they_should); with 1.0
# it was 0.06-0.11 too high.
EVENNESS = 0.72
NEAR_WEIGHT = 0.4           # how much a thread's own nearness to the colour counts
LEAST_DE = 10.0             # threads closer than this (CIE76) are one
MIN_SHARE = 0.10            # under this a thread is left out of a place
STEPS_MM = (1.0, 1.7, 2.6)
MIN_STEP_MM, MAX_STEP_MM = STEPS_MM[0], STEPS_MM[-1]
DIRECTIONS = 24
STRIP_MM = 0.8              # narrowest strip one pass of the line serves
MAX_REACH_MM = 3.0          # and half the widest
WALK_MM = 5.0               # a move this short is sewn; longer is a jump
MIN_PIECE_MM = 8.0          # a line with less thread than this is not sewn
MAX_STITCHES = 60000


@dataclass
class SfumatoResult:
    size: tuple
    mm_per_px: float
    fabric: tuple
    threads: list                           # rgb tuples, sewing order
    pieces_mm: list = field(default_factory=list)   # per thread: list of lines
    coverage: object = None                 # numpy (h, w, n) shares
    source: object = None
    predicted: object = None


def pick_shades(img, fabric, n: int) -> list:
    """Up to n threads: the picture's own main colours (or greys), none nearly
    the same as another (LEAST_DE)."""
    import numpy as np

    from cli_anything_inkstitch.trace.image_import import kmeans_colors, srgb_to_lab
    arr = np.asarray(img, dtype=np.uint8).reshape(-1, 3)
    lab = srgb_to_lab(arr)
    far = np.linalg.norm(lab - srgb_to_lab(np.asarray(fabric, dtype=np.uint8)), axis=1) > 6
    if far.sum() < max(n, 50):
        far[:] = True
    # each 8-level colour once, weighted by the root of its area: a large
    # background must not take every thread
    keys, idx, count = np.unique(arr[far] // 8, axis=0, return_index=True, return_counts=True)
    centres = kmeans_colors(lab[far][idx], np.sqrt(count.astype(float)), min(n, len(keys)))
    near = np.argmin(((lab[far][:, None, :] - centres[None]) ** 2).sum(-1), axis=1)
    kept: list = []
    for j in sorted(range(len(centres)), key=lambda j: -(near == j).sum()):
        if (near == j).any() and all(np.linalg.norm(centres[j] - centres[k]) >= LEAST_DE
                                     for k in kept):
            kept.append(j)
    lin = np.array([_to_linear(arr[far][near == j]).mean(axis=0) for j in kept])
    return [tuple(int(v) for v in c) for c in _to_srgb8(lin)]


def thread_shares(target_lin, fabric, threads, max_cover: float = MAX_COVER, rounds: int = 250):
    """(h, w, n) visible share of each thread, so that fabric and threads mix
    to the picture: least squares with every share >= 0 and their sum at most
    max_cover, by projected gradient. Of the mixes that match alike, the one of
    threads near the colour itself wins (NEAR_WEIGHT): cream thread laid close
    looks smooth where the same tone in a few black lines looks like wire."""
    import numpy as np
    fab = _to_linear(np.array(fabric, dtype=np.uint8))
    A = np.stack([_to_linear(np.array(t, dtype=np.uint8)) - fab for t in threads])   # n x 3
    h, w, _ = target_lin.shape
    b = (target_lin - fab).reshape(-1, 3)
    G = A @ A.T + 1e-4 * np.eye(len(threads))
    seen = np.sqrt(np.clip(target_lin, 0, 1)).reshape(-1, 3)         # about even to the eye
    off_f = ((np.sqrt(fab) - seen) ** 2).sum(axis=1)
    off = np.stack([((np.sqrt(_to_linear(np.array(t, dtype=np.uint8))) - seen) ** 2).sum(axis=1)
                    for t in threads], axis=1)
    Ab = b @ A.T - NEAR_WEIGHT / 2 * (off - off_f[:, None]) - 1e-4
    step = 1.0 / np.linalg.eigvalsh(G)[-1]
    c = np.zeros((h * w, len(threads)))
    y, t = c, 1.0
    for _ in range(rounds):
        new = _project(y - step * (y @ G - Ab), max_cover)
        t2 = (1 + math.sqrt(1 + 4 * t * t)) / 2
        y, c, t = new + (t - 1) / t2 * (new - c), new, t2
    return c.reshape(h, w, -1)


def _project(v, cap: float):
    """Nearest point with every entry >= 0 and the row's sum <= cap."""
    import numpy as np
    out = np.maximum(v, 0.0)
    over = out.sum(axis=1) > cap
    if over.any():
        u = -np.sort(-v[over], axis=1)
        css = np.cumsum(u, axis=1) - cap
        k = np.arange(1, v.shape[1] + 1)
        rho = (u - css / k > 0).sum(axis=1)
        theta = css[np.arange(len(u)), rho - 1] / rho
        out[over] = np.maximum(v[over] - theta[:, None], 0.0)
    return out


def demand(share, hidden_later, thread_mm: float = THREAD_WIDTH_MM):
    """Thread length per area (mm/mm2) that shows `share` after later threads
    have hidden `hidden_later` of what is sewn."""
    import numpy as np
    own = np.clip(share / np.maximum(1 - hidden_later, 0.15), 0, 0.95)
    return np.where(share < MIN_SHARE, 0.0, -EVENNESS * np.log(1 - own) / thread_mm)


def _brushes(work_mm: float) -> list:
    """Round footprints, radius 1..n cells, each adding up to 1: what a point
    of thread takes out of the demand around it."""
    import numpy as np
    out = []
    for r in range(1, int(MAX_REACH_MM / work_mm) + 1):
        yy, xx = np.mgrid[-r:r + 1, -r:r + 1]
        k = np.clip(1.25 - np.hypot(xx, yy) / (r + 0.5), 0, 1)
        out.append(k / k.sum())
    return out


def wander(want, work_mm: float, seed: int = 0) -> list:
    """Demand map (mm of thread per mm2) -> lines of needle points in mm.

    One pass of the line serves a strip 1/demand wide (at least STRIP_MM): in
    a pale area it takes the demand from far to each side, so the next pass
    keeps its distance; in a dark one it takes a part, and the line comes back
    until less than half a pass is missing."""
    import numpy as np
    h, w = want.shape
    rng = np.random.default_rng(seed)
    W, H = w * work_mm, h * work_mm
    brushes = _brushes(work_mm)
    pad = max(int(math.ceil(MAX_STEP_MM / work_mm)), len(brushes)) + 2
    want = np.pad(np.asarray(want, dtype=np.float64), pad)      # no bounds checks below
    left = want.copy()
    unit = np.minimum(want, 1 / STRIP_MM)       # what one pass serves
    per_unit = np.where(want > 0, 1 / np.maximum(unit, 1e-9), 0.0)
    radius = np.where(want > 0, 0.5 / np.maximum(unit, 1e-9) / work_mm, 1.0)
    radius = np.clip(np.rint(radius), 1, len(brushes)).astype(int)

    steps = np.repeat(STEPS_MM, DIRECTIONS)
    angles = np.tile(2 * math.pi * np.arange(DIRECTIONS) / DIRECTIONS, len(STEPS_MM))
    ts = (np.arange(6) + 0.5) / 6
    # the fan turned a little differently each time, so no direction repeats
    fans = []
    for turn in 2 * math.pi / DIRECTIONS * np.arange(5) / 5:
        dx, dy = steps * np.cos(angles + turn), steps * np.sin(angles + turn)
        fans.append((angles + turn, dx, dy, dx[:, None] * ts, dy[:, None] * ts))

    def lay(x0, y0, x1, y1):
        length = math.hypot(x1 - x0, y1 - y0)
        n = max(2, int(length / (work_mm * 0.9)))
        amount = length / n / (work_mm * work_mm)
        for i in range(n):
            t = (i + 0.5) / n
            px = int((x0 + (x1 - x0) * t) / work_mm) + pad
            py = int((y0 + (y1 - y0) * t) / work_mm) + pad
            r = radius[py, px]
            left[py - r:py + r + 1, px - r:px + r + 1] -= amount * brushes[r - 1]

    block = max(1, round(1.2 / work_mm))
    bh, bw = -(-h // block), -(-w // block)

    def nearest(x, y):
        """Where to go on: the closest place still missing half a pass."""
        core = np.clip(left * per_unit, -1, 3)[pad:pad + h, pad:pad + w]
        full = np.pad(core, ((0, bh * block - h), (0, bw * block - w)))
        mean = full.reshape(bh, block, bw, block).mean(axis=(1, 3))
        ys, xs = np.nonzero(mean > 0.5)
        if not len(xs):
            return None
        mx = np.minimum((xs + 0.5) * block * work_mm, W - 1e-6)
        my = np.minimum((ys + 0.5) * block * work_mm, H - 1e-6)
        i = int(np.argmax(mean[ys, xs]) if x is None else
                np.argmin(np.hypot(mx - x, my - y) - 0.4 * mean[ys, xs]))
        return float(mx[i]), float(my[i])

    lines, line, laid, heading = [], [], 0, 0.0
    x = y = None
    while laid < MAX_STITCHES:
        if x is not None:
            fan, fdx, fdy, along_x, along_y = fans[laid % len(fans)]
            ex, ey = x + fdx, y + fdy
            ok = (ex >= 0) & (ey >= 0) & (ex < W) & (ey < H)
            sx = ((x + along_x) / work_mm + pad).astype(int)
            sy = ((y + along_y) / work_mm + pad).astype(int)
            got = np.clip(left[sy, sx] * per_unit[sy, sx], -1.5, 2.5).mean(axis=1)
            turn = np.abs((fan - heading + math.pi) % (2 * math.pi) - math.pi)
            # smooth turns; doubling straight back over itself is last choice
            score = (got * (0.8 + 0.1 * steps) - 1.6 * (turn / math.pi) ** 2
                     - 1.5 * (turn > 2.6) + rng.random(len(steps)) * 0.3)
            i = int(np.argmax(np.where(ok, score, -1e9)))
            if ok[i] and got[i] > 0.4:
                nx, ny = float(ex[i]), float(ey[i])
                lay(x, y, nx, ny)
                line.append((nx, ny))
                x, y, heading = nx, ny, float(fan[i])
                laid += 1
                continue
        go = nearest(x, y)
        if go is None:
            break
        if x is None or math.dist(go, (x, y)) > WALK_MM:
            if line:
                lines.append(line)
            line = [go]
        else:
            n = max(1, math.ceil(math.dist(go, (x, y)) / MAX_STEP_MM))
            line += [(x + (go[0] - x) * k / n, y + (go[1] - y) * k / n) for k in range(1, n + 1)]
            lay(x, y, *go)
            laid += n
        # should the fan find nothing there either, the search must move on
        px, py = int(go[0] / work_mm) + pad, int(go[1] / work_mm) + pad
        left[py - 1:py + 2, px - 1:px + 2] -= 0.3 * unit[py, px]
        x, y = go
    if line:
        lines.append(line)
    lines = [_drop_short(ln) for ln in lines]
    return _order([ln for ln in lines
                   if sum(math.dist(a, b) for a, b in zip(ln, ln[1:])) >= MIN_PIECE_MM])


def _drop_short(line, least: float = 0.4):
    out = [line[0]]
    for p in line[1:]:
        if math.dist(p, out[-1]) >= least:
            out.append(p)
    return out


def _order(lines):
    from cli_anything_inkstitch.trace.engrave import _order_pieces
    return _order_pieces(lines) if len(lines) > 1 else lines


def sfumato(image_path, width_mm=None, height_mm=None, *, threads=None,
            n_threads: int = DEFAULT_THREADS, gray: bool = False, fabric="#ffffff",
            density: float = 1.0, blur_mm: float = BLUR_MM, remove_background: bool = False,
            seed: int = 0, work_mm: float = WORK_MM) -> SfumatoResult:
    """Photo -> SfumatoResult. density scales the thread laid (1 = the tone
    model); remove_background leaves the plain surround bare."""
    import numpy as np
    from PIL import Image
    from scipy.ndimage import gaussian_filter

    from cli_anything_inkstitch.trace.engrave import subject_mask
    from cli_anything_inkstitch.trace.photo_stitch import load_working
    if not 0.4 <= density <= 1.6:
        raise ValueError("density must be 0.4-1.6")
    if not 1 <= n_threads <= 8:
        raise ValueError("1 to 8 threads")
    img, _w, _h = load_working(image_path, width_mm, height_mm, work_mm, blur_mm, gray=gray)
    fab = parse_hex(fabric) if isinstance(fabric, str) else tuple(fabric)
    chosen = [parse_hex(t) if isinstance(t, str) else tuple(t) for t in threads] if threads \
        else pick_shades(img, fab, n_threads)
    if len(chosen) > 8:
        raise ValueError("1 to 8 threads")
    # nearest the fabric first, the strongest contrast on top
    chosen = sorted(dict.fromkeys(chosen), key=lambda t: abs(luminance(t) - luminance(fab)))
    mask = (subject_mask(image_path, img.size, work_mm)[0] if remove_background else None)
    share = thread_shares(_to_linear(np.asarray(img)), fab, chosen)
    # what one line can follow: specks of a shade smaller than that come out
    # as scattered bits of thread
    share = gaussian_filter(share, (SMOOTH_MM / work_mm, SMOOTH_MM / work_mm, 0))
    share = np.where(share < MIN_SHARE, 0.0, share)
    if mask is not None:
        share = share * mask[..., None]
    result = SfumatoResult(size=img.size, mm_per_px=work_mm, fabric=fab, threads=[],
                           source=img.convert("RGB"), coverage=share)
    for i, thr in enumerate(chosen):
        later = share[..., i + 1:].sum(axis=2)
        lines = wander(demand(share[..., i], later) * density, work_mm, seed + i)
        if lines:
            result.threads.append(thr)
            result.pieces_mm.append(lines)
    if not result.threads:
        raise ValueError("nothing to sew: the picture is the fabric's own colour")
    fl = _to_linear(np.array(fab, dtype=np.uint8))
    lin = fl * (1 - share.sum(axis=2, keepdims=True))
    for i, thr in enumerate(chosen):
        lin = lin + share[..., i:i + 1] * _to_linear(np.array(thr, dtype=np.uint8))
    result.predicted = Image.fromarray(_to_srgb8(np.clip(lin, 0, 1)), "RGB")
    return result


def build_document(result: SfumatoResult):
    """One group per thread, one manual-stitch stroke per unbroken line."""
    W, H = (v * result.mm_per_px for v in result.size)
    out = etree.Element(f"{{{SVG_NS}}}svg", nsmap={
        None: SVG_NS, "inkstitch": INKSTITCH_NS, "inkscape": INKSCAPE_NS})
    out.set("width", f"{W:g}mm")
    out.set("height", f"{H:g}mm")
    out.set("viewBox", f"0 0 {W * PX_PER_MM:.3f} {H * PX_PER_MM:.3f}")
    stamp_current_version(etree.SubElement(out, f"{{{SVG_NS}}}metadata"))
    k = PX_PER_MM
    for t, (thr, lines) in enumerate(zip(result.threads, result.pieces_mm), 1):
        hexc = hex_of(thr)
        g = etree.SubElement(out, f"{{{SVG_NS}}}g")
        g.set("id", f"sfumato_{t}")
        g.set(f"{{{INKSCAPE_NS}}}label", f"sfumato {hexc}")
        for i, pts in enumerate(lines, 1):
            el = etree.SubElement(g, f"{{{SVG_NS}}}path")
            el.set("id", f"sfumato_{t}_{i}")
            el.set("d", "M " + " L ".join(f"{x * k:.3f} {y * k:.3f}" for x, y in pts))
            el.set("style", f"fill:none;stroke:{hexc};stroke-width:0.5")
            # readers: module docstring
            el.set(f"{{{INKSTITCH_NS}}}stroke_method", "manual_stitch")
            el.set(f"{{{INKSTITCH_NS}}}force_lock_stitches", "true")
    return etree.ElementTree(out)


def summary(result: SfumatoResult) -> dict:
    import numpy as np
    W, H = (v * result.mm_per_px for v in result.size)
    rows, holes = [], np.zeros((int(H // 2) + 1, int(W // 2) + 1))
    for thr, lines in zip(result.threads, result.pieces_mm):
        rows.append({"thread": hex_of(thr), "lines": len(lines),
                     "stitches": sum(len(ln) - 1 for ln in lines),
                     "thread_m": round(sum(math.dist(a, b) for ln in lines
                                           for a, b in zip(ln, ln[1:])) / 1000, 1)})
        for ln in lines:
            for x, y in ln:
                holes[int(y // 2), int(x // 2)] += 1
    return {"size_mm": [round(W, 2), round(H, 2)], "fabric": hex_of(result.fabric),
            "threads": rows, "stitches": sum(r["stitches"] for r in rows),
            "needle_holes_per_mm2": {"densest": round(float(np.percentile(holes, 99.5)) / 4, 2),
                                     "average": round(float(holes.mean()) / 4, 2)}}


def preview_png(result: SfumatoResult, out_path, scale: int = 2) -> None:
    """Source | predicted thread-on-fabric mix."""
    from cli_anything_inkstitch.trace.photo_stitch import preview_png as _pp
    _pp(result, out_path, scale)
