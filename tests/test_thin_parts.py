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


# SL-1b: what SL-1a still left bare, bent or filled. Shapes drawn here, so no font is needed.

def _letter(contours, *columns):
    return gc.PlannedLetter("x", [gc.PlannedColumn(a, b, False) for a, b in columns], contours, True, {})


def _stem(x0, x1, y0, y1, n=10):
    ys = [y0 + (y1 - y0) * k / n for k in range(n + 1)]
    return [(x0, y) for y in ys], [(x1, y) for y in ys]


#  an "I" with a 0.3 mm foot: stem 0.7 mm wide, foot 1.9 mm
FOOTED = [[(0, 0), (1.9, 0), (1.9, 0.3), (1.3, 0.3), (1.3, 5), (0.6, 5), (0.6, 0.3), (0, 0.3)]]


def test_a_stem_that_stops_short_runs_on_into_its_foot():
    foot = ([(0.02, 0.3), (1, 0.3), (1.88, 0.3)], [(0.02, 0), (1, 0), (1.88, 0)])
    lt = _letter(FOOTED, _stem(0.6, 1.3, 0.6, 5), foot)
    new = tp.close_foot_gaps(lt)
    assert min(y for _x, y in new.columns[0].left) == pytest.approx(0.3 - tp.FOOT_KEEP_MM, abs=0.02)
    assert gc.plan_quality(new)["bare_pct"] < gc.plan_quality(lt)["bare_pct"]
    touching = _letter(FOOTED, _stem(0.6, 1.3, 0.2, 5), foot)
    assert tp.close_foot_gaps(touching) is touching


def test_an_upright_serif_gets_its_own_bar():
    """The end of an "L"'s arm, 0.35 mm thick and 1.2 mm high."""
    ell = [[(0, 0), (3.35, 0), (3.35, 1.2), (3, 1.2), (3, 0.5), (0.7, 0.5), (0.7, 5), (0, 5)]]
    xs = [0.6 + 2.7 * k / 9 for k in range(10)]
    arm = ([(x, 0.5) for x in xs], [(x, 0) for x in xs])
    lt = _letter(ell, _stem(0, 0.7, 0, 5), arm)
    assert tp.lost_mm(lt) > 0.6
    new = tp.add_feet(lt)
    assert len(new.columns) == 3 and tp.lost_mm(new) == 0


def test_a_bent_foot_becomes_a_bar_and_the_stem_runs_straight():
    mid = [(0.1, 4.8), (0.7, 4.8), (0.95, 4.4)] + [(0.95, 4 - 0.5 * k) for k in range(9)]
    left, right = [], []
    for i, p in enumerate(mid):
        a, b = mid[max(i - 1, 0)], mid[min(i + 1, len(mid) - 1)]
        n = math.dist(a, b)
        w = 0.15 if i < 2 else 0.35
        nx, ny = (a[1] - b[1]) / n * w, (b[0] - a[0]) / n * w
        left.append((p[0] + nx, p[1] + ny))
        right.append((p[0] - nx, p[1] - ny))
    top = [[(0, 5), (0, 4.65), (0.6, 4.65), (0.6, 0), (1.3, 0), (1.3, 5)]]
    lt = _letter(top, (left, right))
    assert tp.hooked_ends(lt.columns[0]) == 1
    new = tp.unhook(lt)
    assert sum(tp.hooked_ends(c) for c in new.columns) == 0 and len(new.columns) == 2


def test_a_stroke_planned_twice_is_sewn_once():
    lt = _letter([[(0, 0), (0.7, 0), (0.7, 5), (0, 5)], [(2, 0), (2.7, 0), (2.7, 5), (2, 5)]],
                 _stem(0, 0.7, 0, 5), _stem(2, 2.7, 0, 5), _stem(2.05, 2.65, 1, 3))
    lt.check["ok"] = True
    refused = gc.flag_stacked(lt)
    assert not refused.ok
    new = tp.drop_doubled(refused)
    assert new.ok and len(new.columns) == 2


def test_lora_6mm_sews_whole():
    """"B" had no bottom, "E" was a fill, "n" missed half a foot."""
    text = "BEn"
    for ch, lt in zip(text, _plan(text, 6)):
        assert lt.ok and tp.lost_mm(lt) == 0, ch
