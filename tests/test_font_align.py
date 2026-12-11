"""P6-7: `font align` / `font import --align` — baseline and spacing for letters
digitized one file at a time.

Synthetic letters with known geometry (0.1 mm units, y down), each written to
its own DST at an arbitrary vertical offset, like hand-digitized letter files:

    H, E, x, z  flat top and foot (cap 10 mm, x-height 7 mm)
    o           round: 7.4 mm tall (0.2 mm overshoot each side of the x band)
    p           x-height 7 mm + 3 mm descender: its top belongs on the x line
    A, V        triangles: facing diagonals leave room that kerning takes back
"""

from __future__ import annotations

import json
import math
import tempfile
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.font_format import align as al
from cli_anything_inkstitch.font_format.svg_build import _get_font_baseline_y, _load_font_svg

PX = 96 / 25.4 / 10          # px per DST unit (0.1 mm)

SHAPES = {
    # char: (polygon in 0.1 mm, file y offset)
    "H": ([(0, 0), (60, 0), (60, 100), (0, 100)], -50),
    "E": ([(0, 0), (55, 0), (55, 100), (0, 100)], 13),
    "x": ([(0, 0), (60, 0), (60, 70), (0, 70)], -35),
    "z": ([(0, 0), (55, 0), (55, 70), (0, 70)], 40),
    "p": ([(0, 0), (60, 0), (60, 70), (12, 70), (12, 100), (0, 100)], -50),
    "A": ([(40, 0), (80, 100), (0, 100)], -50),
    "V": ([(0, 0), (80, 0), (40, 100)], 7),
}


def _ellipse(w, h, n=48):
    return [(w / 2 + w / 2 * math.cos(2 * math.pi * k / n),
             h / 2 + h / 2 * math.sin(2 * math.pi * k / n)) for k in range(n)]


SHAPES["o"] = (_ellipse(64, 74), -37)


def _stem(c):
    return f"Cap{c}" if c.isupper() else f"Low{c.upper()}"


def _write_letters(dirpath: Path, chars=None):
    import pyembroidery
    dirpath.mkdir(parents=True, exist_ok=True)
    for c, (poly, off) in SHAPES.items():
        if chars and c not in chars:
            continue
        p = pyembroidery.EmbPattern()
        ring = poly + [poly[0]]
        for (x0, y0), (x1, y1) in zip(ring, ring[1:]):
            n = max(1, int(math.dist((x0, y0), (x1, y1)) / 8))
            for k in range(n):
                t = k / n
                p.add_stitch_absolute(pyembroidery.STITCH, x0 + (x1 - x0) * t, y0 + (y1 - y0) * t + off)
        p.add_stitch_absolute(pyembroidery.STITCH, ring[-1][0], ring[-1][1] + off)
        p.add_stitch_absolute(pyembroidery.END, 0, 0)
        pyembroidery.write_dst(p, str(dirpath / f"{_stem(c)}.dst"))


def _run(*args):
    r = CliRunner().invoke(root, ["--json", *args], catch_exceptions=False)
    assert r.exit_code == 0, r.output
    return json.loads(r.output[r.output.index("{"):])


def _import(tmp_path, name, *extra, chars=None):
    src = tmp_path / "letters"
    if not src.exists():
        _write_letters(src, chars)
    out = tmp_path / name.replace(" ", "_")
    data = _run("font", "import", "--name", name, "--source-dir", str(src),
                "--output-dir", str(out), *extra)
    return out, data


def _geoms(font_dir):
    tree = _load_font_svg(font_dir)
    return al.measure(tree.getroot()), _get_font_baseline_y(tree)


class TestBaseline:
    def test_plain_import_hangs_descender_wrong_control(self, tmp_path):
        """Control: the plain import (per-letter box bottom on the baseline)
        puts p's descender on the line, so p's top stands 3 mm above x's."""
        out, _ = _import(tmp_path, "plain")
        g, B = _geoms(out)
        assert g["p"].min_y < g["x"].min_y - 25 * PX

    def test_align_places_each_letter_by_shape(self, tmp_path):
        out, data = _import(tmp_path, "aligned", "--align")
        g, B = _geoms(out)
        rep = data["align"]
        assert rep["bands_mm"]["cap"] == pytest.approx(10.0, abs=0.05)
        assert rep["bands_mm"]["x"] == pytest.approx(7.0, abs=0.05)
        assert rep["overshoot_mm"]["x"] == pytest.approx(0.2, abs=0.05)
        tol = 0.05 * 10 * PX                                  # 0.05 mm
        for c in "HExzA":
            assert g[c].max_y == pytest.approx(B, abs=tol), c   # flat feet on the baseline
        assert g["V"].min_y == pytest.approx(B - 100 * PX, abs=tol)
        assert g["p"].min_y == pytest.approx(g["x"].min_y, abs=tol)     # descender hung from x line
        assert g["p"].max_y == pytest.approx(B + 30 * PX, abs=tol)
        o_mid = (g["o"].min_y + g["o"].max_y) / 2
        assert o_mid == pytest.approx(B - 35 * PX, abs=tol)             # round: centred on x band
        assert g["o"].max_y == pytest.approx(B + 2 * PX, abs=tol)       # 0.2 mm overshoot below
        assert rep["kept"] == []

    def test_align_is_idempotent(self, tmp_path):
        out, _ = _import(tmp_path, "aligned", "--align")
        before, _ = _geoms(out)
        meta1 = json.loads((out / "font.json").read_text())
        _run("font", "align", "--font-dir", str(out))
        after, _ = _geoms(out)
        meta2 = json.loads((out / "font.json").read_text())
        for c in before:
            assert after[c].min_y == pytest.approx(before[c].min_y, abs=1e-3)
            assert after[c].min_x == pytest.approx(before[c].min_x, abs=1e-3)
        assert meta1["kerning_pairs"] == meta2["kerning_pairs"]

    def test_unknown_glyph_is_kept_and_listed(self, tmp_path):
        out, _ = _import(tmp_path, "aligned")
        # relabel o as a symbol the rules don't know
        tree = _load_font_svg(out)
        for gl in tree.getroot().iter("{http://www.w3.org/2000/svg}g"):
            if gl.get(al.LABEL) == "GlyphLayer-o":
                gl.set(al.LABEL, "GlyphLayer-&")
        tree.write(str(out / "ltr.svg"))
        before, _ = _geoms(out)
        rep = _run("font", "align", "--font-dir", str(out))
        after, _ = _geoms(out)
        assert rep["kept"] == ["&"]
        assert after["&"].min_y == pytest.approx(before["&"].min_y, abs=1e-6)

    def test_dry_run_writes_nothing(self, tmp_path):
        out, _ = _import(tmp_path, "plain")
        svg, js = (out / "ltr.svg").read_bytes(), (out / "font.json").read_bytes()
        rep = _run("font", "align", "--font-dir", str(out), "--dry-run")
        assert rep["dry_run"] and rep["baseline"]["p"]["moved_mm"] != 0
        assert (out / "ltr.svg").read_bytes() == svg and (out / "font.json").read_bytes() == js


class TestSpacing:
    def test_even_gap_and_diagonal_kerning(self, tmp_path):
        out, data = _import(tmp_path, "aligned", "--align")
        rep = data["align"]
        g, _ = _geoms(out)
        meta = json.loads((out / "font.json").read_text())
        gap = al.GAP_PER_CAP * 100 * PX                        # cap 10 mm
        assert rep["gap_mm"] == pytest.approx(al.GAP_PER_CAP * 10, abs=0.01)
        for c in "HxopAV":
            assert g[c].min_x == pytest.approx(gap / 2, abs=0.01)           # left side bearing
            assert meta["horiz_adv_x"][c] == pytest.approx(g[c].width + gap, abs=0.02)
        kp = meta["kerning_pairs"]
        assert "H H" not in kp and "H x" not in kp            # straight sides: nothing to take back
        assert kp["A V"] > 0 and kp["V A"] > 0
        assert meta["horiz_adv_x_space"] == pytest.approx(al.SPACE_PER_CAP * 100 * PX, abs=0.01)

    def test_closure_scales_kerning(self, tmp_path):
        out, _ = _import(tmp_path, "plain")
        full = _run("font", "align", "--font-dir", str(out), "--kern-closure", "1", "--dry-run")
        half = _run("font", "align", "--font-dir", str(out), "--kern-closure", "0.5", "--dry-run")
        none = _run("font", "align", "--font-dir", str(out), "--kern-closure", "0", "--dry-run")
        assert half["largest_kerning_mm"]["A V"] == pytest.approx(
            full["largest_kerning_mm"]["A V"] / 2, abs=0.02)
        assert none["kerning_pairs"] == 0

    def test_script_keyword_leaves_spacing(self, tmp_path):
        out, _ = _import(tmp_path, "plain")
        meta = json.loads((out / "font.json").read_text())
        meta["keywords"] = ["script"]
        (out / "font.json").write_text(json.dumps(meta))
        rep = _run("font", "align", "--font-dir", str(out))
        assert rep["kerning_pairs"] is None
        assert any("script" in w for w in rep["warnings"])


class TestComposeMatchesEngineModel:
    def test_side_bearing_and_spaced_kerning_key(self, tmp_path):
        """compose follows lib/lettering/font.py _render_glyph: left edge at
        pen + min_x - kerning after the first glyph, pen += advance - min_x."""
        from cli_anything_inkstitch.embroidery.lettering import compose, load_font
        out, _ = _import(tmp_path, "aligned", "--align")
        font = load_font(out)
        meta = font.meta
        pl = compose(font, "AV")
        from cli_anything_inkstitch.svg.geometry import path_bbox
        a, v = (path_bbox(e.get("d")) for e in pl.elements)
        gA, gV = font.glyphs["A"], font.glyphs["V"]
        expect = (meta["horiz_adv_x"]["A"] - gA.min_x) + gV.min_x - meta["kerning_pairs"]["A V"]
        assert v[0] - a[0] == pytest.approx(expect, abs=0.05)


# --- engine ---------------------------------------------------------------------------

def _split_at_trims(data: bytes):
    import pyembroidery
    with tempfile.NamedTemporaryFile(suffix=".dst", delete=False) as f:
        f.write(data)
    pat = pyembroidery.read(f.name)
    Path(f.name).unlink()
    segs, cur = [], []
    for x, y, cmd in pat.stitches:
        c = cmd & pyembroidery.COMMAND_MASK
        if c == pyembroidery.TRIM:
            if cur:
                segs.append(cur)
            cur = []
        elif c == pyembroidery.STITCH:
            cur.append((x / 10, y / 10))
    if cur:
        segs.append(cur)
    return [(min(p[0] for p in s), min(p[1] for p in s), max(p[0] for p in s), max(p[1] for p in s))
            for s in segs]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngineReadsAlignment:
    """The engine lays the fonts out (Batch Lettering, trim after each glyph);
    each glyph is cut from the DST at its trim."""

    @pytest.fixture(scope="class")
    def rendered(self, tmp_path_factory):
        import os
        from cli_anything_inkstitch.embroidery.batch import run_engine
        home = tmp_path_factory.mktemp("home")
        fonts = home / ".inkstitch" / "fonts"        # engine path: lib/lettering/paths.py get_font_paths
        _import(fonts, "P67 test plain")
        _import(fonts, "P67 test aligned", "--align")
        _import(fonts, "P67 test nokern", "--align")
        _run("font", "align", "--font-dir", str(fonts / "P67_test_nokern"), "--kern-closure", "0")
        old = os.environ.get("HOME")
        os.environ["HOME"] = str(home)
        try:
            out = {}
            for kind in ("plain", "aligned", "nokern"):
                files = run_engine(discover(), ["Hxpo", "AVA"], f"P67 test {kind}", 100,
                                   ["dst"], "left", "glyph")
                out[kind] = [_split_at_trims(files[i]["dst"]) for i in range(2)]
        finally:
            if old is None:
                os.environ.pop("HOME", None)
            else:
                os.environ["HOME"] = old
        return out

    def test_plain_import_descender_on_baseline_control(self, rendered):
        H, x, p, o = rendered["plain"][0]
        assert p[3] == pytest.approx(H[3], abs=0.15)          # p's descender tip on the line: wrong
        assert p[1] < x[1] - 2.5

    def test_aligned_letters_sit_by_shape(self, rendered):
        H, x, p, o = rendered["aligned"][0]
        assert x[3] == pytest.approx(H[3], abs=0.15)
        assert p[1] == pytest.approx(x[1], abs=0.15)          # p hangs from the x-height
        assert p[3] == pytest.approx(H[3] + 3.0, abs=0.15)
        assert (o[1] + o[3]) / 2 == pytest.approx((x[1] + x[3]) / 2, abs=0.15)

    def test_engine_reads_side_bearings_and_kerning(self, rendered):
        gap = al.GAP_PER_CAP * 10
        H, x, p, o = rendered["aligned"][0]
        assert x[0] - H[2] == pytest.approx(gap, abs=0.15)    # straight sides: the even gap
        A1, V, A2 = rendered["aligned"][1]
        nA1, nV, nA2 = rendered["nokern"][1]
        assert nV[0] - nA1[2] == pytest.approx(gap, abs=0.15)
        assert V[0] - A1[2] < nV[0] - nA1[2] - 1.0            # kerning pulled V into A's room
        assert (A2[2] - A1[0]) < (nA2[2] - nA1[0]) - 2.0
