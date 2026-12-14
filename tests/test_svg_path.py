"""svg/path.py split_subpaths: every chunk must stand on its own.

The naive split (``re.split(r"(?=[Mm])", d)``) handed a later relative ``m``
on alone, where it reads as absolute (SVG: a path's first moveto is absolute).
Inkscape saves relative data by default, so a satin's second rail or a fill's
hole landed somewhere else. The engine resolves the relative moveto against
the running current point (lib/elements/element.py EmbroideryElement.path,
``inkex.Path(d).to_superpath()``); these tests pin our readers to the same."""

from __future__ import annotations

import pytest

from cli_anything_inkstitch.artifact.gate import flatten_path
from cli_anything_inkstitch.svg.path import absolute_d, split_subpaths


def _starts(d):
    return [flatten_path(c)[0] for c in split_subpaths(d)]


def test_absolute_paths_keep_their_text():
    d = "M 0,0 C 30,0 70,0 100,0 M 0,10 A 5 5 0 0 1 10,10"
    assert split_subpaths(d) == ["M 0,0 C 30,0 70,0 100,0", "M 0,10 A 5 5 0 0 1 10,10"]


def test_relative_second_rail_starts_at_the_first_rails_end():
    # Inkscape's relative form of rails (0,0)->(100,0) and (100,10)->(0,10)
    d = "m 0,0 c 30,0 70,0 100,0 m 0,10 c -30,0 -70,0 -100,0"
    assert _starts(d) == [pytest.approx((0, 0)), pytest.approx((100, 10))]


def test_relative_hole_after_closepath_starts_from_the_subpath_start():
    # after z the current point is the subpath's start (10,10), so m 5,5 is (15,15)
    d = "M 10,10 h 20 v 20 h -20 z m 5,5 h 5 v 5 h -5 z"
    assert _starts(d) == [pytest.approx((10, 10)), pytest.approx((15, 15))]


def test_first_relative_moveto_is_absolute():
    assert _starts("m 5,5 l 1,0") == [pytest.approx((5, 5))]


def test_absolute_d_joins_the_reanchored_chunks():
    assert absolute_d("M0,0 L3,3 m4,4 l1,0").split("M")[-1].startswith("7.0,7.0")


def test_satin_rails_read_from_relative_data_match_absolute():
    """Differential: the same satin written absolute and relative gives the
    same rails to the satin rail reader (svg/units.py, the engine's
    rail_indices)."""
    from cli_anything_inkstitch.svg.units import satin_rail_indices
    abs_d = "M 0,0 L 100,0 M 0,10 L 100,10 M 50,-2 L 50,12"
    rel_d = "m 0,0 l 100,0 m -100,10 l 100,0 m -50,-12 l 0,14"
    a = [flatten_path(c) for c in split_subpaths(abs_d)]
    r = [flatten_path(c) for c in split_subpaths(rel_d)]
    assert r == [[pytest.approx(p) for p in pl] for pl in a]
    assert sorted(satin_rail_indices(r)) == sorted(satin_rail_indices(a)) == [0, 1]
