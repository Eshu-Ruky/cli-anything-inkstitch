"""`validate pull-risk`: each known cause is found, and a design set up for its
fabric is not accused of it."""

from __future__ import annotations

import pytest
from lxml import etree

from cli_anything_inkstitch.embroidery import pucker

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'


def checks(body, fabric="standard", skip=frozenset(), blocks=()):
    root = etree.fromstring(f'<svg {NS} width="100mm" height="100mm" viewBox="0 0 100 100">{body}</svg>')
    got = pucker.risks(root, list(blocks), 1.0, fabric, skip=skip)
    return {f["check"]: f["level"] for f in got["findings"]}, got


def satin(width, attrs="", i="s"):
    return (f'<path id="{i}" d="M10,10 L10,60 M{10 + width},10 L{10 + width},60 M10,30 L{10 + width},30" '
            f'inkstitch:satin_column="True" {attrs} style="fill:none;stroke:#000;stroke-width:0.1"/>')


def fill(side, attrs=""):
    return f'<path id="f" d="M5,5 H{5 + side} V{5 + side} H5 Z" {attrs} style="fill:#c00"/>'


GOOD = 'inkstitch:center_walk_underlay="True" inkstitch:pull_compensation_mm="{}" '


def test_a_good_satin_has_no_risk():
    found, got = checks(satin(3, GOOD.format(0.2)))
    assert found == {} and got["level"] == "low"


def test_satin_without_underlay_is_worse_on_stretch():
    assert checks(satin(3, 'inkstitch:pull_compensation_mm="0.5"'))[0] == {"no_underlay": "medium"}
    assert checks(satin(3, 'inkstitch:pull_compensation_mm="0.5"'), "knit")[0]["no_underlay"] == "high"


def test_a_thread_thin_satin_needs_none():
    assert "no_underlay" not in checks(satin(0.8, 'inkstitch:pull_compensation_mm="0.5"'))[0]


@pytest.mark.parametrize("attrs,width,check", [
    (GOOD.format(0), 3, "pull_comp_low"),
    (GOOD.format(0.5) + 'inkstitch:zigzag_spacing_mm="0.2"', 3, "too_close"),
    (GOOD.format(0.5), 13, "long_satin")])
def test_satin_causes(attrs, width, check):
    assert check in checks(satin(width, attrs))[0]


def test_big_fill_with_its_underlay_the_same_way():
    comp = 'inkstitch:pull_compensation_mm="0.5" inkstitch:angle="0" '
    assert "one_direction" in checks(fill(60, comp + 'inkstitch:fill_underlay_angle="0"'))[0]
    crossed = checks(fill(60, comp))[0]              # the engine's default underlay crosses it
    assert "one_direction" not in crossed and crossed["big_fill"] == "low"
    assert checks(fill(10, comp + 'inkstitch:fill_underlay_angle="0"'))[0] == {}


def test_stacked_stitches():
    pile = [{"paths": [[(50 + (i % 3) * .1, 50 + (i % 5) * .1) for i in range(400)]]}]
    assert checks("", blocks=pile)[0] == {"dense_spot": "high"}


def test_dense_puff_is_no_stack_but_a_stack_beside_it_is():
    puff = satin(3, i="p")                        # x 10-13, y 10-60
    on = [{"paths": [[(11 + (i % 3) * .1, 40 + (i % 5) * .1) for i in range(400)]]}]
    beside = [{"paths": [[(50 + (i % 3) * .1, 50 + (i % 5) * .1) for i in range(400)]]}]
    assert checks(puff, blocks=on)[0]["dense_spot"] == "high"          # the control
    assert "dense_spot" not in checks(puff, blocks=on, skip=frozenset({"p"}))[0]
    assert checks(puff, blocks=beside, skip=frozenset({"p"}))[0]["dense_spot"] == "high"


def test_protected_shapes_are_left_to_their_own_check():
    assert checks(satin(3), "knit", skip=frozenset({"s"}))[0] == {}
