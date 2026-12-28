"""Letters that failed the puff checks: a V's foot sewn crossed over, a B's bowl running on over its
stem, corners left without a cap, a 9 closing on itself. Evidence: docs/evidence/puff-strength/NOTES.md."""
from __future__ import annotations

import math

import pytest

shapely = pytest.importorskip("shapely")
from shapely.geometry import LineString, box  # noqa: E402

from cli_anything_inkstitch.embroidery import puff as pf  # noqa: E402
from cli_anything_inkstitch.embroidery import puff_check as pc  # noqa: E402
from test_glyph_columns import FONT  # noqa: E402
from test_puff_check import _cli, _found, _project, _sat, engine  # noqa: E402
from test_route_repair import INK, _doc  # noqa: E402

# the foot of a V: 9 mm wide, 3 mm long, slanted; both rails drawn top to bottom
FOOT_A, FOOT_B = [(10, 10), (13.5, 13)], [(19, 10), (16.5, 13)]
SLANT_A, SLANT_B = [(10, 10), (14.5, 13)], [(19, 11.5), (14.8, 13)]


def _d(*lines):
    return " ".join("M " + " L ".join(f"{x},{y}" for x, y in ln) for ln in lines)


def _circle(r, n=72, start=0.0, sweep=360.0, cx=30.0, cy=30.0):
    return [(cx + r * math.cos(math.radians(start + sweep * k / n)),
             cy + r * math.sin(math.radians(start + sweep * k / n))) for k in range(n + 1)]


class TestRails:
    def test_a_near_tie_is_settled_by_the_end_edges(self):
        for a, b in ((FOOT_A, FOOT_B), (SLANT_A, SLANT_B)):
            for given in (b, b[::-1]):
                assert pf._orient(a, given) == b

    def test_a_long_column_keeps_the_engines_own_choice(self):
        a, b = [(0, 0), (30, 0)], [(0, 4), (30, 4)]
        assert pf._orient(a, b[::-1]) == b and pf.rails_param(a, b[::-1]) == ""

    def test_width_of_a_column_that_touches_itself(self):
        """A 9: the bowl comes back to the stem's own rail. The nearest point of the whole other rail
        said 0.7 mm; the stroke is 4 mm wide all along."""
        def rail(r):                    # round, then straight on over its own start
            x, y = _circle(r, sweep=330)[-1]
            return [*_circle(r, sweep=330), (x + 5, y + 5 * math.sqrt(3))]
        outer, inner = rail(10), rail(6)
        assert LineString(inner).distance(shapely.Point(outer[2])) < 3        # the trap is there
        widths = [w for _s, w, _p in pf.width_profile(outer, inner)]
        assert min(widths) == pytest.approx(4.0, abs=0.1) and max(widths) == pytest.approx(4.0, abs=0.1)

    def test_a_pinched_column_is_still_refused(self, tmp_path):
        """The tolerance and the local width must not hide a real pinch."""
        d = _d([(5, 10), (15, 10), (20, 11.3), (25, 11.3), (30, 10), (40, 10)],
               [(5, 14), (15, 14), (20, 12.7), (25, 12.7), (30, 14), (40, 14)])
        proj, _ = _project(tmp_path, _sat("p", d))
        assert "too_narrow" in _found(pc.check_puff(proj, ids=["p"], stitches=False), "error")


class TestEnds:
    def test_a_covered_tail_is_cut_back_into_the_join(self):
        a, b = [(0, 0), (30, 0)], [(0, 4), (30, 4)]
        got = pf.trim_covered_ends(a, b, box(20, -5, 40, 10), 1.0)
        assert got[2][0] == 0 and got[2][1] == pytest.approx(10 - pf.JOIN_OVERLAP_MM, abs=0.25)
        assert got[0][-1][0] == pytest.approx(20 + pf.JOIN_OVERLAP_MM, abs=0.25)

    @pytest.mark.parametrize("others", [box(29, -5, 40, 10),       # a join of the right depth
                                        box(20, -5, 40, 3),        # only part of the width covered
                                        box(-5, -5, 40, 10)])      # nothing of it would be left
    def test_nothing_else_is_cut(self, others):
        assert pf.trim_covered_ends([(0, 0), (30, 0)], [(0, 4), (30, 4)], others, 1.0) is None

    def test_the_part_of_an_end_that_sticks_out_gets_a_cap(self):
        cap = ([(28.5, 0), (28.5, 6)], [(30.5, 0), (30.5, 6)])
        got = pf.exposed_cap(cap, box(29, 3, 40, 10), 1.0)
        assert got[1][0] == (30.5, 0) and 3 <= got[1][1][1] <= 3.5
        assert pf.exposed_cap(cap, box(29, 0.5, 40, 10), 1.0) is None      # 0.5 mm: nothing to cap
        assert pf.exposed_cap(cap, box(29, -1, 40, 10), 1.0) is None

    def test_cap_spacing_on_a_slant(self):
        square = ([(0, 0), (0, 4)], [(2, 0), (2, 4)])
        slant = ([(0, 0), (4, 4)], [(2, 0), (6, 4)])
        steep = ([(0, 0), (12, 4)], [(2, 0), (14, 4)])
        assert pf.cap_spacing(square) == pf.CAP_SPACING_MM
        assert pf.cap_spacing(slant) == pytest.approx(pf.CAP_SPACING_MM * math.sin(math.pi / 4), abs=1e-3)
        assert pf.cap_spacing(steep) == pf.CAP_SPACING_MIN_MM

    def test_no_rung_across_the_hole_of_a_loop(self):
        a, b = _circle(10, sweep=340), _circle(6, sweep=340)
        for r in pf.even_rungs(a, b, 1.0):
            assert LineString(r).length < 4.6


def test_routed_piece_says_which_way_its_rails_run():
    """auto_satin leaves a V's foot as a short wide piece whose rails the engine would pair crossed."""
    from cli_anything_inkstitch.svg.route_repair import _rail_lines, _rails_opposite, repair_routed_satins
    before = _doc(("s", "M 7,0 L 8,3 L 10,20 M 16,0 L 10,3 L 12,20 M 7,2.5 L 11.5,2.5 M 8,10 L 12,10"))
    after = _doc(("foot", "M 7,0 L 8,3 M 16,0 L 10,3"), ("arm", "M 8,3 L 10,20 M 10,3 L 12,20"))
    foot, arm = after.getroot()

    def opposite(e):
        lines, ri = _rail_lines(e)
        return _rails_opposite(e, *(lines[k] for k in ri))
    assert opposite(foot)                                     # both rails are drawn top to bottom
    out = repair_routed_satins(before, after, 0.3)
    assert out["turned"] == ["foot"] and not opposite(foot)
    assert foot.get(f"{{{INK}}}reverse_rails") == "none" and arm.get(f"{{{INK}}}reverse_rails") is None


def _crossings(proj):
    """Stitches of a satin's zigzag that cross the next one, as the engine sews it."""
    from cli_anything_inkstitch.artifact.design_model import stitch_sequence
    pts = [p for b in stitch_sequence(proj)["blocks"] for path in b["paths"] for p in path]
    segs = [LineString([p, q]) for p, q in zip(pts, pts[1:]) if math.dist(p, q) > 1.5]
    return sum(s.crosses(t) for s, t in zip(segs, segs[2:]))


@engine
class TestEngine:
    def test_the_engine_reads_reverse_rails(self, tmp_path):
        """A slanted piece wider than it is long: left to itself the engine crosses every stitch, told
        "none" (what puff's caps and the route repair write) it sews straight."""
        a, b = [(20, 10), (20, 13)], [(29, 10), (20.5, 13)]
        assert pf._orient_engine(a, b)[0] != b and pf.rails_param(a, b) == "none"
        got = {}
        for name, extra in (("auto", ""), ("told", 'inkstitch:reverse_rails="none"')):
            (tmp_path / name).mkdir()
            proj, _ = _project(tmp_path / name, _sat("p", _d(a, b), extra))
            got[name] = _crossings(proj)
        assert got["told"] == 0 < 3 < got["auto"]

    def test_a_closed_ring_column(self, tmp_path):
        """A satin ring has no ends: it used to stop with an internal error (KeyError 'outward')."""
        proj, _ = _project(tmp_path, _sat("o", _d(_circle(10), _circle(14))), puff="o")
        assert not _found(pc.check_puff(proj), "error")

    @pytest.mark.skipif(FONT is None or "DejaVuSans-Bold" not in FONT, reason="DejaVu Sans Bold not installed")
    @pytest.mark.parametrize("ch", ["V", "B", "4", "9"])
    def test_letters_that_failed_pass(self, tmp_path, ch):
        proj, _ = _project(tmp_path, "")
        _cli("tools", "text-to-satin", "--project", proj, "--font", FONT, "--text", ch,
             "--height-mm", "25", "--color", "#1565c0")
        _cli("tools", "raise-lettering", "--project", proj, "--style", "puff", "--ids", "text0")
        assert not [f for f in pc.check_puff(proj)["findings"] if f["severity"] == "error"]


@pytest.mark.skipif(FONT is None or "DejaVuSans-Bold" not in FONT, reason="DejaVu Sans Bold not installed")
def test_a_spiked_end_is_trimmed():
    """The B's upper bowl ended on a 21.6 mm rung; the stroke is 5.9 mm wide."""
    from cli_anything_inkstitch.trace import glyph_columns as gc
    from test_ball_dots import _uncorrected
    b = gc.trim_spiked_ends(_uncorrected(FONT, "B", 25))      # plan_text picks a plan without the spike
    assert b.check["spikes_trimmed"] and max(max(c.widths()) for c in b.columns) < 12
    assert gc.trim_spiked_ends(b).check == b.check                # nothing left to trim
