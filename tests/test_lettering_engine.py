"""`font compose` sews a shipped font as Ink/Stitch's own lettering does (AU-1).

Each engine case is one thing the old glyph copier got wrong without an error. The oracle is the
machine file Batch Lettering writes for the same text and size; ours is composed into a design and
exported, so the whole path is compared.
"""

from __future__ import annotations

import json
import shutil

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import batch, lettering, lettering_engine
from cli_anything_inkstitch.embroidery.lettering import PX_PER_MM, compose, load_font, load_meta
from cli_anything_inkstitch.svg.elements import _style_dict

SVG = "http://www.w3.org/2000/svg"
INK = "http://www.inkscape.org/namespaces/inkscape"
STITCH = "http://inkstitch.org/namespace"


def _font(tmp_path, body, meta, name="ltr.svg", page='width="100" height="100" viewBox="0 0 100 100"'):
    d = tmp_path / "f"
    path = d / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'<svg xmlns="{SVG}" xmlns:inkscape="{INK}" xmlns:inkstitch="{STITCH}" '
        'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" ' + page + '>'
        '<sodipodi:namedview><sodipodi:guide position="0,30" orientation="0,1" inkscape:label="baseline"/>'
        f'</sodipodi:namedview>{body}</svg>', encoding="utf-8")
    (d / "font.json").write_text(json.dumps({"name": "F", "size": 10, "units_per_em": 30, **meta}))
    return d


def _layer(char, d, layer="", path=""):
    return f'<g inkscape:label="GlyphLayer-{char}" {layer}><path id="p{char}" d="{d}" {path}/></g>'


def _box(els):
    from cli_anything_inkstitch.svg.geometry import path_bbox
    b = [path_bbox(e.get("d")) for e in els]
    return min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)


class TestFontFolder:
    """What lettering.py does itself, for fonts the engine cannot look up. No binary needed."""

    def test_paint_set_on_the_glyph_group_reaches_the_path(self, tmp_path):
        d = _font(tmp_path, _layer("A", "M0,70 L10,40", 'style="fill:none;stroke:#112233"',
                                   'style="stroke-width:2"'), {})
        el = compose(load_font(d), "A").elements[0]
        assert _style_dict(el) == {"stroke-width": "2", "fill": "none", "stroke": "#112233"}

    def test_the_page_scale_is_applied(self, tmp_path):
        d = _font(tmp_path, _layer("A", "M0,70 L10,40", path='style="stroke-width:1"'), {},
                  page='width="100mm" height="100mm" viewBox="0 0 100 100"')
        el = compose(load_font(d), "A").elements[0]
        assert _box([el]) == pytest.approx((0, -30 * PX_PER_MM, 10 * PX_PER_MM, 0), abs=1e-3)
        assert float(_style_dict(el)["stroke-width"]) == pytest.approx(PX_PER_MM, abs=1e-3)

    def test_letter_case_is_forced(self, tmp_path):
        d = _font(tmp_path, _layer("A", "M0,70 L10,40"), {"letter_case": "upper"})
        p = compose(load_font(d), "a")
        assert len(p.elements) == 1 and not p.warnings

    def test_a_variant_may_be_a_folder(self, tmp_path):
        _font(tmp_path, _layer("A", "M0,70 L10,40"), {}, name="ltr/a.svg")
        d = _font(tmp_path, _layer("B", "M0,70 L10,40"), {}, name="ltr/b.svg")
        assert set(load_font(d).glyphs) == {"A", "B"}

    def test_advance_falls_back_to_the_default_then_the_right_edge(self, tmp_path):
        body = _layer("A", "M5,70 L15,40") + _layer("B", "M5,70 L15,40")
        gap = {}
        for key, meta in {"edge": {}, "default": {"horiz_adv_x_default": 40}}.items():
            a, b = compose(load_font(_font(tmp_path, body, meta)), "AB").elements
            gap[key] = _box([b])[0] - _box([a])[0]
        assert gap == pytest.approx({"edge": 15, "default": 40})      # font.py _render_glyph

    def test_command_connectors_are_not_art(self, tmp_path):
        layer = _layer("A", "M0,70 L10,40").replace(
            "</g>", '<path id="c" d="M0,0 L99,99" inkscape:connection-end="#pA"/></g>')
        p = compose(load_font(_font(tmp_path, layer, {})), "A")
        assert len(p.elements) == 1 and _box(p.elements)[2] == 10
        assert any("command" in w for w in p.warnings)

    def test_no_font_svg_is_a_user_error(self, tmp_path):
        d = tmp_path / "empty"
        d.mkdir()
        (d / "font.json").write_text("{}")
        r = CliRunner().invoke(root, ["font", "compose", "--project", "x.json", "--font", str(d), "--text", "A"])
        assert r.exit_code == 1 and "no variant SVG" in r.output


def test_missing_letters_are_blanked_but_ligature_and_shape_names_count():
    meta = {"glyphs": ["A", "fi", "ا.fina"], "letter_case": ""}
    assert lettering_engine.split_missing(meta, "AZ fi ا") == ("A  fi ا", ["Z"])
    assert lettering_engine.split_missing({"glyphs": ["A"], "letter_case": "upper"}, "a") == ("A", [])


BINARY = discover()
SHIPPED = lettering.shipped_fonts_dir(BINARY)
needs_fonts = pytest.mark.skipif(SHIPPED is None, reason="no installed Ink/Stitch binary with shipped fonts")

BLANK = ('<svg xmlns="http://www.w3.org/2000/svg" width="400mm" height="200mm" '
         'viewBox="{}"/>')


def _compose(tmp_path, font, text, *args, viewbox="0 0 1511.811 755.906"):
    svg, pp = tmp_path / "d.svg", tmp_path / "d.json"
    svg.write_text(BLANK.format(viewbox))
    run = CliRunner().invoke
    assert run(root, ["document", "open", "--project", str(pp), "--svg", str(svg)]).exit_code == 0
    r = run(root, ["--json", "font", "compose", "--project", str(pp), "--font", font, "--text", text,
                   "--at-mm", "20,100", *args])
    assert r.exit_code == 0, r.output
    return svg, pp, json.loads(r.output[r.output.index("{"):])


def _sewn(tmp_path, pp):
    out = tmp_path / "o.pes"
    r = CliRunner().invoke(root, ["export", "file", "--project", str(pp), "--format", "pes", "--out",
                                  str(out), "--no-engine-check", "--knockout", "false"])
    assert r.exit_code == 0, r.output
    return batch.extents_mm(out.read_bytes(), "pes")


@needs_fonts
class TestSewsAsTheEngineDoes:
    @pytest.mark.parametrize("font,text", [
        ("pacificlo", "An"),            # fill:none only on the glyph's group: sewed as solid fill
        ("nick_ainley", "An"),          # page scale 3.78 and trim commands: sewed a quarter size
        ("roman_ags_bicolor", "AN"),    # variant is a folder: did not load
        ("barstitch_cloudy", "An"),     # clips, and guide lines read through their marker
        ("emilio_20_simple", "an"),     # capitals only: small letters were dropped
        ("malika", "سلام"),             # right to left, shaped letters
    ])
    def test_same_size_and_stitches(self, tmp_path, font, text):
        meta = load_meta(SHIPPED / font)
        pct = batch.clamp_pct(100, {k: float(meta[k]) for k in ("min_scale", "max_scale")})
        engine = batch.extents_mm(
            batch.run_engine(BINARY, [text], meta["name"], pct, ["pes"], "left", "off")[0]["pes"], "pes")
        _, pp, _ = _compose(tmp_path, font, text, "--height-mm", str(meta["size"] * pct / 100))
        ours = _sewn(tmp_path, pp)
        assert ours["width_mm"] == pytest.approx(engine["width_mm"], abs=0.2)
        assert ours["height_mm"] == pytest.approx(engine["height_mm"], abs=0.2)
        assert ours["stitches"] == pytest.approx(engine["stitches"], rel=0.02, abs=3)

    def test_an_mm_document_sews_the_same_size(self, tmp_path):
        sizes = []
        for i, vb in enumerate(("0 0 1511.811 755.906", "0 0 400 200")):
            (tmp_path / str(i)).mkdir()
            _, pp, _ = _compose(tmp_path / str(i), "montecarlo", "A", viewbox=vb)
            sizes.append(_sewn(tmp_path / str(i), pp))
        assert sizes[0]["width_mm"] == pytest.approx(sizes[1]["width_mm"], abs=0.2)
        assert sizes[0]["stitches"] == pytest.approx(sizes[1]["stitches"], rel=0.02)

    def test_placed_colored_trimmed_and_ids_are_unique(self, tmp_path):
        svg, _, out = _compose(tmp_path, "nick_ainley", "AA A\nA", "--trim", "word", "--color", "#c8102e")
        doc = etree.parse(str(svg)).getroot()
        ids = [e.get("id") for e in doc.iter() if e.get("id")]
        assert len(ids) == len(set(ids))
        sewn = [e for e in doc.iter() if str(e.get("id")).startswith("let_")]
        assert len(sewn) == out["elements"]
        assert {_style_dict(e)["stroke"] for e in sewn} == {"#c8102e"}
        assert sum(e.get(f"{{{STITCH}}}trim_after") == "true" for e in sewn) == 2
        assert _box(sewn)[0] == pytest.approx(20 * PX_PER_MM, abs=1)
        # the font's own trim commands still point at their letter
        ends = [e.get(f"{{{INK}}}connection-end") for e in doc.iter() if e.get(f"{{{INK}}}connection-end")]
        assert ends and all(e[1:] in ids for e in ends)

    def test_a_font_without_a_baseline_guide_stands_on_the_line(self, tmp_path):
        svg, _, _ = _compose(tmp_path, "bluenesia_satin", "HN")
        sewn = [e for e in etree.parse(str(svg)).iter() if str(e.get("id")).startswith("let_")]
        assert _box(sewn)[3] == pytest.approx(100 * PX_PER_MM, abs=2)

    def test_a_missing_letter_is_named_and_not_sewn_as_a_box(self, tmp_path):
        _, _, out = _compose(tmp_path, "pacificlo", "A☃")
        assert any("☃" in w for w in out["warnings"])

    @pytest.mark.parametrize("font", ["excalibur_small", "dinomouse72", "sunset"])
    def test_the_same_font_as_a_folder_has_the_same_layout(self, tmp_path, font):
        """lettering.compose, for when no engine is there, against the engine. (sunset: a
        variant in several files. Not roman_ags_bicolor: its files both hold the
        capitals, and the engine keeps those of whichever file the disk lists last,
        lib/lettering/font_variant.py _get_variant_file_paths os.listdir.)"""
        copy = tmp_path / font
        shutil.copytree(SHIPPED / font, copy)
        assert not lettering_engine.is_shipped(copy, BINARY)
        ours = compose(load_font(copy), "ANA")
        engine = lettering_engine.compose_engine(BINARY, SHIPPED / font, "ANA")
        assert _box(ours.elements) == pytest.approx(_box(engine.elements), abs=0.05)
        paint = [[(_style_dict(e).get("fill"), _style_dict(e).get("stroke")) for e in p.elements]
                 for p in (ours, engine)]
        assert paint[0] == paint[1]


@needs_fonts
class TestFolderThroughTheEngine:
    """AU-1a: a font folder is set by the engine too."""

    @pytest.mark.parametrize("font,text", [
        ("malika", "سلام"),             # shaped letters, right to left: each was dropped or alone
        ("nick_ainley", "An"),          # trim commands on the letters: were not carried over
        ("barstitch_cloudy", "An"),     # clips
        ("small_font", "An\nA"),        # routed by the engine (auto_satin)
    ])
    def test_a_copied_font_sews_like_the_shipped_one(self, tmp_path, font, text):
        copy = tmp_path / "somewhere" / "my font"
        shutil.copytree(SHIPPED / font, copy)
        sewn = []
        for i, ref in enumerate((font, str(copy))):
            (tmp_path / str(i)).mkdir()
            _, pp, out = _compose(tmp_path / str(i), ref, text)
            assert not out["warnings"] and "note" not in out
            sewn.append(_sewn(tmp_path / str(i), pp))
        assert sewn[0] == sewn[1]

    def test_only_the_font_is_copied_and_the_home_is_left_alone(self, tmp_path, monkeypatch):
        home = tmp_path / "home"
        home.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
        font = _font(tmp_path, _layer("A", "M0,70 L10,40", 'inkscape:groupmode="layer"',
                                      'style="fill:none;stroke:#000"'), {})
        (font / "photos").mkdir()
        (font / "photos" / "big.svg").write_text("not a glyph file")
        assert lettering_engine._not_the_font(str(font), ["ltr.svg", "photos", "a.txt"]) == ["photos", "a.txt"]
        placement = lettering_engine.compose_engine(BINARY, font, "AAB")
        assert len(placement.elements) == 2 and any("B" in w for w in placement.warnings)
        assert not (home / ".inkstitch").exists()

    def test_a_letter_the_engine_drops_is_not_lost(self, tmp_path):
        # a path without `d`: the engine skips the whole glyph, silently
        layer = 'inkscape:groupmode="layer"'
        ink = 'style="fill:none;stroke:#000"'
        body = (_layer("A", "M0,70 L10,40", layer, ink)
                + _layer("B", "M0,70 L10,40", layer, ink).replace("</g>", '<path id="x"/></g>'))
        _, _, out = _compose(tmp_path, str(_font(tmp_path, body, {})), "AB")
        assert out["elements"] == 2 and any("left out B" in w for w in out["warnings"])

    def test_a_font_the_engine_cannot_set_falls_back_and_says_so(self, tmp_path, monkeypatch):
        from cli_anything_inkstitch.errors import BinaryError

        def broken(*_a, **_k):
            raise BinaryError("batch_lettering", 1, "boom")
        monkeypatch.setattr(lettering_engine, "_render", broken)
        font = _font(tmp_path, _layer("A", "M0,70 L10,40", path='style="fill:none;stroke:#000"'), {})
        _, _, out = _compose(tmp_path, str(font), "AA")
        assert out["elements"] == 2 and any("boom" in w for w in out["warnings"])
