"""Thin parts of small serif lettering set from a font (SL-1a): feet, hairline joins and tails were
cut off whole where a letter gets narrower than 0.4 mm (Lora 5 mm "K" had no arm)."""

import math
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.trace import glyph_columns as gc

pytest.importorskip("cli_anything_inkstitch.planner.art_columns")
from cli_anything_inkstitch.trace import thin_parts as tp  # noqa: E402

FONTS = Path(__file__).parent / "fixtures" / "fonts"
LORA = FONTS / "Lora[wght].ttf"


def _plan(text, mm, font=LORA, **kw):
    return gc.plan_text(gc.static_font(font, None), text, mm, **kw)


@pytest.fixture(scope="module")
def lora():
    text = "KwlnhTC"
    return {on: dict(zip(text, _plan(text, 5, thin_parts=on))) for on in (False, True)}


class TestLora5mm:
    def test_nothing_is_lost(self, lora):
        for ch in "wlnhTC":
            lt = lora[True][ch]
            assert lt.ok and tp.lost_mm(lt) == 0, ch

    def test_control_the_old_plan_lost_an_arm_a_stroke_and_a_tail(self, lora):
        for ch in "KwC":
            assert tp.lost_mm(lora[False][ch]) > 2, ch
        assert tp.lost_mm(lora[True]["K"]) < 0.3 * tp.lost_mm(lora[False]["K"])
        assert not lora[False]["T"].ok          # sewed as a fill

    def test_a_stem_ends_in_one_bar_across_its_foot(self, lora):
        lt = lora[True]["l"]
        ys = [y for c in lt.contours for _x, y in c]
        feet = [c for c in lt.columns if max(y for _x, y in c.left + c.right) < min(ys) + 0.6]
        assert len(feet) == 1
        xs = [x for x, _y in feet[0].left]
        assert max(xs) - min(xs) > 1.0

    def test_it_sews_no_new_crossings(self, lora):
        from cli_anything_inkstitch.trace import satin_sim
        for ch, lt in lora[True].items():
            old = lora[False][ch]
            now = sum(satin_sim.column_crossings(c) for c in lt.columns if not c.closed)
            assert now <= (sum(satin_sim.column_crossings(c) for c in old.columns if not c.closed) if old.ok else 0), ch


def test_plain_and_bold_letters_are_left_alone():
    font = FONTS / "Lato-Black.ttf"
    for mm in (6, 15):
        old, new = (_plan("RSae3", mm, font, thin_parts=on) for on in (False, True))
        assert [[c.left + c.right for c in lt.columns] for lt in old] == \
            [[c.left + c.right for c in lt.columns] for lt in new]


def test_a_serif_bent_off_its_stem_is_a_hook_and_a_curve_is_not():
    def column(mid, w=0.7):
        left, right = [], []
        for i, p in enumerate(mid):
            a, b = mid[max(i - 1, 0)], mid[min(i + 1, len(mid) - 1)]
            n = math.dist(a, b)
            nx, ny = (a[1] - b[1]) / n * w / 2, (b[0] - a[0]) / n * w / 2
            left.append((p[0] + nx, p[1] + ny))
            right.append((p[0] - nx, p[1] - ny))
        return gc.PlannedColumn(left, right, False)
    assert tp.hooked_ends(column([(0, 0), (0.6, 0), (0.7, -0.6), (0.7, -1.3), (0.7, -2), (0.7, -3)])) == 1
    arc = [(2 * math.cos(t / 8 * math.pi / 2), 2 * math.sin(t / 8 * math.pi / 2)) for t in range(9)]
    assert tp.hooked_ends(column(arc)) == 0


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch not installed")
def test_the_engine_sews_the_foot(tmp_path, monkeypatch):
    """An "l", 5 mm: in the machine file, thread lies past both sides of the stem at the foot; planned
    without the rule (the control) it does not."""
    import pyembroidery as pe

    from cli_anything_inkstitch.cli import root

    def foot_mm(name):
        svg, proj, out = (tmp_path / f"{name}.{e}" for e in ("svg", "json", "dst"))
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="20mm" viewBox="0 0 75.59 75.59"/>')
        for args in (["document", "open", "--project", proj, "--svg", svg],
                     ["tools", "text-to-satin", "--project", proj, "--font", LORA, "--height-mm", "5", "--text", "l"],
                     ["export", "file", "--project", proj, "--format", "dst", "--out", out]):
            r = CliRunner().invoke(root, ["--json", *map(str, args)])
            assert r.exit_code == 0, r.output
        pts = [(x / 10, y / 10) for x, y, c in pe.read(str(out)).stitches if c & 0xFF == pe.STITCH]
        low = max(y for _x, y in pts)
        foot = [x for x, y in pts if y > low - 0.5]
        return max(foot) - min(foot)
    new = foot_mm("new")
    monkeypatch.setattr(tp, "complete", lambda planned, *_a: planned)
    old = foot_mm("old")
    assert new > old + 0.4, (old, new)
