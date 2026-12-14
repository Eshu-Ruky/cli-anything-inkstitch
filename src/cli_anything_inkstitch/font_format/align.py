"""Baseline and spacing alignment for a font built from separate letter files (P6-7).

Letters digitized one file at a time carry no shared baseline or spacing: each
file sits wherever its author put it. This module reads the glyph geometry of
an Ink/Stitch font directory and sets, per glyph, the two things the engine
lays text out by:

* vertical position against the font's single ``baseline`` guide, and
* left side bearing, advance width and kerning pairs.

Engine readers (lib/lettering/glyph.py Glyph, lib/lettering/font.py Font):

* ``Glyph._process_group`` copies every path out of its ``GlyphLayer-<char>``
  group with the nested transforms applied (``get_correction_transform``), so a
  ``translate`` on the layer moves the glyph.
* ``Glyph._process_baseline`` reads the guide labelled ``baseline``
  (lib/svg/guides.py InkscapeGuide: y = page height - position y) and
  ``_move_to_origin`` translates by ``-baseline``: every glyph's y is measured
  from that one guide.
* ``Glyph._process_bbox``: ``min_x`` = left edge of the paths that are not
  command connectors (``inkscape:connection-end``).
* ``Font._render_glyph``: after the first glyph of a line the glyph's left
  edge lands at ``pen + min_x - kerning`` and the pen then moves by
  ``horiz_adv_x[char]`` (else ``horiz_adv_x_default``, else ``width + min_x``)
  ``- min_x``. So min_x is the left side bearing, horiz_adv_x the advance, and
  ``kerning_pairs["a b"]`` (legacy ``"ab"``) is subtracted between a and b.
* ``Font.word_spacing`` = font.json ``horiz_adv_x_space`` (default 20).

How each letter is placed vertically is typographic, not an engine fact: the
rule tables below say which edge of a letter sits on which line (a flat foot on
the baseline, a flat top on the cap or x-height line, a round letter centred on
its band, a descender hung from the x-height). Every height they use is
measured from the font's own letters, so nothing assumes a proportion.

Spacing: every glyph gets the same gap between bounding boxes, then a kerning
pair closes a fraction of the extra room two facing profiles leave (A|V, T|o).
The gap per cap height, word space per cap height and kerning closure are
medians measured over the engine's shipped fonts
(docs/evidence/P6-7/mine_shipped_spacing.py); re-run it before changing them.
"""

from __future__ import annotations

import math
import re
import statistics
import unicodedata
from dataclasses import dataclass, field


from cli_anything_inkstitch.svg.attrs import SVG_NS  # noqa: E402,F401  one namespace constant
from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS  # noqa: E402,F401  one namespace constant
LABEL = f"{{{INKSCAPE_NS}}}label"
CONNECTION_END = f"{{{INKSCAPE_NS}}}connection-end"
from cli_anything_inkstitch.svg.units import PIXELS_PER_MM as PX_PER_MM  # noqa: E402  one scale authority

# Medians over the 92 non-script shipped fonts with capitals to measure
# (docs/evidence/P6-7/mine_shipped_spacing.py -> summary.json, Ink/Stitch 3.3.0).
# Do not round: re-run the measurement instead. The spread is wide
# (quartiles: gap 0.049-0.143, space 0.31-0.57, closure 0.26-1.0 over 56 fonts
# with kerning), so these are a house style, not a law: --gap-mm overrides.
GAP_PER_CAP = 0.09725
SPACE_PER_CAP = 0.41695
KERN_CLOSURE = 0.45875

# Kerning smaller than one DST unit (0.1 mm) cannot reach the machine file.
MIN_KERN_MM = 0.1

# --- vertical placement rules -------------------------------------------------
# anchor kinds: "bottom" (flat foot on the baseline), "top" (flat top on the
# band line), "center" (round top and bottom: centred on the band),
# "roundtop" (round top hung from the band line, with the band's overshoot),
# "like:<c>" (top level of another glyph, e.g. j's dot with i's dot).
_RULES: dict[str, tuple[str, str]] = {}


def _rule(chars: str, kind: str, band: str = "") -> None:
    for c in chars:
        _RULES[c] = (kind, band)


_rule("HEFIKLMNTZXYABDPR", "bottom")
_rule("VW", "top", "cap")
_rule("UJ", "top", "cap")
_rule("OCGS", "center", "cap")
_rule("Q", "roundtop", "cap")          # tail may hang below: hang from the cap line
_rule("hiklmnrxzf", "bottom")
_rule("bd", "top", "asc")
_rule("uvw", "top", "x")
_rule("oces", "center", "x")
_rule("a", "center", "x")
_rule("t", "bottom")
_rule("py", "top", "x")
_rule("gq", "roundtop", "x")
_rule("j", "like", "i")
_rule("124", "bottom")
_rule("57", "top", "digit")
_rule("03689", "center", "digit")
_rule(".!?:", "bottom")
_rule(",", "like", ".")
_rule(";", "like", ":")
_rule("'\"`", "top", "cap")
_rule("-", "mid", "x")

# reference letters for each band height (flat top AND flat bottom where possible)
_BAND_REFS = {
    "cap": "HEFIKLMNTZ",
    "x": "xzvwnmru",
    "asc": "hkl",
    "digit": "124",
}
_ROUND_REFS = {"cap": "OCGS", "x": "oces", "digit": "0368"}


@dataclass
class GlyphGeom:
    char: str
    layer: object                       # the GlyphLayer <g>
    points: list[tuple[float, float]]   # px, font coordinates, y down
    min_x: float = 0.0
    min_y: float = 0.0
    max_x: float = 0.0
    max_y: float = 0.0

    def __post_init__(self):
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        self.min_x, self.max_x = min(xs), max(xs)
        self.min_y, self.max_y = min(ys), max(ys)

    @property
    def height(self) -> float:
        return self.max_y - self.min_y

    @property
    def width(self) -> float:
        return self.max_x - self.min_x

    def moved(self, dx: float, dy: float) -> "GlyphGeom":
        return GlyphGeom(self.char, self.layer,
                         [(x + dx, y + dy) for x, y in self.points])


@dataclass
class AlignPlan:
    baseline_y: float
    unit_px: float
    bands: dict[str, float] = field(default_factory=dict)       # px heights
    overshoot: dict[str, float] = field(default_factory=dict)   # px
    dy: dict[str, float] = field(default_factory=dict)          # px
    rule: dict[str, str] = field(default_factory=dict)
    kept: list[str] = field(default_factory=list)
    dx: dict[str, float] = field(default_factory=dict)          # px
    advance: dict[str, float] = field(default_factory=dict)     # px
    kerning: dict[str, float] = field(default_factory=dict)     # "a b" -> px
    gap_px: float | None = None
    space_px: float | None = None
    warnings: list[str] = field(default_factory=list)


# --- geometry -----------------------------------------------------------------

def user_unit_px(root) -> float:
    from cli_anything_inkstitch.embroidery.font_fit import _user_unit_px
    return _user_unit_px(root)


def _ctm(elem, stop):
    from cli_anything_inkstitch.embroidery.lettering import _compose_ctm
    return _compose_ctm(elem, stop)


def _densify(pts, step: float):
    out = [pts[0]]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = max(1, int(math.dist((x0, y0), (x1, y1)) / step))
        for k in range(1, n + 1):
            t = k / n
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
    return out


def layer_points(layer, unit_px: float, step_px: float = 0.5) -> list[tuple[float, float]]:
    """Every path of a glyph layer flattened to px points, transforms applied
    (the layer's own included), command connectors left out like the engine's
    Glyph._process_bbox does."""
    from cli_anything_inkstitch.svg.path import flatten_path
    from cli_anything_inkstitch.svg.geometry import transform_d
    pts: list[tuple[float, float]] = []
    for node in layer.iter(f"{{{SVG_NS}}}path"):
        d = node.get("d")
        if not d or node.get(CONNECTION_END):
            continue
        absd = transform_d(d, _ctm(node, layer.getparent()))
        for chunk in re.split(r"(?=M)", absd):
            if not chunk.strip():
                continue
            sub = flatten_path(chunk)
            if not sub:
                continue
            sub = [(x * unit_px, y * unit_px) for x, y in sub]
            pts.extend(_densify(sub, step_px) if len(sub) > 1 else sub)
    return pts


def glyph_layers(root) -> dict[str, object]:
    out = {}
    for g in root.iter(f"{{{SVG_NS}}}g"):
        label = g.get(LABEL) or ""
        if label.startswith("GlyphLayer-"):
            out[unicodedata.normalize("NFC", label[len("GlyphLayer-"):])] = g
    return out


def measure(root, step_px: float = 0.5) -> dict[str, GlyphGeom]:
    unit = user_unit_px(root)
    out = {}
    for ch, layer in glyph_layers(root).items():
        pts = layer_points(layer, unit, step_px)
        if pts:
            out[ch] = GlyphGeom(ch, layer, pts)
    return out


# --- vertical ---------------------------------------------------------------------

def _median(vals):
    vals = [v for v in vals if v is not None]
    return statistics.median(vals) if vals else None


def band_heights(glyphs: dict[str, GlyphGeom]) -> tuple[dict[str, float], dict[str, float]]:
    """Band heights from the font's own flat letters, and each band's overshoot
    (half the height a round letter has over the flat ones; 0 when the round
    letters are no taller)."""
    bands, over = {}, {}
    for band, refs in _BAND_REFS.items():
        h = _median([glyphs[c].height for c in refs if c in glyphs])
        if h:
            bands[band] = h
    if "digit" not in bands and "cap" in bands:
        bands["digit"] = bands["cap"]
    for band, refs in _ROUND_REFS.items():
        if band not in bands:
            continue
        h = _median([glyphs[c].height for c in refs if c in glyphs])
        over[band] = max(0.0, (h - bands[band]) / 2) if h else 0.0
    return bands, over


def _base_char(ch: str) -> str | None:
    """The letter under an accent placed above it (é -> e); None for anything
    with a mark below (ç, ą) or no decomposition."""
    dec = unicodedata.normalize("NFD", ch)
    if len(dec) < 2 or not unicodedata.category(dec[0]).startswith("L"):
        return None
    if any(unicodedata.combining(m) != 230 for m in dec[1:]):
        return None
    return dec[0]


def plan_baseline(glyphs: dict[str, GlyphGeom], baseline_y: float, plan: AlignPlan) -> dict[str, GlyphGeom]:
    """Fill plan.dy / plan.rule; return the glyphs moved to their new height."""
    bands, over = band_heights(glyphs)
    plan.bands, plan.overshoot = bands, over
    B = baseline_y
    placed: dict[str, GlyphGeom] = {}

    def put(ch, dy, why):
        plan.dy[ch] = dy
        plan.rule[ch] = why
        placed[ch] = glyphs[ch].moved(0.0, dy)

    pending = []
    for ch, g in glyphs.items():
        kind, band = _RULES.get(ch, ("", ""))
        if kind == "bottom":
            put(ch, B - g.max_y, "foot on baseline")
        elif kind in ("top", "center", "roundtop", "mid") and band in bands:
            H = bands[band]
            if kind == "top":
                put(ch, (B - H) - g.min_y, f"top on {band} line")
            elif kind == "center":
                put(ch, (B - H / 2) - (g.min_y + g.max_y) / 2, f"centred on {band} band")
            elif kind == "roundtop":
                put(ch, (B - H - over.get(band, 0.0)) - g.min_y, f"round top at {band} line")
            else:
                put(ch, (B - H / 2) - (g.min_y + g.max_y) / 2, f"centred at half {band} height")
        elif kind in ("top", "center", "roundtop", "mid"):
            put(ch, B - g.max_y, f"foot on baseline (no {band} reference letters)")
            plan.warnings.append(f"{ch!r}: no {_BAND_REFS.get(band, band)} letters to measure "
                                 f"the {band} height; its foot was put on the baseline")
        else:
            pending.append(ch)
    for ch in pending:
        g = glyphs[ch]
        kind, ref = _RULES.get(ch, ("", ""))
        base = _base_char(ch)
        if kind == "like" and ref in placed:
            put(ch, placed[ref].min_y - g.min_y, f"top level with {ref!r}")
        elif kind == "like" and ch == "j" and any(c in placed for c in "pqy"):
            depth = _median([placed[c].max_y - B for c in "pqy" if c in placed])
            put(ch, (B + depth) - g.max_y, "descender as deep as p/q/y")
        elif base and base in placed:
            put(ch, placed[base].max_y - g.max_y, f"foot level with {base!r}")
        else:
            plan.dy[ch] = 0.0
            plan.rule[ch] = "kept as imported"
            plan.kept.append(ch)
            placed[ch] = g
    return placed


# --- horizontal ---------------------------------------------------------------------

def profiles(g: GlyphGeom, y0: float, band: float, n: int, dilate: int):
    """Left/right ink edges per horizontal band, each widened by `dilate`
    bands up and down (the clearance a diagonal needs, not just a level gap)."""
    left = [math.inf] * n
    right = [-math.inf] * n
    for x, y in g.points:
        i = int((y - y0) / band)
        if 0 <= i < n:
            if x < left[i]:
                left[i] = x
            if x > right[i]:
                right[i] = x
    if dilate:
        L, R = left[:], right[:]
        for i in range(n):
            lo, hi = max(0, i - dilate), min(n, i + dilate + 1)
            left[i] = min(L[lo:hi])
            right[i] = max(R[lo:hi])
    return left, right


def extra_room(a_right, a_max_x, b_left, b_min_x) -> float | None:
    """Smallest horizontal room two facing profiles leave beyond their bounding
    boxes, over the bands where both have ink; None when they share no band."""
    best = None
    for ra, lb in zip(a_right, b_left):
        if ra == -math.inf or lb == math.inf:
            continue
        r = (a_max_x - ra) + (lb - b_min_x)
        if best is None or r < best:
            best = r
    return best


def plan_spacing(placed: dict[str, GlyphGeom], plan: AlignPlan, gap_px: float,
                 closure: float, space_px: float | None) -> None:
    plan.gap_px = gap_px
    plan.space_px = space_px
    for ch, g in placed.items():
        plan.dx[ch] = gap_px / 2 - g.min_x            # left side bearing = gap / 2
        plan.advance[ch] = round(g.width + gap_px, 2)
    if closure <= 0 or len(placed) < 2:
        return
    y0 = min(g.min_y for g in placed.values())
    y1 = max(g.max_y for g in placed.values())
    band = max(0.1 * PX_PER_MM, (y1 - y0) / 400)
    n = int((y1 - y0) / band) + 1
    dil = max(0, round(gap_px / 2 / band))
    prof = {ch: profiles(g, y0, band, n, dil) for ch, g in placed.items()}
    min_kern = MIN_KERN_MM * PX_PER_MM
    for a, ga in placed.items():
        for b, gb in placed.items():
            room = extra_room(prof[a][1], ga.max_x, prof[b][0], gb.min_x)
            if room is None:
                continue
            k = closure * room
            if k >= min_kern:
                plan.kerning[f"{a} {b}"] = round(k, 2)


# --- whole font ------------------------------------------------------------------------

def plan_font(root, baseline_y_user: float, *, baseline: bool = True, spacing: bool = True,
              gap_mm: float | None = None, closure: float | None = None,
              step_px: float = 0.5) -> tuple[AlignPlan, dict[str, GlyphGeom]]:
    unit = user_unit_px(root)
    glyphs = measure(root, step_px)
    plan = AlignPlan(baseline_y=baseline_y_user * unit, unit_px=unit)
    if baseline:
        placed = plan_baseline(glyphs, plan.baseline_y, plan)
    else:
        placed = dict(glyphs)
        plan.bands, plan.overshoot = band_heights(glyphs)
    if spacing:
        cap = plan.bands.get("cap") or plan.bands.get("asc") or plan.bands.get("x")
        if gap_mm is not None:
            gap = gap_mm * PX_PER_MM
        elif cap:
            gap = GAP_PER_CAP * cap
        else:
            gap = None
            plan.warnings.append("no letters to measure a cap height: spacing left as is "
                                 "(give --gap-mm)")
        if gap is not None:
            space = SPACE_PER_CAP * cap if cap else None
            plan_spacing(placed, plan, gap, KERN_CLOSURE if closure is None else closure, space)
    return plan, placed


def apply_plan(root, meta: dict, plan: AlignPlan) -> None:
    """Write the plan: a translate on each glyph layer (user units), and
    horiz_adv_x / kerning_pairs / horiz_adv_x_space in font.json (px)."""
    layers = glyph_layers(root)
    for ch, layer in layers.items():
        dx = plan.dx.get(ch, 0.0) / plan.unit_px
        dy = plan.dy.get(ch, 0.0) / plan.unit_px
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            continue
        old = (layer.get("transform") or "").strip()
        layer.set("transform", f"translate({dx:.4f},{dy:.4f})" + (f" {old}" if old else ""))
    if plan.advance:
        adv = dict(meta.get("horiz_adv_x") or {})
        adv.update(plan.advance)
        meta["horiz_adv_x"] = adv
        meta["kerning_pairs"] = dict(plan.kerning)
        if plan.space_px:
            meta["horiz_adv_x_space"] = round(plan.space_px, 2)


def update_guides(root, plan: AlignPlan, placed: dict[str, GlyphGeom]) -> dict[str, float]:
    """Move the caps / xheight / ascender / descender guides to the measured
    lines. Only the ``baseline`` guide is engine-read (Glyph._process_baseline);
    the others are for the person opening the font in Inkscape."""
    SODI = "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"
    nv = root.find(f"{{{SODI}}}namedview")
    if nv is None:
        return {}
    vb = (root.get("viewBox") or "").replace(",", " ").split()
    doc_h = float(vb[3]) if len(vb) == 4 else float(re.sub(r"[a-z]+$", "", root.get("height", "0")) or 0)
    B = plan.baseline_y
    lines = {}
    if "cap" in plan.bands:
        lines["caps"] = B - plan.bands["cap"]
    if "x" in plan.bands:
        lines["xheight"] = B - plan.bands["x"]
    if "asc" in plan.bands:
        lines["ascender"] = B - plan.bands["asc"]
    if placed:
        lines["descender"] = max(g.max_y for g in placed.values())
    moved = {}
    for guide in nv.findall(f"{{{SODI}}}guide"):
        label = guide.get(LABEL, "")
        if label in lines:
            y_user = lines[label] / plan.unit_px
            guide.set("position", f"0,{doc_h - y_user:.4f}")
            moved[label] = round((B - lines[label]) / PX_PER_MM, 2)
    return moved
