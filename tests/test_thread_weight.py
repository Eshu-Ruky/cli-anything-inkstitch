"""T-1: thread weight per colour, the spacing it leads to, and the worksheet's advice."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import thread_weight as tw
from cli_anything_inkstitch.embroidery import worksheet as ws

from test_resize import SQUARE, _attrs, _cli, _col, _points, _project, _row_spacing

REF = Path(__file__).parent / "fixtures" / "reference"
needs_engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")


def _run(*a):
    r = _cli(*a)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


def _weight(proj, *a):
    return _run("document", "set-thread-weight", "--project", proj, *a)


def _pick(svg):
    return {c: r["weight"] for c, r in tw.pick(tw.baked(etree.parse(str(svg)))).items()}


def _bars(n, h, w=0.8, y=10):
    """n separate narrow satins, h mm tall: small lettering nobody marked."""
    return "".join(
        f'<path id="b{i}" d="M{5 + 4 * i},{y} v{h} M{5 + 4 * i + w},{y} v{h}" fill="none" '
        f'stroke="#00f" stroke-width="0.3" inkstitch:satin_column="True"/>' for i in range(n))


class TestPick:
    def test_marked_lettering_goes_by_its_height(self):
        assert _pick(REF / "small_lettering.svg") == {"#222222": 60}      # 4.2 mm line
        assert set(_pick(REF / "cap_logo.svg").values()) == {40}          # 9.5 mm letters

    def test_unmarked_small_shapes(self, tmp_path):
        for body, want in ((_bars(5, 4), 60),          # small and thin
                           (_bars(2, 4), 40),          # two are a tip, not lettering
                           (_bars(5, 12), 40),         # thin but tall
                           (_bars(5, 4, w=2), 40)):    # small but wide
            _, svg = _project(tmp_path, body)
            assert _pick(svg) == {"#0000ff": want}

    def test_thin_ends_of_a_large_letter_are_not_small_text(self, tmp_path):
        # the same five bars, joined by a wide stem into one 20 mm shape
        stem = ('<path id="stem" d="M3,2 h22 M3,22 h22" fill="none" stroke="#00f" '
                'stroke-width="0.3" inkstitch:satin_column="True"/>')
        serifs = _bars(5, 4, y=2)
        assert _pick(_project(tmp_path, serifs)[1]) == {"#0000ff": 60}    # control
        assert _pick(_project(tmp_path, serifs + stem)[1]) == {"#0000ff": 40}

    def test_only_the_colour_with_the_detail(self, tmp_path):
        proj, _ = _project(tmp_path, SQUARE + _bars(5, 4))
        d = _weight(proj, "--dry-run")
        assert {c: r["weight"] for c, r in d["colors"].items()} == {"#cc0000": 40, "#0000ff": 60}
        assert d["needle"] == "65/9"
        assert set(d["changed"]) == {f"b{i}" for i in range(5)}

    def test_measured_in_mm_whatever_the_document_unit(self, tmp_path):
        svg = tmp_path / "px.svg"
        svg.write_text((_project(tmp_path, _bars(5, 4))[1]).read_text()
                       .replace('viewBox="0 0 60 60">', 'viewBox="0 0 600 600"><g transform="scale(10)">')
                       .replace("</svg>", "</g></svg>"))
        assert _pick(svg) == {"#0000ff": 60}

    def test_text_too_small_for_any_thread_is_said(self):
        assert "too small even for 60" in tw.warnings_for(
            {"#000000": {"weight": 60, "smallest_text_mm": 2.5}})[0]
        assert "needs 60 weight" in tw.warnings_for(
            {"#000000": {"weight": 40, "smallest_text_mm": 4.0}})[0]


class TestSpacing:
    def test_scales_with_the_makers_density(self):
        z, r = "zigzag_spacing_mm", "row_spacing_mm"
        assert tw.spacing_change(z, None, 60) == "0.35"
        assert tw.spacing_change(z, "0.45", 60) == "0.39"
        assert tw.spacing_change(z, None, 30) == "0.5"
        assert tw.spacing_change(r, None, 60) == "0.22"
        assert tw.spacing_change(z, "0.2", 60) is None       # puff is left alone
        assert tw.spacing_change(z, None, 40) is None

    def test_going_back_restores_every_value(self, tmp_path):
        body = SQUARE + _col("a", 45, 3) + _col("p", 52, 3, 'inkstitch:zigzag_spacing_mm="0.2"')
        proj, svg = _project(tmp_path, body)
        before = {i: _attrs(svg, i) for i in ("sq", "a", "p")}
        d = _weight(proj, "60")
        assert set(d["changed"]) == {"sq", "a"}
        assert _attrs(svg, "a")["zigzag_spacing_mm"] == "0.35"
        assert _weight(proj, "60")["changed"] == {}          # not applied twice
        _weight(proj, "30")
        assert _attrs(svg, "a")["zigzag_spacing_mm"] == "0.5"     # from 0.4, not from 0.35
        _weight(proj, "40")
        assert {i: _attrs(svg, i) for i in before} == before

    def test_one_undo_takes_all_of_it_back(self, tmp_path):
        proj, svg = _project(tmp_path, SQUARE)
        before = _attrs(svg, "sq")
        _weight(proj, "60")
        _run("session", "undo", "--project", proj)
        assert _attrs(svg, "sq") == before
        assert "thread_plan" not in json.loads(Path(proj).read_text())["session"]

    def test_gradient_rows_are_left_alone(self, tmp_path):
        proj, _ = _project(tmp_path, SQUARE.replace("/>", ' inkstitch:end_row_spacing_mm="1"/>'))
        assert _weight(proj, "60")["changed"] == {}


TL = {"width_mm": 50.0, "height_mm": 50.0, "stitches": 10, "colors": 3, "threads": [
    {"index": i, "name": "", "number": "", "manufacturer": "", "hex": h}
    for i, h in enumerate(("#cc0000", "#0000ff", "#cc0000"), 1)]}
MACHINE = {"stitches": 9, "trims": 0, "jumps": 0, "stops": 0, "color_changes": 2,
           "blocks": [{"stitches": 3, "trims": 0, "jumps": 0}] * 3}


def _sheet(colors, session=None, choice="auto"):
    w = {"choice": choice, "warnings": [], "density_planned": True,
         "colors": {c: {"weight": n, "reason": ""} for c, n in colors.items()}}
    return ws.build(TL, MACHINE, session or {}, title="t", fmt="dst", spm=800, weights=w)


class TestSheet:
    def test_mixed_weights_name_their_threads(self, tmp_path):
        d = _sheet({"#cc0000": 40, "#0000ff": 60})
        assert d["thread_use"]["text"] == "40 weight for threads 1 and 3, 60 weight for thread 2"
        assert d["thread_use"]["needle"] == "65/9"
        assert [t["weight"] for t in d["threads"]] == [40, 60, 40]
        out = tmp_path / "s.pdf"
        ws.render_pdf(d, [[((0, 0), (9, 9))]] * 3, str(out))
        if shutil.which("pdftotext"):
            text = subprocess.run(["pdftotext", str(out), "-"], capture_output=True, text=True,
                                  check=True).stdout
            for want in ("60 weight for thread 2", "65/9 for the whole design", "60 wt"):
                assert want in text

    def test_one_weight(self):
        u = _sheet({"#cc0000": 40, "#0000ff": 40})["thread_use"]
        assert (u["text"], u["needle"]) == ("40 weight for every thread", "75/11")

    def test_metallic_thread_gets_no_needle_number(self):
        assert _sheet({}, {"thread_palette": "Madeira FS Metallic"})["thread_use"]["needle"] is None

    def test_a_stated_weight_is_followed(self):
        assert tw.choice_of({"context": {"thread": "60wt polyester"}}) == 60
        assert tw.choice_of({"context": {"thread": "polyester"}}) == "auto"
        assert tw.choice_of({"context": {"thread": "60wt"}, "thread_plan": {"choice": 40}}) == 40


@needs_engine
class TestEngine:
    def test_rows_close_up_and_return(self, tmp_path):
        proj, _ = _project(tmp_path, SQUARE)
        before = _points(proj)
        _weight(proj, "60")
        assert _row_spacing(_points(proj), 15, 35) == pytest.approx(0.22, rel=0.05)
        _weight(proj, "40")
        assert _points(proj) == before
        assert _row_spacing(before, 15, 35) == pytest.approx(0.25, rel=0.05)

    def test_satin_sews_closer(self, tmp_path):
        proj, _ = _project(tmp_path, _col("a", 20, 3))
        n = len(_points(proj))
        _weight(proj, "60")
        assert len(_points(proj)) / n == pytest.approx(0.4 / 0.35, rel=0.05)

    def test_sheet_follows_the_design(self, tmp_path):
        # a palette renames the threads; the weights must still find their colour
        proj, _ = _project(tmp_path, SQUARE + _bars(5, 4, y=45))
        _run("document", "set-palette", "--project", proj, "--palette", "Madeira Polyneon")
        out = str(tmp_path / "w.pdf")
        d = _run("export", "worksheet", "--project", proj, "--out", out)
        assert [t["weight"] for t in d["threads"]] == [40, 60]
        assert not d["thread_use"]["density_planned"] and "set-thread-weight" in d["thread_use"]["warnings"][0]
        _weight(proj)
        after = _run("export", "worksheet", "--project", proj, "--out", out)
        assert after["thread_use"]["density_planned"] and after["thread_use"]["warnings"] == []
        assert after["threads"][1]["stitches"] > d["threads"][1]["stitches"]
        assert after["threads"][0]["stitches"] == d["threads"][0]["stitches"]
