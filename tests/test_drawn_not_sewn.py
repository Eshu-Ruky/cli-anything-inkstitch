"""AU-2: `validate lint` names what the SVG shows and the engine sews otherwise."""

from __future__ import annotations

import pytest
from lxml import etree

from cli_anything_inkstitch import lint as L
from test_cascade import _open, _run, _svg, needs_binary, sewn_colors

RED = '<path id="s" d="M20,20 H50 V50 H20 Z" fill="#ff0000"/>'
PLAIN = '<path id="s" d="M20,20 H50 V50 H20 Z"/>'
USE = '<use id="u" xlink:href="#{}" x="60" {}/>'


def _checks(body):
    return [(f["object"], f["check"]) for f in L._source_findings(etree.fromstring(_svg(body)))]


class TestDrawnButNotSewn:
    def test_text_and_pictures(self):
        assert _checks('<text id="t">Hi</text><image id="i"/>' + RED) \
            == [("t", "not_sewn"), ("i", "not_sewn")]

    def test_hidden_ones_are_not_missing(self):
        assert _checks('<g style="display:none"><text id="t">Hi</text></g>'
                       '<defs><image id="i"/></defs>' + RED) == []

    CLONES = {
        # body, what the engine sews the copy in, is it a finding
        "attribute": (f"<defs>{PLAIN}</defs>" + USE.format("s", 'fill="#00ff00"'), "#000000", True),
        "style": (f"<defs>{PLAIN}</defs>" + USE.format("s", 'style="fill:#00ff00"'), "#00ff00", False),
        "group": (f'<defs>{PLAIN}</defs><g fill="#00ff00">' + USE.format("s", "") + "</g>",
                  "#00ff00", False),
        "source has its own": (f"<defs>{RED}</defs>" + USE.format("s", 'fill="#00ff00"'),
                               "#ff0000", False),
    }

    @pytest.mark.parametrize("name", CLONES)
    def test_clone_color(self, name):
        body, _sewn, found = self.CLONES[name]
        assert _checks(body) == ([("u", "clone_color")] if found else [])

    @needs_binary
    @pytest.mark.parametrize("name", CLONES)
    def test_clone_color_is_what_the_engine_does(self, tmp_path, name):
        body, sewn, _found = self.CLONES[name]
        (tmp_path / "d.svg").write_text(_svg(body))
        assert sewn_colors(tmp_path / "d.svg") == [sewn]

    def test_symbol_outside_defs(self):
        symbol = f'<symbol id="y">{RED}</symbol>'
        assert _checks(symbol + USE.format("y", "")) == [("y", "sewn_twice")]
        assert _checks(f"<defs>{symbol}</defs>" + USE.format("y", "")) == []

    @needs_binary
    def test_symbol_outside_defs_really_sews_twice(self, tmp_path):
        symbol = f'<symbol id="y">{RED}</symbol>'
        counts = []
        for i, body in enumerate((symbol, f"<defs>{symbol}</defs>")):
            d = tmp_path / str(i)
            d.mkdir()
            _svg_path, proj = _open(d, body + USE.format("y", ""))
            counts.append(_run("export", "file", "--project", proj, "--format", "dst",
                               "--out", str(d / "o.dst"), "--no-engine-check")["stitches"])
        assert counts[0] > 1.8 * counts[1]
