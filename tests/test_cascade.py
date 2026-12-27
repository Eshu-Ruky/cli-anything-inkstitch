"""AU-3: a colour set on a group, a layer or in a stylesheet.

`svg/cascade.py specified` must name the colour the engine sews; the engine
half compares the two on the same documents.
"""

from __future__ import annotations

import json
import re

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover, run_extension_full
from cli_anything_inkstitch.cli import root as cli
from cli_anything_inkstitch.svg.cascade import specified

needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")

SQUARE = '<path id="s" d="M20,20 H50 V50 H20 Z" {}/>'
CASES = {
    "group": ("#0000ff", '<g fill="#0000ff">' + SQUARE.format("") + "</g>"),
    "own beats group": ("#ff0000", '<g fill="#0000ff">' + SQUARE.format('fill="#ff0000"') + "</g>"),
    "inherit": ("#0000ff", '<g fill="#0000ff">' + SQUARE.format('fill="inherit"') + "</g>"),
    "rule on the layer": ("#0000ff", "<style>#L{fill:#0000ff}</style>"
                          '<g id="L">' + SQUARE.format("") + "</g>"),
    "rule beats attribute": ("#0000ff", "<style>#L path{fill:#0000ff}</style>"
                             '<g id="L">' + SQUARE.format('fill="#ff0000"') + "</g>"),
    "id beats class beats tag": (
        "#0000ff", "<style>#L path{fill:#0000ff} .a{fill:#ff00ff} path{fill:#00ffff}</style>"
        '<g id="L">' + SQUARE.format('class="a"') + "</g>"),
    "class beats tag": ("#ff00ff", "<style>.a{fill:#ff00ff} path{fill:#00ffff}</style>"
                        + SQUARE.format('class="a"')),
    "later rule wins": ("#0000ff", "<style>.a{fill:#ff00ff} .b{fill:#0000ff}</style>"
                        + SQUARE.format('class="b a"')),
    "child": ("#0000ff", '<style>g > path{fill:#0000ff}</style><g>' + SQUARE.format("") + "</g>"),
    "important": ("#ff00ff", "<style>.a{fill:#ff00ff !important}</style>"
                  + SQUARE.format('class="a" style="fill:#0000ff"')),
}


def _svg(body):
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            'xmlns:inkstitch="http://inkstitch.org/namespace" width="188.976" height="188.976" '
            'viewBox="0 0 188.976 188.976"><metadata>'
            f"<inkstitch_svg_version>4</inkstitch_svg_version></metadata>{body}</svg>")


def sewn_colors(svg_path) -> list[str]:
    out, _err = run_extension_full(discover(), "output", str(svg_path),
                                   args={"format": "csv"}, capture_stdout=True)
    return re.findall(r'^"\$","\d+","(#\w+)"', out.decode(), re.M)


def _run(*args):
    r = CliRunner().invoke(cli, ["--json", *args])
    assert r.exit_code == 0, r.output
    return json.loads(r.stdout)


def _open(tmp_path, body):
    svg, proj = tmp_path / "d.svg", str(tmp_path / "d.json")
    svg.write_text(_svg(body))
    _run("document", "open", "--project", proj, "--svg", str(svg))
    return svg, proj


@pytest.mark.parametrize("name", CASES)
def test_specified(name):
    color, body = CASES[name]
    shape = next(e for e in etree.fromstring(_svg(body)).iter() if e.get("id") == "s")
    assert specified(shape, "fill") == color


def test_nothing_declared():
    shape = etree.fromstring(_svg(SQUARE.format("")))[-1]
    assert specified(shape, "fill") is None
    assert specified(shape, "fill", "#000000") == "#000000"


@needs_binary
@pytest.mark.parametrize("name", CASES)
def test_the_engine_sews_that_color(tmp_path, name):
    color, body = CASES[name]
    p = tmp_path / "d.svg"
    p.write_text(_svg(body))
    assert sewn_colors(p) == [color]


def test_commands_see_a_group_color(tmp_path):
    _svg_path, proj = _open(tmp_path, CASES["group"][1])
    assert [c["hex"] for c in _run("document", "list-thread-colors", "--project", proj)["colors"]] \
        == ["#0000ff"]
    listed = _run("element", "list", "--project", proj)
    assert [e["fill"] for e in listed["elements"]] == ["#0000ff"]


@needs_binary
def test_apply_palette_recolors_a_group_color(tmp_path):
    svg, proj = _open(tmp_path, '<g fill="#0102f0">' + SQUARE.format("") + "</g>")
    before = sewn_colors(svg)
    out = _run("document", "apply-palette", "--project", proj, "--palette", "Madeira Polyneon")
    to = out["colors"][0]["to"]
    assert to != "#0102f0"
    assert before == ["#0102f0"] and sewn_colors(svg) == [to]


@needs_binary
@pytest.mark.parametrize("name", ["group", "rule beats attribute"])
def test_shapes_to_satin_keeps_the_color(tmp_path, name):
    body = CASES[name][1].replace("M20,20 H50 V50 H20 Z", "M20,20 H100 V32 H20 Z")
    svg, proj = _open(tmp_path, body)
    _run("tools", "shapes-to-satin", "--project", proj)
    assert set(sewn_colors(svg)) == {"#0000ff"}
