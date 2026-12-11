"""P6-8: `font batch --template` sews each name into a design (a cap logo).

The engine's Batch Lettering renders into whatever document it is given and
lays the name along a path labeled "batch lettering"
(lib/extensions/batch_lettering.py, lib/extensions/lettering_along_path.py
TextAlongPath); embroidery/batch.py place_on_template adds that path under
the art. Also the gaps the gate found around it: engine SVG output baked for
raw-d readers, font display names, and the cap text check on engine
lettering groups.
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import batch as bl

MM = 96 / 25.4
INK = "{http://www.inkscape.org/namespaces/inkscape}"


def logo_svg(units="px") -> str:
    """A 40 x 20 mm filled block at (10, 10) mm in a 60 x 40 mm px-unit doc."""
    w, h = 60 * MM, 40 * MM
    size = f'width="{w:.3f}" height="{h:.3f}"' if units == "px" else 'width="60mm" height="40mm"'
    vb = f"0 0 {w:.3f} {h:.3f}" if units == "px" else "0 0 60 40"
    x0, y0, x1, y1 = (10 * MM, 10 * MM, 50 * MM, 30 * MM) if units == "px" else (10, 10, 50, 30)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" {size} viewBox="{vb}">'
            f'<metadata/><path id="logo" style="fill:#0f4678;stroke:none" '
            f'd="M {x0},{y0} L {x1},{y0} L {x1},{y1} L {x0},{y1} Z"/></svg>')


class TestPlace:
    def test_adds_a_centred_line_under_the_art_before_it(self):
        out, info = bl.place_on_template(logo_svg(), max_w=30, max_h=8, gap_mm=3)
        r = etree.fromstring(out.encode())
        line = r.xpath(".//*[@inkscape:label='batch lettering']",
                       namespaces={"inkscape": INK[1:-1]})
        assert len(line) == 1 and info["added"]
        x0, y0, x1, y1 = [float(v) for v in
                          line[0].get("d").replace("M", "").replace("L", "").replace(",", " ").split()]
        assert y0 == y1 == pytest.approx(33 * MM, abs=0.01)      # art bottom 30 mm + gap
        assert (x0 + x1) / 2 == pytest.approx(30 * MM, abs=0.01)  # art centre
        assert (x1 - x0) / MM == pytest.approx(30 + bl.LINE_SLACK_MM, abs=0.01)
        assert info["line_mm"] == pytest.approx(30 + bl.LINE_SLACK_MM)
        # sews first: before the art in document order (cap: bottom up)
        kids = [c.get("id") for c in r if isinstance(c.tag, str) and c.get("id")]
        assert kids.index("batch_lettering_line") < kids.index("logo")
        # the canvas grew to hold the name
        assert float(r.get("viewBox").split()[3]) >= (33 + 8) * MM

    def test_keeps_the_designs_own_path(self):
        svg = logo_svg().replace(
            "</svg>", '<path id="mine" inkscape:label="batch lettering" '
                      f'd="M 0,{35 * MM} L {50 * MM},{35 * MM}"/></svg>')
        out, info = bl.place_on_template(svg, max_w=None, max_h=8, gap_mm=3)
        assert out == svg and not info["added"]
        assert info["line_mm"] == pytest.approx(50, abs=0.01)

    def test_refuses_a_non_px_document(self):
        with pytest.raises(ValueError, match="px-unit"):
            bl.place_on_template(logo_svg("mm"), max_w=30, max_h=8, gap_mm=3)

    def test_needs_a_width_to_size_the_line(self):
        with pytest.raises(ValueError, match="max-width"):
            bl.place_on_template(logo_svg(), max_w=None, max_h=8, gap_mm=3)


class FakeEngine:
    def __init__(self, width):
        self.width = width
        self.templates = []

    def run(self, binary, texts, font_name, pct, formats, align, trim, template=None):
        self.templates.append(template)
        return {i: {f: json.dumps(pct).encode() for f in formats} for i, _ in enumerate(texts)}

    def extents(self, data, ext):
        return {"width_mm": self.width, "height_mm": 5.0, "stitches": 1}


META = {"name": "Fake", "dir": "/x", "size": 20, "min_scale": 0.5, "max_scale": 1.3}


def test_a_name_longer_than_the_line_is_an_error(monkeypatch):
    """TextAlongPath starts the name at (line - name) / 2; negative wraps it
    from the line's far end without any error from the engine."""
    eng = FakeEngine(width=60.0)
    monkeypatch.setattr(bl, "run_engine", eng.run)
    monkeypatch.setattr(bl, "extents_mm", eng.extents)
    with pytest.raises(ValueError, match="wrap"):
        bl.batch("bin", ["LONGNAME"], META, max_w=None, max_h=5, formats=["dst"],
                 template="<svg/>", line_mm=50.0)
    eng2 = FakeEngine(width=40.0)
    monkeypatch.setattr(bl, "run_engine", eng2.run)
    monkeypatch.setattr(bl, "extents_mm", eng2.extents)
    rows = bl.batch("bin", ["NAME"], META, max_w=None, max_h=5, formats=["dst"],
                    template="<svg/>", line_mm=50.0)
    assert rows[0]["design_stitches"] == 1
    # fitted on the blank document, the final render into the template
    assert eng2.templates[0] is None and eng2.templates[-1] == "<svg/>"


def test_resolve_font_takes_the_display_name(tmp_path, monkeypatch):
    """The engine's Batch Lettering takes font.json "name"
    (lib/lettering/utils.py get_font_by_name); `brand create
    --font-primary "TT Directors"` used to fail on it."""
    from cli_anything_inkstitch.embroidery import lettering
    fdir = tmp_path / "fonts" / "my_font_dir"
    fdir.mkdir(parents=True)
    (fdir / "font.json").write_text(json.dumps({"name": "My Font"}), encoding="utf-8")
    monkeypatch.setattr(lettering, "custom_fonts_dir", lambda: tmp_path / "fonts")
    monkeypatch.setattr(lettering, "shipped_fonts_dir", lambda _b=None: None)
    assert lettering.resolve_font("My Font") == fdir
    assert lettering.resolve_font("my_font_dir") == fdir
    with pytest.raises(FileNotFoundError):
        lettering.resolve_font("No Such Font")


def test_cap_text_check_sees_engine_lettering_groups():
    """A name from the engine's lettering (g inkstitch:lettering, letters
    inkstitch:letter-group="glyph" labeled with their character) is checked
    like a text-to-satin group; before P6-8 it was skipped."""
    from cli_anything_inkstitch.lint import lettering_heights
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" '
           'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
           'xmlns:inkstitch="http://inkstitch.org/namespace">'
           '<g id="g1" inkstitch:lettering="{}"><g transform="scale(0.5)">'
           '<g id="glyph" inkscape:label="A" inkstitch:letter-group="glyph">'
           '<path id="p" d="M 0,0 L 0,10 M 2,0 L 2,10"/></g></g></g></svg>')
    got = lettering_heights(etree.fromstring(svg.encode()), 1.0)
    assert [(g.get("id"), h) for g, h in got] == [("g1", pytest.approx(5.0))]
    plain = svg.replace(' inkstitch:lettering="{}"', "")
    assert lettering_heights(etree.fromstring(plain.encode()), 1.0) == []    # control


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def test_name_sews_into_the_design_under_the_art_first(self, tmp_path):
        """Differential against the logo alone and the name alone: the template
        file holds both (stitches add up within the travel between them), it is
        as tall as logo + gap + name, the name block comes first and sits at
        the bottom. The baked SVG output exports the same plan as the engine's
        own DST (within the 0.1 mm DST grid)."""
        import pyembroidery as pe

        tpl = tmp_path / "logo.svg"
        tpl.write_text(logo_svg(), encoding="utf-8")
        names = tmp_path / "n.txt"
        names.write_text("BO\n", encoding="utf-8")
        base = ["--json", "font", "batch", "--font", "Barstitch Bold", "--names", str(names),
                "--max-width-mm", "30", "--max-height-mm", "8", "--formats", "dst,svg"]
        alone = CliRunner().invoke(root, [*base, "--out-dir", str(tmp_path / "a")])
        both = CliRunner().invoke(root, [*base, "--out-dir", str(tmp_path / "b"),
                                         "--template", str(tpl), "--gap-mm", "3"])
        assert alone.exit_code == 0, alone.output
        assert both.exit_code == 0, both.output
        a = json.loads(alone.output)["names"][0]
        b = json.loads(both.output)["names"][0]
        assert b["scale_pct"] == a["scale_pct"] and b["height_mm"] == a["height_mm"]
        assert b["design_height_mm"] == pytest.approx(20 + 3 + a["height_mm"], abs=1.0)
        assert b["design_stitches"] > a["stitches"] + 500          # the 40 x 20 mm fill
        pat = pe.read(str(tmp_path / "b" / "001-BO.dst"))
        st = pat.stitches
        first_block = []
        for x, y, c in st:
            if (c & pe.COMMAND_MASK) == pe.COLOR_CHANGE:
                break
            if (c & pe.COMMAND_MASK) == pe.STITCH:
                first_block.append(y)
        assert min(first_block) > max(y for _x, y, _c in st) - a["height_mm"] * 10 - 2  # name
        # baked SVG -> same plan
        svg = (tmp_path / "b" / "001-BO.svg").read_text(encoding="utf-8")
        assert "transform=" not in svg.split("</metadata>")[-1].replace("<use", "")
        proj = str(tmp_path / "p.json")
        for args in (["document", "open", "--project", proj, "--svg",
                      str(tmp_path / "b" / "001-BO.svg")],
                     ["export", "file", "--project", proj, "--format", "dst",
                      "--out", str(tmp_path / "re.dst"), "--no-engine-check"]):
            r = CliRunner().invoke(root, ["--json", *args])
            assert r.exit_code == 0, r.output
        re_st = pe.read(str(tmp_path / "re.dst")).stitches
        assert len(re_st) == len(st)
        assert max(max(abs(p[0] - q[0]), abs(p[1] - q[1])) for p, q in zip(st, re_st)) <= 1


class CapEngine:
    """Capitals 20 mm at 100 %; "Jo" hangs a 5 mm descender below them."""

    def run(self, binary, texts, font_name, pct, formats, align, trim, template=None):
        return {i: {f: json.dumps([t, pct]).encode() for f in formats} for i, t in enumerate(texts)}

    def extents(self, data, ext):
        t, pct = json.loads(data)
        h = 25.0 if t.startswith("J") else 20.0
        return {"width_mm": 10.0 * len(t) * pct / 100, "height_mm": h * pct / 100, "stitches": 1}


def test_height_by_cap_gives_a_set_one_letter_height(monkeypatch):
    """P6-8b: with the full height in the box, the J's descender shrinks "Jo"
    (control); held to the capital height, it gets its set-mate's scale."""
    eng = CapEngine()
    monkeypatch.setattr(bl, "run_engine", eng.run)
    monkeypatch.setattr(bl, "extents_mm", eng.extents)
    full = bl.batch("bin", ["Bo", "Jo"], META, max_w=None, max_h=15, formats=["dst"])
    assert full[0]["scale_pct"] == 75 and full[1]["scale_pct"] == 60          # control
    cap = bl.batch("bin", ["Bo", "Jo"], META, max_w=None, max_h=15, formats=["dst"],
                   height_by="cap")
    assert [r["scale_pct"] for r in cap] == [75, 75]
    assert all(r["fits"] and r["cap_height_mm"] == 15.0 for r in cap)
    assert cap[1]["height_mm"] == 18.75          # the descender still sews, below the box
    with pytest.raises(ValueError):
        bl.batch("bin", ["Bo"], META, max_w=None, max_h=12, formats=["dst"], height_by="x")


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_engine_height_by_cap_on_the_gate_names(tmp_path):
    """The gate's case with the engine: TT Directors in a 12 mm box. By full
    height "Jo Ann" sews at a smaller scale than "Bo" (control); by capital
    height both share one scale and their capitals measure the same."""
    names = tmp_path / "n.txt"
    names.write_text("Bo\nJo Ann\n", encoding="utf-8")

    def run(mode):
        r = CliRunner().invoke(root, ["--json", "font", "batch", "--font", "TT Directors",
                                      "--names", str(names), "--max-height-mm", "12",
                                      "--height-by", mode, "--suggest", "0",
                                      "--out-dir", str(tmp_path / mode)])
        assert r.exit_code == 0, r.output
        return json.loads(r.output)["names"]

    full = run("extent")
    assert full[1]["scale_pct"] < full[0]["scale_pct"]                        # control
    cap = run("cap")
    assert cap[0]["scale_pct"] == cap[1]["scale_pct"]
    assert cap[0]["cap_height_mm"] == cap[1]["cap_height_mm"] <= 12.05
    assert cap[1]["height_mm"] > cap[0]["height_mm"]                          # the J hangs
