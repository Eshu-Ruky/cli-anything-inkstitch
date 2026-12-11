"""Satin zigzag spacing chosen from column width (P4-1).

The engine reads ONE spacing per satin element:
``lib/elements/satin_column.py SatinColumn.zigzag_spacing`` =
``max(get_float_param("zigzag_spacing_mm", 0.4), 0.01)``. It cannot vary the
spacing along a column, so this module picks one value per element from the
column's median width (the same nearest-rail measure as
``artifact/gate.py check_satin``), the way commercial "auto spacing" does per
object:

* Hatch help, "Satin outlines": "Where it is very narrow, stitches need to be
  less dense because too many needle penetrations can damage the fabric."
* Wilcom EmbroideryStudio help, "Apply satin stitch with auto spacing": in
  narrow columns "stitch density may be too great and needle penetrations
  damage the fabric" (open to about 110-115 %); if a shape is too wide,
  "stitches may be loose or fail to cover" (close to about 85-90 %). Its
  worked example: a 4 mm column at 0.4 mm.

Neither vendor publishes its width table (it is an image in Wilcom's help),
so the bands below are starting points, not measurements: the vendors'
direction and percentages, put on the width bands the digitizing skill
already uses (section 2). The thread offsets are Wilcom's (its "Thickness"
table: normal +0.01, thicker +0.03, finer -0.03, very fine -0.06), taken
relative to normal. Change a number only with a sew-out behind it.
"""

from __future__ import annotations

ENGINE_DEFAULT_MM = 0.4      # satin_column.py zigzag_spacing default

# (width below which the band applies, spacing as a share of the base).
# Hatch/Wilcom direction: narrow opens, wide closes.
NARROW_BELOW_MM = 1.5        # skill section 2 calls 1-3 mm narrow; 1.5 mm is the usual minimum
                             # satin width in digitizing guides (e.g. embroideryhoopstore's Hatch guide)
NARROW_SHARE = 1.125         # Wilcom: open narrow columns to about 110-115 %
WIDE_FROM_MM = 7.0           # skill section 2: rope risk from ~8 mm; the same guides cap satin at 7 mm
WIDE_SHARE = 0.9             # Wilcom: close wide columns to about 85-90 %; its auto-spacing example uses 90 %

# thread weight -> offset in mm, from Wilcom's thickness table minus its
# normal-thread (A) value of +0.01
THREAD_OFFSET_MM = {40: 0.0, 30: 0.02, 60: -0.04, 100: -0.07}

# P4-2: Wilcom's Auto Split help: "Use a length of 7.00 mm to preserve the
# satin effect" (EmbroideryStudio, "Split satin stitches"). Used by
# `params auto-split` and embroidery/wide_shapes.py.
AUTO_SPLIT_MAX_MM = 7.0

MIN_MM = 0.3                 # skill section 4: below 0.3 thread builds up at the edges
MAX_MM = 0.6                 # skill section 4: above 0.6 it no longer reads as satin


def band(width_mm: float) -> str:
    if width_mm < NARROW_BELOW_MM:
        return "narrow"
    if width_mm >= WIDE_FROM_MM:
        return "wide"
    return "standard"


def spacing_for(width_mm: float, *, base_mm: float = ENGINE_DEFAULT_MM,
                thread_weight: int = 40, percent: float = 100.0,
                seam: bool = False) -> float:
    """Zigzag spacing (mm, peak to peak) for a column of this width.

    ``percent`` scales the result like Wilcom's Auto Spacing percentage
    (above 100 opens, below closes).

    ``seam`` (P7-1a): the column is split in equal parts on one line
    (``has_seam``), so every zigzag puts a penetration from each piece on that
    line. Such a column is never closed to the wide band: its pieces are at
    most the split length, which already "preserves the satin effect"
    (AUTO_SPLIT_MAX_MM), and closing it stacks the seam. Measured on
    wide_shape's 14 mm column split at 7 (two 7.0 mm pieces): 0.36 mm gave a
    36/mm² density error on the seam, 0.4 mm 28/mm².
    """
    if thread_weight not in THREAD_OFFSET_MM:
        raise ValueError(f"thread weight {thread_weight} not in {sorted(THREAD_OFFSET_MM)}")
    b = band(width_mm)
    if seam and b == "wide":
        b = "standard"
    share = {"narrow": NARROW_SHARE, "wide": WIDE_SHARE}.get(b, 1.0)
    s = (base_mm * share + THREAD_OFFSET_MM[thread_weight]) * percent / 100.0
    return round(min(MAX_MM, max(MIN_MM, s)), 2)


def sewn_length_mm(width_mm: float, split_mm: float | None, *, method: str | None = None,
                   random_phase: bool = False, jitter_percent: float = 0.0) -> float:
    """Longest stitch a satin of this width sews once split at ``split_mm`` (P6-6).

    The engine's default split divides each stitch into equal parts:
    ``lib/elements/satin_column.py _get_split_points_default`` ->
    ``lib/stitches/running_stitch.py split_segment_even_dist`` (ceil(width /
    split) parts), so a 10 mm column split at 7 sews two 5 mm stitches. With
    ``random_split_jitter_percent`` (no random phase) each cut moves by up to
    jitter / parts of the width (``split_segment_even_n``), so the longest
    part grows to width / parts * (1 + 2 * jitter) (P7-9d).
    Staggered and simple splits (``_get_split_points_staggered``), and the
    default with ``random_split_phase``, cut at the split length itself, so
    their longest piece is the split length.
    """
    import math
    if not split_mm or split_mm <= 0 or width_mm <= split_mm:
        return width_mm
    if (method or "default") == "default" and not random_phase:
        n = math.ceil(width_mm / split_mm)
        j = min(max(jitter_percent or 0.0, 0.0), 100.0) / 100.0
        return min(width_mm, width_mm / n * (1 + (2 * j if n > 1 else 0)))
    return split_mm


# P7-9d: from this much jitter the default split's cuts no longer line up.
# Measured on wide_shape's 14 mm band in 3 parts: nearest cut 0.15 mm at 0
# (the seam), 0.33 mm at 20 %, 0.37 at 25 %, 0.39 at 33 %.
SEAM_FREE_JITTER_PERCENT = 20.0


def has_seam(width_mm: float, split_mm: float | None, *, method: str | None = None,
             random_phase: bool = False, jitter_percent: float = 0.0) -> bool:
    """True when the engine puts this column's split points in the same place
    on every zigzag, so they line up into a seam: the default split with no
    random phase (equal parts, ``split_segment_even_dist``) and the simple
    split (every row cut at the split length from rail A:
    ``_get_split_points_simple`` is the staggered split with one stagger,
    ``split_segment_stagger_phase`` phase 0 on every row; P7-9d measured both
    on wide_shape, nearest cut 0.17 and 0.15 mm). Staggered splits move the
    split points row by row (no seam), and so does the default split with
    at least SEAM_FREE_JITTER_PERCENT of random_split_jitter_percent."""
    if not split_mm or split_mm <= 0 or width_mm <= split_mm:
        return False
    m = method or "default"
    return m == "simple" or (m == "default" and not random_phase
                             and (jitter_percent or 0.0) < SEAM_FREE_JITTER_PERCENT)
