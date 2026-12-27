"""`artwork check`: the stitches against the original artwork.

The thread here is laid by hand (rows 0.3 mm apart), so each test knows the
right answer: the clean design must read as clean, and every planted fault as
the kind it is, where it is. The scale itself: docs/evidence/A-1.
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

pytest.importorskip("resvg_py")
np = pytest.importorskip("numpy")
from PIL import Image, ImageDraw  # noqa: E402

from cli_anything_inkstitch.cli import root  # noqa: E402
from cli_anything_inkstitch.embroidery import artwork_check as ac  # noqa: E402

RED, BLUE = "#c81e1e", "#1e46c8"
# x0, y0, x1, y1 in mm: two "letters" 6 mm apart and a small dot
A, B, DOT = (5, 5, 15, 25), (21, 5, 31, 25), (36, 5, 38, 7)


def rows(box, step=0.3, grow=0.0):
    x0, y0, x1, y1 = box
    x0, x1 = x0 - grow, x1 + grow
    out, y, k = [], y0 + 0.15, 0
    while y < y1:
        out += [(x0, y), (x1, y)] if k % 2 == 0 else [(x1, y), (x0, y)]
        y, k = y + step, k + 1
    return out


def design(*, grow=0.0, a=RED, b=BLUE):
    return [{"color": a, "paths": [rows(A, grow=grow)]},
            {"color": b, "paths": [rows(B, grow=grow), rows(DOT, grow=grow)]}]


SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="45mm" height="30mm" viewBox="0 0 45 30">'
       + "".join(f'<rect x="{x0}" y="{y0}" width="{x1 - x0}" height="{y1 - y0}" fill="{c}"/>'
                 for (x0, y0, x1, y1), c in ((A, RED), (B, BLUE), (DOT, BLUE))) + "</svg>")


@pytest.fixture()
def art(tmp_path):
    p = tmp_path / "art.svg"
    p.write_text(SVG)
    return ac.load_art(str(p))


def score(art, blocks, **kw):
    kw.setdefault("page_origin_mm", (0.0, 0.0))
    return ac.compare(art, blocks, **kw).payload


def test_clean_design_is_clean(art):
    p = score(art, design())
    assert p["spots"] == [] and p["score"] >= 9.5 and p["passed"]
    assert p["placement"]["how"] == "page"


@pytest.mark.parametrize("grow", [0.2, 0.4])
def test_pull_compensation_is_not_a_fault(art, grow):
    assert score(art, design(grow=grow))["spots"] == []


def test_missing_shape(art):
    p = score(art, [design()[0], {"color": BLUE, "paths": [rows(DOT)]}])
    (sp,) = p["spots"]
    assert sp["kind"] == "missing" and sp["of_shape"] > 0.9 and not p["passed"]
    assert sp["bbox_mm"] == pytest.approx(B, abs=0.3)


def test_missing_dot_fails_though_it_is_a_speck(art):
    p = score(art, [design()[0], {"color": BLUE, "paths": [rows(B)]}])
    assert [s["kind"] for s in p["spots"]] == ["missing"] and p["score"] < 8


def test_bold_letter_sewn_as_a_line(tmp_path):
    """Every point of it is within the tolerance of thread; it still is not it."""
    bar = (36, 5, 37.3, 20)
    p = tmp_path / "a.svg"
    p.write_text(SVG.replace(f'<rect x="{DOT[0]}" y="{DOT[1]}" width="2" height="2"',
                             f'<rect x="{bar[0]}" y="{bar[1]}" width="1.3" height="15"'))
    thin = ac.load_art(str(p))

    def with_bar(path):
        return [design()[0], {"color": BLUE, "paths": [rows(B), path]}]
    assert score(thin, with_bar(rows(bar)))["spots"] == []
    got = score(thin, with_bar([(36.65, 5), (36.65, 20)]))
    assert [(s["kind"], s.get("thin")) for s in got["spots"]] == [("missing", True)] and not got["passed"]


def test_loose_thread_between_shapes(art):
    blocks = design()
    blocks[0]["paths"].append([(15, 10), (21, 10)])
    p = score(art, blocks)
    assert [s["kind"] for s in p["spots"]] == ["extra"]


def test_short_thread_between_near_shapes_is_seen(tmp_path):
    """1.2 mm apart: every bit of the thread is within the edge tolerance."""
    left, right = (5, 5, 15, 25), (16.2, 5, 26, 25)
    p = tmp_path / "a.svg"
    p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="31mm" height="30mm" viewBox="0 0 31 30">'
                 + "".join(f'<rect x="{a}" y="{b}" width="{c - a}" height="{d - b}" fill="{RED}"/>'
                           for a, b, c, d in (left, right)) + "</svg>")
    near = ac.load_art(str(p))
    blocks = [{"color": RED, "paths": [rows(left), rows(right)]}]
    assert score(near, blocks)["spots"] == []
    blocks[0]["paths"].append([(14, 12), (17, 12.4)])
    (sp,) = score(near, blocks)["spots"]
    assert sp["kind"] == "extra" and sp["short_thread"]


def test_stitch_along_an_edge_is_no_loose_thread(art):
    blocks = design()
    blocks[0]["paths"].append([(4.9, 5), (4.7, 15), (4.9, 25)])
    assert score(art, blocks)["spots"] == []


def test_wrong_color(art):
    p = score(art, design(b="#14a03c"))
    assert {s["kind"] for s in p["spots"]} == {"color"} and not p["passed"]
    assert p["spots"][0]["thread_color"] == "#14a03c"


def test_closed_hole(tmp_path):
    p = tmp_path / "o.svg"
    p.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="20mm" viewBox="0 0 20 20">'
                 f'<path fill="{RED}" fill-rule="evenodd" d="M4 4H16V16H4Z M9.4 9.4H10.6V10.6H9.4Z"/></svg>')
    blocks = [{"color": RED, "paths": [rows((4, 4, 16, 16))]}]
    (sp,) = score(ac.load_art(str(p)), blocks)["spots"]
    assert sp["kind"] == "extra" and sp["closed_hole"]


def test_moved_design_is_found_mirrored_is_not(art):
    def each(f):
        return [{**b, "paths": [[f(*q) for q in p] for p in b["paths"]]} for b in design()]
    away = score(art, each(lambda x, y: (x + 200, y - 80)), page_origin_mm=None)
    assert away["spots"] == [] and away["placement"]["how"] == "fit"
    bigger = score(art, each(lambda x, y: (x * 1.5, y * 1.5)), page_origin_mm=None)
    assert bigger["placement"]["scale"] == pytest.approx(1.5, abs=0.02)
    assert not score(art, each(lambda x, y: (45 - x, y)), page_origin_mm=None)["passed"]


def test_unknown_size_does_not_double_the_compensation(tmp_path):
    """A ring and its middle, both 0.45 mm fat, artwork a plain picture."""
    im = Image.new("RGB", (900, 900), "white")
    d = ImageDraw.Draw(im)
    d.rectangle([75, 75, 825, 825], fill=RED)
    d.rectangle([165, 165, 735, 735], fill=BLUE)
    im.save(tmp_path / "a.png")
    # 15 px per mm: outer 5-55, inner 11-49. The red border is sewn last.
    g = 0.45
    border = [(5 - g, 5 - g, 55 + g, 11 + g), (5 - g, 49 - g, 55 + g, 55 + g),
              (5 - g, 11, 11 + g, 49), (49 - g, 11, 55 + g, 49)]
    blocks = [{"color": BLUE, "paths": [rows((11, 11, 49, 49))]},
              {"color": RED, "paths": [rows(b) for b in border]}]
    p = ac.compare(ac.load_art(str(tmp_path / "a.png")), blocks).payload
    assert p["counts"]["color"] == 0 and p["passed"]
    assert p["placement"]["width_mm"] == pytest.approx(60, rel=0.01)


def test_sewn_backdrop_does_not_move_the_artwork(tmp_path):
    im = Image.new("RGB", (450, 300), "white")
    d = ImageDraw.Draw(im)
    for box, c in ((A, RED), (B, BLUE), (DOT, BLUE)):
        d.rectangle([v * 10 for v in box], fill=c)
    im.save(tmp_path / "a.png")
    blocks = [{"color": "#ffffff", "paths": [rows((0, 0, 45, 30))]}, *design()]
    p = ac.compare(ac.load_art(str(tmp_path / "a.png")), blocks).payload
    assert p["spots"] == [] and p["backdrop_sewn_mm2"] > 500


def test_command_on_a_machine_file(tmp_path):
    pyembroidery = pytest.importorskip("pyembroidery")
    pat = pyembroidery.EmbPattern()
    for n, b in enumerate(design()):
        if n:
            pat.color_change()
        for p in b["paths"]:
            pat.trim()
            pat.add_stitch_absolute(pyembroidery.JUMP, *(v * 10 for v in p[0]))
            for q in p:
                pat.add_stitch_absolute(pyembroidery.STITCH, *(v * 10 for v in q))
    pat.end()
    dst, svg, png = tmp_path / "d.dst", tmp_path / "a.svg", tmp_path / "out" / "d.png"
    pyembroidery.write(pat, str(dst))
    svg.write_text(SVG)
    r = CliRunner().invoke(root, ["--json", "artwork", "check", "--file", str(dst), "--art", str(svg),
                                  "--out", str(png), "--strict"])
    assert r.exit_code == 0, r.output
    got = json.loads(r.output)
    assert got["passed"] and got["color_match"] is None and Image.open(png).width > 1000
    # a letter short of it
    svg.write_text(SVG.replace("</svg>", f'<rect x="8" y="26" width="25" height="3" fill="{RED}"/></svg>'))
    r = CliRunner().invoke(root, ["--json", "artwork", "check", "--file", str(dst), "--art", str(svg),
                                  "--strict"])
    assert r.exit_code != 0


def test_no_artwork_is_a_clear_error(tmp_path):
    r = CliRunner().invoke(root, ["--json", "artwork", "check", "--file", str(tmp_path / "x.dst"),
                                  "--art", str(tmp_path / "none.png")])
    assert r.exit_code != 0 and "artwork not found" in r.output
