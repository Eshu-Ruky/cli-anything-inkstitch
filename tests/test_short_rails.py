"""Satin columns with next to no rail (fabric_presets.CONTOUR_MIN_RAIL_MM, glyph_columns.drop_slivers).

The planner can leave one where strokes meet. With a contour underlay on it the engine fails the
whole design (lib/elements/satin_column.py do_contour_underlay), so one 0.03 mm sliver in a word
meant no stitch file at all."""
import pytest

from cli_anything_inkstitch.binary import discover, run_extension_full
from cli_anything_inkstitch.embroidery import resize as rz
from cli_anything_inkstitch.embroidery.fabric_presets import (
    CONTOUR_MIN_RAIL_MM,
    _lettering_satin_params,
)
from cli_anything_inkstitch.trace.glyph_columns import (
    PlannedColumn,
    PlannedLetter,
    drop_slivers,
)

needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
K = 96 / 25.4


def _column(rail_a, rail_b, width=3.0):
    return PlannedColumn([(0, 0), (0, rail_a)], [(width, 0), (width, rail_b)])


def test_short_rail_gets_a_centre_walk_not_a_contour():
    assert "contour_underlay" in _lettering_satin_params([3.0], shortest_rail_mm=5.0)
    p = _lettering_satin_params([3.0], shortest_rail_mm=CONTOUR_MIN_RAIL_MM / 2)
    assert p["center_walk_underlay"] == "true" and "contour_underlay" not in p


def test_a_new_fabric_or_size_keeps_the_centre_walk():
    p = rz.ladder(3, 3, "standard", 0.05)
    size = {"median": 3, "widest": 3, "shortest_rail": 0.05}
    out = rz.recalc_satin(p, size, size, fabric="knit", old_fabric="standard", adopt_unset=True)
    assert "contour_underlay" not in out["set"] or out["set"]["contour_underlay"] in (None, "false", "False")


def test_slivers_are_left_out_and_reported():
    good, wedge, sliver = _column(9, 9), _column(1, 0.01), _column(0.03, 0.03)
    lt = PlannedLetter("k", [good, sliver, wedge], [], True, {}, "")
    out = drop_slivers(lt)
    assert out.columns == [good, wedge] and out.check["slivers_dropped"] == [1]
    alone = PlannedLetter("k", [sliver], [], True, {}, "")
    assert drop_slivers(alone) is alone


def _sews(tmp_path, params) -> bool:
    """Does a design of one 0.05 mm by 1 mm column and one plain column come out of the engine?"""
    attrs = " ".join(f'inkstitch:{k}="{v}"' for k, v in params.items())
    svg = tmp_path / "d.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
        'width="200" height="200" viewBox="0 0 200 200"><metadata><inkstitch:inkstitch_svg_version>4'
        '</inkstitch:inkstitch_svg_version></metadata>'
        '<path id="a" style="fill:none;stroke:#000" inkstitch:satin_column="True" d="M 10,10 V 60 M 20,10 V 60"/>'
        f'<path id="b" style="fill:none;stroke:#000" inkstitch:satin_column="True" {attrs} '
        f'd="M 100,100 V {100 + 0.05 * K} M {100 + K},100 V {100 + 0.05 * K}"/></svg>')
    data, _err = run_extension_full(discover(), "output", str(svg), args={"format": "csv"}, capture_stdout=True)
    return bool(data)


@needs_binary
def test_the_engine_sews_the_column_with_our_params_only(tmp_path):
    assert not _sews(tmp_path, _lettering_satin_params([3.0]))     # control: the contour, as it was
    assert _sews(tmp_path, _lettering_satin_params([3.0], shortest_rail_mm=0.05))
