"""tools puff --fills: a solid shape over foam as fill, satin border and satin rays
(embroidery/puff_fill.py)."""
from __future__ import annotations

import math

import pytest

shapely = pytest.importorskip("shapely")
from lxml import etree  # noqa: E402
from shapely.geometry import LineString, Point, Polygon, box  # noqa: E402

from cli_anything_inkstitch.embroidery import puff as pf  # noqa: E402
from cli_anything_inkstitch.embroidery import puff_check as pc  # noqa: E402
from cli_anything_inkstitch.embroidery import puff_fill as fl  # noqa: E402
from tests.test_puff_check import INK, _cli, _found, _project, engine  # noqa: E402


def _star(n, big, small, c=30.0):
    return [(c + (small if k % 2 else big) * math.cos(math.pi * k / n - math.pi / 2),
             c + (small if k % 2 else big) * math.sin(math.pi * k / n - math.pi / 2)) for k in range(2 * n)]


def _path(i, pts, extra=""):
    return f'<path id="{i}" d="M {" L ".join(f"{x:.3f},{y:.3f}" for x, y in pts)} Z" fill="#f5b400" {extra}/>'


DISC = '<circle id="s" cx="30" cy="30" r="14" fill="#f5b400"/>'
SUN = _star(10, 25, 14)
HEART = ('<path id="s" fill="#f5b400" d="M 30,50 C 5,32 8,12 20,12 C 26,12 30,17 30,20 '
         'C 30,17 34,12 40,12 C 52,12 55,32 30,50 Z"/>')


def _ids(svg):
    return [e.get("id") for e in etree.parse(str(svg)).iter() if e.get("id")]


def _cover(parts):
    return shapely.union_all([*parts["fill"], *(pf.outline_polygon(a, b) for a, b in parts["rays"]),
                              *(Polygon(b).symmetric_difference(Polygon(a)) for a, b, _r in parts["borders"])])


class TestSplit:
    def test_the_settings_exist_in_the_engine(self):
        """Mined, not made up: every name written is a param of the engine's fill."""
        from cli_anything_inkstitch.schema.cache import load_schema
        names = {p["name"] if isinstance(p, dict) else p
                 for t in load_schema()["stitch_types"].values() for p in t.get("params", t)}
        assert set(fl.fill_settings()) <= names

    @pytest.mark.parametrize("shape,rays,borders", [
        (Point(30, 30).buffer(14, 64), 0, 1),
        (Point(30, 30).buffer(20, 64).difference(Point(30, 30).buffer(7, 64)), 0, 2),
        (Polygon(SUN), 10, 1),
        (box(10, 10, 50, 45), 0, 1),
    ])
    def test_the_parts_cover_the_shape_and_nothing_else(self, shape, rays, borders):
        parts = fl.split_shape(shape, 1.0)
        assert (len(parts["rays"]), len(parts["borders"]), len(parts["fill"])) == (rays, borders, 1)
        got = _cover(parts)
        assert shape.difference(got.buffer(0.02)).area < 0.005 * shape.area
        assert got.difference(shape.buffer(0.02)).area < 0.005 * shape.area

    def test_units(self):
        k = 96 / 25.4
        mm = fl.split_shape(Point(30, 30).buffer(14, 64), 1.0)
        px = fl.split_shape(Point(30 * k, 30 * k).buffer(14 * k, 64), 1 / k)
        assert px["fill"][0].area / k / k == pytest.approx(mm["fill"][0].area, rel=1e-3)

    def test_rungs_fan_round_a_notch(self):
        """A heart's notch: a whole arc of the inner edge faces one corner. With one rung there the
        stitches slanted across 5.8 mm and left the foam uncut."""
        L = Polygon([(5, 5), (45, 5), (45, 25), (25, 25), (25, 45), (5, 45)])
        _a, _b, rungs = fl.split_shape(L, 1.0)["borders"][0]
        assert sum(Point(r[1]).distance(Point(25, 25)) < 1 for r in rungs) >= 3
        lines = [LineString(r) for r in rungs]
        assert not any(p.intersects(q) for p, q in zip(lines, lines[1:]))

    def test_a_needle_thin_ray_ends_blunt(self):
        thin = fl._blunt([(0, 0), (3, 11)], [(6, 0), (3, 11)], 1.0)
        assert math.dist(thin[0][-1], thin[1][-1]) == pytest.approx(fl.BLUNT_MM, abs=0.05)
        wide = [(0, 0), (4, 5)], [(8, 0), (4, 5)]
        assert fl._blunt(*wide, 1.0) == wide

    def test_a_bar_between_two_wide_parts_is_a_column(self):
        parts = fl.split_shape(shapely.union_all([box(5, 5, 25, 25), box(25, 12, 35, 17),
                                                  box(35, 5, 55, 25)]), 1.0)
        assert (len(parts["rays"]), len(parts["borders"]), len(parts["fill"])) == (1, 2, 2)

    def test_a_satin_width_shape_is_refused(self):
        with pytest.raises(fl.CannotPuff, match="satin width"):
            fl.split_shape(box(10, 28, 50, 33), 1.0)


class TestCommand:
    def test_a_fill_is_refused_unless_asked_for(self, tmp_path):
        proj, svg = _project(tmp_path, DISC)
        before = svg.read_bytes()
        r = _cli("tools", "puff", "--project", proj, "--ids", "s", ok=False)
        assert r.exit_code and "satin column" in r.output and svg.read_bytes() == before

    def test_dry_run_undo_and_a_second_run(self, tmp_path):
        proj, svg = _project(tmp_path, DISC)
        go = ("tools", "puff", "--project", proj, "--ids", "s", "--fills")
        before = etree.canonicalize(from_file=str(svg))
        _cli(*go, "--dry-run")
        assert etree.canonicalize(from_file=str(svg)) == before
        out = _cli(*go)
        assert out["fills"] == [{"id": "s", "columns": ["s_puff_border"]}]
        after = etree.canonicalize(from_file=str(svg))
        _cli(*go)
        assert etree.canonicalize(from_file=str(svg)) == after
        _cli("session", "undo", "--project", proj)
        _cli("session", "undo", "--project", proj)
        assert "s_puff_border" not in _ids(svg) and "circle" in svg.read_text()

    def test_the_fill_sews_first_then_rays_then_border(self, tmp_path):
        proj, svg = _project(tmp_path, _path("s", SUN))
        _cli("tools", "puff", "--project", proj, "--ids", "s", "--fills")
        ids = [i for i in _ids(svg) if i == "s" or i.startswith("s_puff") and "cap" not in i]
        assert ids[0] == "s" and ids[-1] == "s_puff_border" and len(ids) == 12
        s = next(e for e in etree.parse(str(svg)).iter() if e.get("id") == "s")
        assert s.get(f"{INK}fill_underlay") == "False" and s.get(f"{INK}row_spacing_mm") == "0.2"

    def test_an_outline_is_not_sewn_under_the_border(self, tmp_path):
        proj, _ = _project(tmp_path, DISC.replace("/>", ' stroke="#00c"/>'))
        r = _cli("tools", "puff", "--project", proj, "--ids", "s", "--fills", ok=False)
        assert r.exit_code and "outline" in r.output


@engine
class TestEngine:
    @pytest.mark.parametrize("body", [
        DISC, _path("s", SUN), HEART,
        '<g transform="translate(60 0) scale(-1 1) rotate(20 30 30)">'
        '<rect id="s" x="14" y="16" width="32" height="26" fill="#c00"/></g>'],
        ids=["disc", "sun", "heart", "mirrored-rect"])
    def test_whole_shape_is_covered_and_the_foam_is_cut(self, tmp_path, body):
        proj, _ = _project(tmp_path, body)
        _cli("tools", "puff", "--project", proj, "--ids", "s", "--fills")
        out = pc.check_puff(proj)
        assert out["stitches_checked"] and not _found(out, "error")

    def test_the_check_sees_an_open_fill_and_a_missing_border(self, tmp_path):
        """The control: the same design made worse must not pass."""
        from tests.test_puff_check import _edit
        proj, svg = _project(tmp_path, DISC)
        _cli("tools", "puff", "--project", proj, "--ids", "s", "--fills")
        _edit(proj, svg, lambda by: by["s"].set(f"{INK}row_spacing_mm", "2"))
        out = pc.check_puff(proj)
        assert "foam_shows" in _found(out, "error")
