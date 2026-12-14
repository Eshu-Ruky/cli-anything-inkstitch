"""Built-in strokes: stroke tables measured from specific font files, for letters the medial axis plans badly.

Import these names through `planner.columns` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
import math
from pathlib import Path
from .columns import (  # noqa: E402  staying names (loaded before this module)
    Stroke,
    _FONT_LOCK,
    _open_font,
    font_key,
)


# ---------------------------------------------------------------- built-in strokes

# Strokes measured from one font file's points (u, v in the letter's ink box, v up). They only fit that
# file: another version of the "same" font has other stem widths, so each table is keyed by the
# file's capital height and its H's advance, and isn't used on a file that doesn't match.


def _s(path, **kw) -> Stroke:
    return Stroke([tuple(p) for p in path], **kw)


def _arc(cx, cy, rx, ry, a0, a1, n=9):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1)))) for i in range(n)]


# Lato Black 2.x (cap height 1451, H advance 1547): the Google Fonts file.
LATO_BLACK_2 = {
    "H": [_s([(0.1215, 0.0), (0.1215, 1.0)]),
          _s([(0.243, 0.5031), (0.757, 0.5031)]),
          _s([(0.8785, 1.0), (0.8785, 0.0)])],
    "U": [_s([(0.12265, 1.0), (0.12265, 0.62)] + _arc(0.5, 0.411, 0.37735, 0.3237, 180, 360)
             + [(0.87735, 0.62), (0.87735, 1.0)], smooth=True)],
    "D": [_s([(0.11605, 0.0), (0.11605, 1.0)]),
          _s([(0.2321, 0.919), (0.33, 0.919)] + _arc(0.4289, 0.5, 0.4528, 0.419, 90, -90, 11)
             + [(0.33, 0.081), (0.2321, 0.081)], smooth=True)],
    "S": [_s([(0.905, 0.835), (0.73, 0.905), (0.545, 0.919), (0.33, 0.885), (0.2, 0.75), (0.25, 0.6),
              (0.5, 0.52), (0.76, 0.43), (0.858, 0.3), (0.76, 0.13), (0.49, 0.082), (0.25, 0.12),
              (0.075, 0.19)], smooth=True)],
    "O": [_s(_arc(0.5003, 0.5003, 0.39675, 0.4149, 90, -270, 25)[:-1], smooth=True, closed=True)],
    "N": [_s([(0.1066, 0.0), (0.1066, 1.0)]),
          _s([(0.2132, 0.8128), (0.7868, 0.1882)], start_cut="vertical", end_cut="vertical"),
          _s([(0.8934, 0.0), (0.8934, 1.0)])],
}


# Lato Black 1.x (cap height 1457, H advance 1512): the file EmbroideryStudio uses.
LATO_BLACK_1 = {
    "H": [_s([(0.13365, 0.0), (0.13365, 1.0)]),
          _s([(0.2673, 0.5024), (0.7327, 0.5024)]),
          _s([(0.86635, 1.0), (0.86635, 0.0)])],
    "U": [_s([(0.135, 1.0), (0.135, 0.62)] + _arc(0.5, 0.4141, 0.365, 0.318, 180, 360)
             + [(0.865, 0.62), (0.865, 1.0)], smooth=True)],
    "D": [_s([(0.1286, 0.0), (0.1286, 1.0)]),
          _s([(0.2572, 0.9108), (0.33, 0.9108)] + _arc(0.4281, 0.5003, 0.4409, 0.4105, 90, -90, 11)
             + [(0.33, 0.0898), (0.2572, 0.0898)], smooth=True)],
    "S": [_s([(0.9, 0.83), (0.73, 0.895), (0.545, 0.91), (0.34, 0.875), (0.21, 0.75), (0.26, 0.6),
              (0.5, 0.52), (0.75, 0.43), (0.845, 0.3), (0.76, 0.14), (0.49, 0.09), (0.25, 0.125),
              (0.075, 0.19)], smooth=True)],
    "O": [_s(_arc(0.5007, 0.5003, 0.38575, 0.40615, 90, -270, 25)[:-1], smooth=True, closed=True)],
    "N": [_s([(0.11715, 0.0), (0.11715, 1.0)]),
          _s([(0.2343, 0.7927), (0.7657, 0.2063)], start_cut="vertical", end_cut="vertical"),
          _s([(0.88285, 0.0), (0.88285, 1.0)])],
}


BUILTIN = {"lato black": {(1451, 1547): LATO_BLACK_2, (1457, 1512): LATO_BLACK_1}}


def font_fingerprint(font_path: str | Path) -> tuple[int, int]:
    """(capital height, H's advance) in font units: tells versions of a font apart."""
    with _FONT_LOCK:
        f = _open_font(font_key(font_path))
        cmap = f.getBestCmap()
        h = cmap.get(ord("H"))
        return int(getattr(f["OS/2"], "sCapHeight", 0) or 0), int(f["hmtx"][h][0]) if h else 0


def builtin_strokes(font: str, font_path: str | Path | None = None) -> dict[str, list[Stroke]]:
    """Built-in strokes for this font, if its file is a version they were measured from."""
    versions = BUILTIN.get(font.strip().lower(), {})
    if font_path is None:
        return dict(next(iter(versions.values()), {}))
    return dict(versions.get(font_fingerprint(font_path), {}))
