"""svg/units.py satin_rail_indices / satin_parts: which subpaths of a satin are its rails.

The engine decides by crossings, not by position (lib/elements/satin_column.py
`SatinColumn.rail_indices`), so a satin drawn or re-ordered elsewhere may list a rung first.
Every reader of a satin's rails goes through satin_parts; the ones that took "the first two
subpaths" refused such a satin at the gate and in `tools puff` though it sews perfectly."""
import json
import random
import time

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.svg import units

RAIL_A, RAIL_B = "M 20,20 L 220,20", "M 20,40 L 220,40"
RUNG_1, RUNG_2, RUNG_3 = "M 50,15 L 50,45", "M 100,15 L 100,45", "M 150,15 L 150,45"
RAILS_FIRST = " ".join([RAIL_A, RAIL_B, RUNG_1, RUNG_2, RUNG_3])
RUNG_FIRST = " ".join([RUNG_1, RAIL_A, RUNG_2, RAIL_B, RUNG_3])

CASES = [
    ([(0, 0), (10, 0)], [(5, -1), (5, 1)]),            # plain crossing
    ([(0, 0), (10, 0)], [(5, 0), (5, 3)]),             # rung ends on the rail
    ([(0, 0), (5, 0), (10, 0)], [(5, -2), (5, 2)]),    # rung through the rail's vertex
    ([(0, 0), (10, 0)], [(4, 0), (12, 0)]),            # collinear overlap
    ([(0, 0), (10, 0)], [(11, 0), (12, 0)]),           # collinear, apart
    ([(0, 0), (10, 0)], [(10, 0), (12, 5)]),           # shared end point
    ([(0, 0), (10, 0)], [(10.0005, 0), (12, 5)]),      # apart, inside the box margin
    ([(0, 0), (10, 0)], [(10.01, 0), (12, 5)]),        # apart, outside the box margin
    ([(0, 0), (0, 0), (10, 0)], [(0, 0), (1, 1)]),     # repeated point
    ([(0, 0), (10, 10)], [(0, 10), (10, 0)]),          # X
    ([(0, 0), (10, 10)], [(0, 1), (10, 11)]),          # parallel
]


def _engine_says(a, b) -> bool:
    """The engine's own test."""
    shapely = pytest.importorskip("shapely.geometry")
    return shapely.LineString(a).intersects(shapely.LineString(b))


@pytest.mark.parametrize("a,b", CASES)
def test_intersection_matches_the_engine(a, b):
    assert units._polylines_intersect(a, b) == _engine_says(a, b)
    assert units._polylines_intersect(b, a) == _engine_says(b, a)


def test_a_single_point_is_no_line():
    assert not units._polylines_intersect([(0, 0)], [(0, 0), (1, 1)])


def test_intersection_matches_the_engine_on_random_polylines():
    rng = random.Random(7)
    for _ in range(3000):
        # a coarse grid makes touching, collinear and shared-vertex cases common
        grid = rng.random() < 0.5
        a, b = ([(rng.randint(0, 6), rng.randint(0, 6)) if grid
                 else (rng.uniform(0, 600), rng.uniform(0, 600))
                 for _ in range(rng.randint(2, 8))] for _ in range(2))
        assert units._polylines_intersect(a, b) == _engine_says(a, b), (a, b)


def test_rail_choice_is_fast_on_a_long_column():
    """Two 1200-point rails and 12 rungs; testing every segment pair took seconds."""
    rng = random.Random(3)
    left = [(i * 2.0, 50 + rng.uniform(-0.5, 0.5)) for i in range(1200)]
    right = [(x, y + 8) for x, y in left]
    rungs = [[(x, 45.0), (x, 63.0)] for x in range(100, 2300, 183)][:12]
    started = time.perf_counter()
    assert units.satin_rail_indices([rungs[0], left, *rungs[1:], right]) == [1, 13]
    assert time.perf_counter() - started < 1.0


class TestSatinParts:
    def test_rungs_in_any_order(self):
        assert units.satin_parts(RAILS_FIRST) == ([RAIL_A, RAIL_B], [RUNG_1, RUNG_2, RUNG_3])
        assert units.satin_parts(RUNG_FIRST) == ([RAIL_A, RAIL_B], [RUNG_1, RUNG_2, RUNG_3])

    def test_no_rungs_and_too_little(self):
        assert units.satin_parts(f"{RAIL_A} {RAIL_B}") == ([RAIL_A, RAIL_B], [])
        assert units.satin_parts(RAIL_A) == ([RAIL_A], [])

    def test_a_stray_point_is_not_a_rail(self):
        rails, _rest = units.satin_parts(f"M 5,5 {RAIL_A} {RAIL_B}")
        assert rails == [RAIL_A, RAIL_B]


def _project(tmp_path, d, name):
    svg, proj = tmp_path / f"{name}.svg", tmp_path / f"{name}.json"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
        'width="400px" height="200px" viewBox="0 0 400 200"><metadata/>'
        '<path id="a" style="fill:none;stroke:#aa0000;stroke-width:1" '
        f'inkstitch:satin_column="True" d="{d}"/></svg>')
    _cli("document", "open", "--project", str(proj), "--svg", str(svg))
    return str(proj)


def _cli(*args):
    r = CliRunner().invoke(root, ["--json", *args])
    assert r.exit_code == 0, r.output
    return json.loads(r.stdout)


class TestReadersIgnoreSubpathOrder:
    """The same satin, its subpaths listed in two orders, reads the same everywhere."""

    @pytest.fixture
    def both(self, tmp_path):
        return [_project(tmp_path, d, n) for n, d in (("rails", RAILS_FIRST), ("rung", RUNG_FIRST))]

    def test_gate(self, both):
        from cli_anything_inkstitch.artifact.gate import run_gate
        first, second = (run_gate(p) for p in both)
        assert first == second
        assert second["errors"] == []

    def test_puff(self, both):
        first, second = (_cli("tools", "puff", "--project", p, "--ids", "a", "--dry-run") for p in both)
        assert first["columns"] == second["columns"] != []

    def test_editor_route_and_engine_gate_columns(self, both):
        from cli_anything_inkstitch.artifact.design_model import read_design, route_plan
        from cli_anything_inkstitch.artifact.engine_gate import _satin_columns
        first, second = (read_design(p)["objects"][0] for p in both)
        assert (first["rails"], first["rungs"]) == (second["rails"], second["rungs"])
        assert route_plan(both[0]) == route_plan(both[1])
        assert _satin_columns(both[0]) == _satin_columns(both[1])

    def test_satin_to_fill(self, both):
        from lxml import etree

        from cli_anything_inkstitch.artifact.design_model import apply_edits
        ds = []
        for p in both:
            apply_edits(p, [{"op": "convert_element", "id": "a", "to": "fill"}])
            ds.append(etree.parse(p.replace(".json", ".svg")).find(".//*[@id='a']").get("d"))
        assert ds[0] == ds[1]

    def test_element_helpers(self, both):
        from lxml import etree

        from cli_anything_inkstitch.embroidery.multihoop import coverage_shape
        from cli_anything_inkstitch.embroidery.trims import _entry_exit, _satin_exit
        from cli_anything_inkstitch.embroidery.wide_shapes import satin_advice
        trees = [etree.parse(p.replace(".json", ".svg")) for p in both]
        elems = [t.find(".//*[@id='a']") for t in trees]
        assert satin_advice(elems[0], 0.2646) == satin_advice(elems[1], 0.2646)
        assert coverage_shape(elems[0], 0.2646).equals(coverage_shape(elems[1], 0.2646))
        assert _satin_exit(elems[0]) == _satin_exit(elems[1]) == (220.0, 30.0)
        assert _entry_exit(trees[0], elems[0])[0] == _entry_exit(trees[1], elems[1])[0]

    @pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not found")
    def test_the_engine_sews_both_the_same(self, both, tmp_path):
        """The premise: subpath order does not change the stitches (CLAUDE.md rule 3)."""
        stitches = []
        for k, p in enumerate(both):
            out = tmp_path / f"{k}.csv"
            _cli("export", "file", "--project", p, "--format", "csv", "--out", str(out),
                 "--no-engine-check")
            stitches.append([ln for ln in out.read_text().splitlines() if ln.startswith('"*"')])
        assert stitches[0] == stitches[1]
        assert len(stitches[0]) > 50


def test_the_writer_names_its_own_rails():
    """A hook's fan while it is being written: rail 0 is short and a rung is longer, so read back
    now the engine's rule takes the rung for a rail. The writer knows better (C059 Bold "J" 15 mm
    lost its hook's shape to this)."""
    from cli_anything_inkstitch.svg.path import flatten_path, split_subpaths
    from cli_anything_inkstitch.svg.units import satin_rail_indices
    from cli_anything_inkstitch.trace.satinize import simplify_satin_d
    short = "M 10,10 L 10,10.5 L 10,11 L 10,11.5 L 10,12"
    outer = "M 0,0 L 0,5 L 0,10 L 0,15 L 0,20"
    fan = ["M -1,5 L 11,10.4", "M -1,16 L 11,10.2", "M -1,18 L 11,10.6"]
    d = " ".join([short, outer, *fan])
    assert satin_rail_indices([flatten_path(s) for s in split_subpaths(d)]) != [0, 1]      # control
    new, before, after = simplify_satin_d(d, 0.1, rails_first=True)
    assert after < before
    subs = split_subpaths(new)
    assert flatten_path(subs[0])[0] == (10, 10) and flatten_path(subs[1])[-1] == (0, 20)
    assert [s.strip() for s in subs[2:]] == fan
