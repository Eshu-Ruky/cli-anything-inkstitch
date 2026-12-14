"""P1-26g: auto_satin's satin cut drops a column's end piece or leaves a rung read as a rail
(lib/elements/satin_column.py SatinColumn.split / _add_rung / rail_indices); svg/route_repair.py
rewrites those pieces from their source columns. And text-to-satin's own columns: the engine read 7
of 4,757 census columns with a rung for a rail (trace/glyph_columns.py _rails_read_first).
Evidence: docs/evidence/P1-26g/NOTES.md."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.svg.units import satin_rail_indices

shapely = pytest.importorskip("shapely")

from cli_anything_inkstitch.artifact.gate import flatten_path  # noqa: E402
from cli_anything_inkstitch.svg.route_repair import repair_routed_satins  # noqa: E402

needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not found")
K = 96 / 25.4
INK = "http://inkstitch.org/namespace"
LORA = Path(__file__).parent / "fixtures" / "fonts" / "Lora[wght].ttf"


def _doc(*paths):
    body = "".join(f'<path id="{i}" inkstitch:satin_column="True" d="{d}"/>' for i, d in paths)
    return etree.ElementTree(etree.fromstring(
        f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="{INK}">{body}</svg>'))


def _lines(d):
    return [flatten_path(c) for c in re.split(r"(?=M)", d) if c.strip()]


def _rails(d):
    ls = _lines(d)
    return [ls[i] for i in sorted(satin_rail_indices(ls))]


# A straight column, rails 0..40 along x, 10 apart, rungs every 10; its right end slanted (the top rail
# runs 6 further than the bottom one, as Lora "Y"'s arm does past its last rung).
SRC = ("M 0,0 L 46,0 M 0,10 L 40,10 M 10,-1 L 10,11 M 20,-1 L 20,11 M 30,-1 L 30,11")


class TestRepairPieces:
    def test_dropped_end_piece_is_sewn_by_its_neighbour(self):
        """split() returns None for a piece with a rail under zigzag_spacing, so the column's slanted
        tip is never sewn: the piece before it is stretched over it."""
        before = _doc(("s", SRC))
        after = _doc(("p1", "M 0,0 L 25,0 M 0,10 L 25,10 M 10,-1 L 10,11 M 20,-1 L 20,11 "
                            "M 15,-1 L 15,11"),
                     ("p2", "M 25,0 L 40,0 M 25,10 L 38,10 M 30,-1 L 30,11 M 33,-1 L 33,11 M 36,-1 L 36,11"))
        out = repair_routed_satins(before, after, 0.3)
        assert out["extended"] == ["p2"] and not out["rebuilt"] and not out["unrepaired"]
        p2 = next(e for e in after.getroot().iter() if e.get("id") == "p2")
        top, bottom = _rails(p2.get("d"))
        assert max(x for x, _ in top) == pytest.approx(46) and max(x for x, _ in bottom) == pytest.approx(40)
        p1 = next(e for e in after.getroot().iter() if e.get("id") == "p1")
        assert p1.get("d").startswith("M 0,0 L 25,0")            # a good piece is left as written

    def test_rung_read_as_rail_is_rebuilt(self):
        """_add_rung scales a short rung by 3; crossing an original rung it crosses three paths and
        rail_indices takes it (and the other long line) for the rails: C059 Bold "A" 8 mm."""
        before = _doc(("s", SRC))
        bad = "M 20,0 L 30,0 M 21,-30 L 23,40 M 20,10 L 30,10 M 22,-1 L 22,11 M 28,-1 L 28,11"
        ls = _lines(bad)
        assert sorted(satin_rail_indices(ls)) != [0, 2]         # the engine's rule picks the long rung
        after = _doc(("p0", "M 0,0 L 20,0 M 0,10 L 20,10 M 10,-1 L 10,11 M 5,-1 L 5,11 M 15,-1 L 15,11"),
                     ("p", bad),
                     ("p2", "M 30,0 L 46,0 M 30,10 L 40,10 M 33,-1 L 33,11 M 36,-1 L 36,11 M 39,-1 L 39,11"))
        out = repair_routed_satins(before, after, 0.3)
        assert out == {"rebuilt": ["p"], "extended": [], "unrepaired": []}
        d = next(e for e in after.getroot().iter() if e.get("id") == "p").get("d")
        top, bottom = _rails(d)
        assert {round(top[0][1]), round(bottom[0][1])} == {0, 10}
        assert min(x for x, _ in top) == pytest.approx(20) and max(x for x, _ in top) == pytest.approx(30)

    def test_opposite_rails_and_crossing_rungs(self):
        """A rail drawn backwards (the engine pairs it reversed, _get_rails_to_reverse) and two of the
        source's rungs crossing each other (each then crosses three paths, so the engine's rule would
        take them for the rails): the dropped end is still added to the right piece, rails first."""
        src = "M 0,0 L 40,0 M 40,10 L 0,10 M 10,-1 L 10,11 M 31,-1 L 29,11 M 29,-1 L 31,11 M 20,-1 L 20,11"
        before = _doc(("s", src))
        after = _doc(("p1", "M 0,0 L 25,0 M 25,10 L 0,10 M 10,-1 L 10,11 M 20,-1 L 20,11 M 15,-1 L 15,11"),
                     ("p2", "M 25,0 L 36,0 M 36,10 L 25,10 M 28,-1 L 28,11"))
        out = repair_routed_satins(before, after, 0.3)
        assert out == {"rebuilt": [], "extended": ["p2"], "unrepaired": []}
        d = next(e for e in after.getroot().iter() if e.get("id") == "p2").get("d")
        ls = _lines(d)
        assert sorted(satin_rail_indices(ls)) == [0, 1]
        assert ls[0][0] == pytest.approx((25, 0)) and ls[0][-1] == pytest.approx((40, 0))
        assert ls[1][0] == pytest.approx((40, 10)) and ls[1][-1] == pytest.approx((25, 10))
        assert all(-1.5 < y < 11.5 for line in ls[2:] for _, y in line)   # no rung reaching out


class TestRailRule:
    def test_rung_through_a_rail_vertex_counts_as_crossing(self):
        """shapely's intersects (the engine's) is true for a touch; ours read a rung that passes
        through a rail's vertex as missing it, and then the rung as a rail (C059 Bold "r" 8 mm)."""
        rails = [[(0, 0), (5, 0), (10, 0)], [(0, 10), (10, 10)]]
        rung = [(5, 0), (5, 11)]
        assert sorted(satin_rail_indices(rails + [rung])) == [0, 1]


class TestWriterRailsFirst:
    def test_crossing_rungs_are_thinned(self):
        from cli_anything_inkstitch.trace.glyph_columns import _rails_read_first
        d = "M 0,0 L 40,0 M 0,15 L 40,15 M 18,-1 L 22,16 M 22,-1 L 18,16"
        assert sorted(satin_rail_indices(_lines(d))) == [2, 3]     # the X is read as the rails
        fixed = _rails_read_first(d, 0.2)
        assert sorted(satin_rail_indices(_lines(fixed))) == [0, 1]

    def test_rung_just_reaching_a_rail_is_lengthened(self):
        from cli_anything_inkstitch.trace.glyph_columns import _rails_read_first
        d = "M 0,0 L 40,0 M 0,10 L 40,10 M 20,-1 L 20,10.05"
        fixed = _rails_read_first(d, 0.2)
        rung = _lines(fixed)[2]
        assert max(y for _, y in rung) == pytest.approx(10.25)

    def test_a_sound_column_is_left_alone(self):
        from cli_anything_inkstitch.trace.glyph_columns import _rails_read_first
        d = "M 0,0 L 40,0 M 0,10 L 40,10 M 10,-1 L 10,11 M 20,-1 L 20,11 M 30,-1 L 30,11"
        assert _rails_read_first(d, 0.2) == d


# ------------------------------------------------------------------ engine-backed differentials

def _project(tmp_path, w_mm=40, h_mm=40, body=""):
    svg = tmp_path / "t.svg"
    svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="{INK}" '
                   f'width="{w_mm}mm" height="{h_mm}mm" viewBox="0 0 {w_mm * K:.4f} {h_mm * K:.4f}">'
                   f'{body}</svg>')
    proj = tmp_path / "t.json"
    r = CliRunner().invoke(root, ["document", "open", "--project", str(proj), "--svg", str(svg)])
    assert r.exit_code == 0, r.output
    return proj


def _drops(proj, tmp_path):
    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
    out = tmp_path / "plan.svg"
    r = CliRunner().invoke(root, ["--json", "preview", "generate", "--project", str(proj), "--out", str(out)])
    assert r.exit_code == 0, r.output
    p = extract_stitch_blocks(out.read_bytes())
    return [pt for b in p["blocks"] for path in b["paths"] for pt in path]


@needs_binary
class TestEngineDifferential:
    def test_crossing_rungs_sew_between_the_rails_once_thinned(self, tmp_path):
        """The engine sews the X of two crossing rungs as the column; thinned, it sews the rails."""
        from cli_anything_inkstitch.trace.glyph_columns import _rails_read_first
        d = "M 20,20 L 100,20 M 20,50 L 100,50 M 56,18 L 64,52 M 64,18 L 56,52"
        spans = []
        for dd in (d, _rails_read_first(d, 0.5)):
            (tmp_path / str(len(spans))).mkdir()
            proj = _project(tmp_path / str(len(spans)), body=f'<path id="c" style="fill:none;stroke:#000" '
                                                             f'inkstitch:satin_column="True" d="{dd}"/>')
            xs = [x for x, _ in _drops(proj, tmp_path / str(len(spans)))]
            spans.append(max(xs) - min(xs))
        assert spans[0] < 20 and spans[1] > 70

    def _routed_drops(self, tmp_path, font, ch, h, repair, monkeypatch):
        import cli_anything_inkstitch.svg.route_repair as R
        import cli_anything_inkstitch.svg.units as U
        if not repair:
            monkeypatch.setattr(R, "repair_routed_satins", lambda *a, **k: {})
            monkeypatch.setattr(U, "check_scale_drift", lambda *a, **k: None)
        sub = tmp_path / ("rep" if repair else "raw"); sub.mkdir()
        proj = _project(sub, 3 * h + 10, 3 * h + 10)
        r = CliRunner().invoke(root, ["--json", "tools", "text-to-satin", "--project", str(proj), "--font",
                                      str(font), "--text", ch, "--height-mm", str(h), "--fallback", "satin"])
        assert r.exit_code == 0, r.output
        assert json.loads(r.output)["routed_letters"] == 1
        monkeypatch.undo()
        return [(x / K, y / K) for x, y in _drops(proj, sub)]

    def test_slanted_arm_tip_is_sewn(self, tmp_path, monkeypatch):
        """Lora "Y" 8 mm: auto_satin drops the left arm's last piece (0.6 mm past its last rung); the
        repaired route sews to the tip. text-to-satin used to fail on it (drift check)."""
        raw = self._routed_drops(tmp_path, LORA, "Y", 8, False, monkeypatch)
        rep = self._routed_drops(tmp_path, LORA, "Y", 8, True, monkeypatch)
        assert min(x for x, _ in raw) - min(x for x, _ in rep) > 0.4

    def test_rung_read_as_rail_no_longer_sews_above_the_hook(self, tmp_path, monkeypatch):
        """C059 Bold "f" 8 mm: a piece of the hook is sewn to an added rung that reaches 0.8 mm above
        the letter; repaired, the plan stays inside it. text-to-satin used to fail on it."""
        from cli_anything_inkstitch.regress.census import find_font
        font = find_font("C059-Bold.otf")
        if font is None:
            pytest.skip("C059 Bold (fonts-urw-base35) not installed")
        raw = self._routed_drops(tmp_path, font, "f", 8, False, monkeypatch)
        rep = self._routed_drops(tmp_path, font, "f", 8, True, monkeypatch)
        assert min(y for _, y in rep) - min(y for _, y in raw) > 0.5
