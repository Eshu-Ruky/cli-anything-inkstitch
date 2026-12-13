"""planner/columns.py keeps one parsed font per file (glyph_outline, font_fingerprint) and
glyph_columns.with_cap_height remembers its answer per file: the census reopened the same font for
each of its 14,508 plans. Pinned here: a cached outline is bit-identical to a fresh read, and an
edited font file is read again."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import numpy as np
import pytest

try:
    import fontTools  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False
pytestmark = pytest.mark.skipif(not HAVE, reason="fontTools missing")

FONTS = Path(__file__).parent / "fixtures" / "fonts"


def _fresh_outline(font_path, char, height_mm):
    """glyph_outline as it was before the cache: open the font, draw, scale."""
    from fontTools.ttLib import TTFont
    from cli_anything_inkstitch.planner.columns import _Flatten
    f = TTFont(str(font_path), fontNumber=0)
    gs, cmap = f.getGlyphSet(), f.getBestCmap()
    k = height_mm / f["OS/2"].sCapHeight
    fl = _Flatten()
    gs[cmap[ord(char)]].draw(fl.Pen(gs))
    return [np.array(c, float) * k for c in fl.contours if len(c) >= 3], f["hmtx"][cmap[ord(char)]][0] * k, k


@pytest.mark.parametrize("char", ["B", "g", "8"])
def test_cached_outline_is_bit_identical_to_a_fresh_read(char):
    from cli_anything_inkstitch.planner.columns import glyph_outline
    font = FONTS / "Lato-Regular.ttf"
    for _ in range(2):          # the second call is served from the cache
        got, adv, k = glyph_outline(font, char, 8.0)
        want, wadv, wk = _fresh_outline(font, char, 8.0)
        assert (adv, k) == (wadv, wk)
        assert len(got) == len(want)
        assert all(np.array_equal(a, b) for a, b in zip(got, want))


def test_callers_get_their_own_arrays():
    from cli_anything_inkstitch.planner.columns import glyph_outline
    font = FONTS / "Lato-Regular.ttf"
    a, _, _ = glyph_outline(font, "O", 8.0)
    a[0][:] = 0.0                                  # a caller that edits its copy in place
    b, _, _ = glyph_outline(font, "O", 8.0)
    assert np.abs(b[0]).max() > 0


def test_an_edited_font_file_is_read_again(tmp_path):
    from cli_anything_inkstitch.planner.columns import glyph_outline
    font = tmp_path / "f.ttf"
    shutil.copyfile(FONTS / "Lato-Regular.ttf", font)
    lato, _, _ = glyph_outline(font, "A", 8.0)
    shutil.copyfile(FONTS / "Lato-Black.ttf", font)   # same path, other font
    st = font.stat()
    os.utime(font, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
    black, _, _ = glyph_outline(font, "A", 8.0)
    want, _, _ = _fresh_outline(FONTS / "Lato-Black.ttf", "A", 8.0)
    assert not all(np.array_equal(a, b) for a, b in zip(lato, black)) or len(lato) != len(black)
    assert all(np.array_equal(a, b) for a, b in zip(black, want))


def test_missing_glyph_still_raises():
    from cli_anything_inkstitch.planner.columns import glyph_outline
    with pytest.raises(ValueError, match="no glyph"):
        glyph_outline(FONTS / "Lato-Regular.ttf", "一", 8.0)
