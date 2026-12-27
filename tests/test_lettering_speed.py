"""AU-6: lettering plans each character once, several at a time, and routes
several letters at once. None of it may change what is sewn: the plans must
equal those made letter by letter, and the routed document must hold what one
engine run per letter, one after the other, gives."""

from __future__ import annotations

import json
import re

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root as cli
from cli_anything_inkstitch.trace import glyph_columns as gc

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
pytestmark = pytest.mark.skipif(not __import__("os").path.exists(FONT), reason="DejaVu not installed")
needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")


def _shape(lt):
    """A letter's plan relative to its outline's corner, to 1e-6 mm."""
    x0 = min(p[0] for c in lt.contours for p in c)
    y0 = min(p[1] for c in lt.contours for p in c)
    return lt.ok, [[(round(x - x0, 6), round(y - y0, 6)) for x, y in [*c.left, *c.right]]
                   for c in lt.columns]


def test_a_character_is_planned_once(monkeypatch):
    planned = []
    real = gc._plan_glyph
    monkeypatch.setattr(gc, "_plan_glyph", lambda native, nbox, ch, *a, **k:
                        (planned.append(ch), real(native, nbox, ch, *a, **k))[1])
    letters = gc.plan_text(FONT, "noon", 10.0, search_junctions=False, join_seams=False)
    assert planned == ["n", "o"]
    assert [lt.char for lt in letters] == list("noon")
    assert _shape(letters[0]) == _shape(letters[3])
    assert letters[0].columns[0].left != letters[3].columns[0].left     # but in its own place


def test_worker_processes_plan_the_same(monkeypatch):
    text = "BoF"
    together = gc.plan_text(FONT, text, 6.0)
    searched = []
    monkeypatch.setattr(gc, "_in_processes",
                        lambda fn, tasks: (searched.extend(tasks), [fn(*t) for t in tasks])[1])
    here = gc.plan_text(FONT, text, 6.0)
    assert len(searched) >= 2, "needs two letters that go through the search"
    assert [_shape(a) for a in together] == [_shape(b) for b in here]


def test_no_worker_processes_to_be_had(monkeypatch):
    import concurrent.futures

    def refuse(*_a, **_k):
        raise OSError("no semaphores here")
    monkeypatch.setattr(concurrent.futures, "ProcessPoolExecutor", refuse)
    assert gc._in_processes(max, [(1, 2), (4, 3)]) == [2, 4]


@needs_binary
def test_routing_letters_together_is_routing_them_in_turn(tmp_path, monkeypatch):
    from cli_anything_inkstitch import engine_tools

    def sew(name):
        d = tmp_path / name
        d.mkdir()
        svg, proj, csv = d / "d.svg", str(d / "p.json"), d / "o.csv"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="600" height="200" '
                       'viewBox="0 0 600 200"><path id="art" d="M5,5 H40 V20 H5 Z" fill="#ff0000"/></svg>')

        def run(*args):
            r = CliRunner().invoke(cli, ["--json", *args])
            assert r.exit_code == 0, r.output
            return json.loads(r.stdout)
        run("document", "open", "--project", proj, "--svg", str(svg))
        out = run("tools", "text-to-satin", "--project", proj, "--font", FONT, "--text", "EFE",
                  "--height-mm", "15")
        run("export", "file", "--project", proj, "--format", "csv", "--out", str(csv),
            "--no-engine-check")
        ids = [e.get("id") for e in etree.parse(str(svg)).getroot().iter() if e.get("id")]
        assert len(ids) == len(set(ids))
        return out["routed_letters"], re.findall(r'^"\*".*$', csv.read_text(), re.M)

    n, together = sew("together")
    assert n >= 2

    def in_turn(binary, svg_path, tree, groups):
        for gid, ids in groups.items():
            tree = real(binary, svg_path, tree, {gid: ids})
            tree.write(svg_path)
        return tree
    real = engine_tools.route_groups
    monkeypatch.setattr(engine_tools, "route_groups", in_turn)
    assert sew("in_turn") == (n, together)
