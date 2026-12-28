"""Small serif lettering traced from a picture (SL-1): "Rowing", 6 mm tall, cut from the A-1 river
logo. It sewed with the "w" as a thin line, no dot on the "i", scraps for feet, and the arch of the
"n" folded over its stem."""

import json
import math
from pathlib import Path

import numpy as np
import pytest
from click.testing import CliRunner
from PIL import Image, ImageDraw

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.trace import glyph_columns as gc
from cli_anything_inkstitch.trace import image_import as ii

pytest.importorskip("cli_anything_inkstitch.planner.art_columns")
FIX = Path(__file__).parent / "fixtures" / "image_import"
PX_PER_MM = 14


def _shapes(png, **kw):
    """[(id, contours mm)] of a traced picture, left to right."""
    from cli_anything_inkstitch.commands import tools_lettering as tl
    tree, _kd, _r = ii.import_image(png, width_mm=Image.open(png).width / PX_PER_MM, **kw)
    out = [(el.get("id"), tl._path_contours_mm(el, ii.PX_PER_MM)) for el, _f in tl._filled_shapes(tree.getroot(), None)]
    return sorted(out, key=lambda s: min(x for c in s[1] for x, _y in c))


@pytest.fixture(scope="module")
def rowing():
    """{letter: plan}; "." is the dot of the "i"."""
    shapes = _shapes(FIX / "rowing.png")
    assert len(shapes) == 7
    return dict(zip("Rowi.ng" if len(shapes[3][1][0]) > len(shapes[4][1][0]) else "Row.ing", gc.plan_shapes(shapes)))


def _size(c):
    x, y = np.array(c.left + c.right).T
    return np.ptp(x), np.ptp(y)


class TestRowing:
    def test_every_letter_is_a_satin_that_covers_it(self, rowing):
        from cli_anything_inkstitch.commands.tools_lettering import _hairline_run, _sews_as_fill
        for ch, lt in rowing.items():
            assert lt.ok and lt.columns, ch
            assert _hairline_run(lt, {}) is None and not _sews_as_fill(lt, {}, "fill"), ch
            assert lt.check["sewable_bare_pct"] < 10, ch

    @pytest.mark.parametrize("letter,feet", [("R", 1), ("i", 1), ("n", 2)])
    def test_feet_are_whole_bars(self, rowing, letter, feet):
        bars = [c for c in rowing[letter].columns if _size(c)[0] > 1.4 and _size(c)[1] < 0.6]
        assert len(bars) == feet

    def test_the_stem_of_the_n_is_one_column(self, rowing):
        assert any(_size(c)[1] > 3.3 and _size(c)[0] < 0.9 for c in rowing["n"].columns)


def test_a_failed_thin_letter_is_cut_another_way():
    """A bold serif "a" was sewn without its stem: 49 % bare."""
    shapes = _shapes(FIX / "bold_serif_ha.png")
    a = gc.plan_shapes(shapes)[1]
    assert a.ok and a.check["sewable_bare_pct"] < 10


class TestHairline:
    def test_a_line_is_a_line_and_a_letter_is_not(self):
        t = np.linspace(0, math.pi, 80)
        arc = [(math.cos(a) * 10.2, math.sin(a) * 10.2) for a in t] + [(math.cos(a) * 9.8, math.sin(a) * 9.8) for a in t[::-1]]
        assert gc.hairline_centre([arc])
        w = _shapes(FIX / "rowing.png")[2][1]
        assert gc.outline_width_mm(w) < gc.MIN_SATIN_MM       # as thin as a hairline
        assert gc.hairline_centre(w) is None

    def test_a_good_satin_half_a_mm_wide_stays_satin(self):
        from cli_anything_inkstitch.commands.tools_lettering import _hairline_run
        for width, line in ((0.6, False), (0.4, True)):
            bar = [(0, 0), (20, 0), (20, width), (0, width)]
            lt = gc.plan_shapes([("bar", [bar])])[0]
            assert bool(_hairline_run(lt, {})) is line


class TestDetails:
    """0.1 mm per px. Pieces under the 1.4 mm² speck limit."""

    @staticmethod
    def _png(path):
        im = Image.new("RGB", (400, 200), "white")
        d = ImageDraw.Draw(im)
        d.rectangle((50, 60, 59, 119), fill="black")          # a stem...
        d.rectangle((50, 40, 58, 48), fill="black")           # ...its dot, 0.8 mm²
        d.rectangle((100, 60, 139, 119), fill="black")
        d.rectangle((108, 70, 117, 78), fill="white")         # an eye 0.8 mm from the outside
        d.rectangle((300, 60, 308, 68), fill="black")         # a speck on its own
        im.save(path)

    def _specks(self, tmp_path, **kw):
        self._png(tmp_path / "d.png")
        return sorted(s["bbox_px"][0] // 10 for s in ii.import_image(tmp_path / "d.png", width_mm=40, **kw)[2].specks)

    def test_dot_and_eye_stay_and_the_lone_speck_goes(self, tmp_path):
        assert self._specks(tmp_path) == [30]

    def test_a_limit_given_by_hand_is_kept_to(self, tmp_path):
        assert self._specks(tmp_path, keep_details=False) == [5, 10, 30]


def test_a_thin_bar_has_no_tip_to_trim():
    from cli_anything_inkstitch.planner import columns as col
    from cli_anything_inkstitch.planner.art_columns import TIP_SHARE, trim_tips

    def trimmed(widths, **kw):
        c = col.Column(pairs=[((x, w / 2), (x, -w / 2)) for x, w in enumerate(widths)],
                       curve=[False] * len(widths), closed=False)
        return trim_tips(c, **kw).pairs
    foot = [0.35, 0.35, 0.5, 0.35, 0.35]
    assert len(trimmed(foot)) < 5                            # control: only the stem's part was left
    assert len(trimmed(foot, share=TIP_SHARE)) == 5
    taper = [0.05, 1.0, 1.0, 1.0, 1.0]
    assert trimmed(taper, share=TIP_SHARE) == trimmed(taper)  # a real tip still goes


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_the_engine_sews_the_word(tmp_path):
    """The engine's stitches against the picture. Control: with only one stroke of the
    "w" left, it does not pass."""
    from cli_anything_inkstitch.cli import root

    def cli(*a):
        r = CliRunner().invoke(root, ["--json", *a])
        assert r.exit_code == 0, r.output
        return json.loads(r.output)
    png, proj = FIX / "rowing.png", tmp_path / "p.json"
    cli("document", "import-image", "--project", str(proj), "--image", str(png),
        "--width-mm", f"{440 / PX_PER_MM:.3f}")
    shapes = cli("tools", "shapes-to-satin", "--project", str(proj))["shapes"]
    assert {s["stitch"] for s in shapes} == {"satin"}
    good = cli("artwork", "check", "--project", str(proj), "--art", str(png))
    assert good["passed"] and not good["spots"]

    from lxml import etree
    svg = json.loads(proj.read_text())["svg_path"]
    tree = etree.parse(svg)
    w = max((g for g in tree.getroot().iter("{*}g") if (g.get("id") or "").endswith("_sat")), key=len)
    for p in list(w)[1:]:
        w.remove(p)                                          # one stroke of the "w" is all that is left
    cut, proj2 = tmp_path / "cut.svg", tmp_path / "cut.json"
    tree.write(cut)
    cli("document", "open", "--project", str(proj2), "--svg", str(cut))
    assert not cli("artwork", "check", "--project", str(proj2), "--art", str(png))["passed"]
