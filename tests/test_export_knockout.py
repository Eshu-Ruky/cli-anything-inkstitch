"""Automatic fill knockout at export and preview time (Ruky's review of PR 44,
item 3b): a fill under a later covering fill is trimmed with a 0.5-0.8 mm
underlap on a copy handed to the engine; the design keeps its shapes.

Rules: src/cli_anything_inkstitch/embroidery/overlap.py export_knockouts.
The engine test is differential (CLAUDE.md rule 3): the same design exported
with and without the knockout must give different plans, and the design file
must be byte-identical afterwards.
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.commands.tools import FABRICS
from cli_anything_inkstitch.embroidery import overlap as ov

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


def _rect(i, x, y, w, h, colour, extra=""):
    return (f'<path id="{i}" d="M{x},{y} H{x + w} V{y + h} H{x} Z" '
            f'style="fill:{colour};stroke:none" {extra}/>')


# bottom 30 x 20; the top covers its right 10 mm (an edge cut, no hole)
EDGE = _rect("under", 5, 5, 30, 20, "#1565c0") + _rect("over", 25, 0, 20, 30, "#d32f2f")


def _svg(body):
    return etree.fromstring(f'<svg {NS} width="60mm" height="60mm" viewBox="0 0 60 60">'
                            f'{V4}{body}</svg>')


def _area_mm2(r, i):
    e = next(x for x in r.iter() if x.get("id") == i)
    from cli_anything_inkstitch.embroidery.coverage import _fill_area
    uu = ov.uu_per_mm(r)
    return _fill_area(e.get("d")).area / uu / uu


class TestRule:
    def test_edge_cut_keeps_a_half_mm_underlap_on_standard(self):
        r = _svg(EDGE)
        rep = ov.export_knockouts(r, FABRICS["standard"])
        assert [c["id"] for c in rep["changes"]] == ["under"]
        # standard's margin is 0.4 mm, held up to Ruky's 0.5 mm minimum: 20.5 x 20 left
        assert _area_mm2(r, "under") == pytest.approx(20.5 * 20, abs=0.5)
        assert rep["changes"][0]["margin_mm"] == pytest.approx(0.5)

    def test_towel_margin_is_held_to_0_8(self):
        r = _svg(EDGE)
        rep = ov.export_knockouts(r, FABRICS["towel"])
        assert rep["changes"][0]["margin_mm"] == pytest.approx(0.8)
        assert _area_mm2(r, "under") == pytest.approx(20.8 * 20, abs=0.5)

    def test_cut_inside_a_fill_is_left_for_the_engine_check(self):
        r = _svg(_rect("under", 5, 5, 40, 40, "#1565c0") + _rect("over", 20, 20, 10, 10, "#d32f2f"))
        rep = ov.export_knockouts(r, FABRICS["standard"])
        assert rep["changes"] == []
        assert rep["left"][0]["id"] == "under" and "hole" in rep["left"][0]["why"]

    def test_fully_covered_fill_is_removed(self):
        r = _svg(_rect("under", 10, 10, 10, 10, "#1565c0") + _rect("over", 5, 5, 30, 30, "#d32f2f"))
        rep = ov.export_knockouts(r, FABRICS["standard"])
        assert rep["changes"][0]["action"] == "remove"
        assert not any(x.get("id") == "under" for x in r.iter())

    @pytest.mark.parametrize("which", ["under", "over"])
    def test_overlay_flag_on_either_fill_keeps_the_pair(self, which):
        body = EDGE.replace(f'id="{which}"', f'id="{which}" data-cli-overlay="true"')
        rep = ov.export_knockouts(_svg(body), FABRICS["standard"])
        assert rep["changes"] == []

    def test_satin_over_a_fill_is_not_a_cover(self):
        satin = ('<path id="col" d="M20,0 L20,30 M26,0 L26,30" fill="none" stroke="#d32f2f" '
                 'stroke-width="0.3" inkstitch:satin_column="True"/>')
        rep = ov.export_knockouts(_svg(_rect("under", 5, 5, 30, 20, "#1565c0") + satin),
                                  FABRICS["standard"])
        assert rep["changes"] == []


def _project(tmp_path, body):
    svg = tmp_path / "d.svg"
    svg.write_text(f'<svg {NS} width="60mm" height="60mm" viewBox="0 0 60 60">{V4}{body}</svg>')
    proj = str(tmp_path / "d.json")
    r = CliRunner().invoke(root, ["--json", "document", "open", "--project", proj,
                                  "--svg", str(svg)])
    assert r.exit_code == 0, r.output
    return proj, svg


def _export(proj, out, *extra):
    r = CliRunner().invoke(root, ["--json", "export", "file", "--project", proj, "--format",
                                  "dst", "--out", str(out), "--no-engine-check", *extra])
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def test_export_sews_less_under_the_top_fill_and_leaves_the_design(self, tmp_path):
        proj, svg = _project(tmp_path, EDGE)
        before = svg.read_bytes()
        on = _export(proj, tmp_path / "on.dst")
        off = _export(proj, tmp_path / "off.dst", "--knockout", "false")
        over = _export(proj, tmp_path / "over.dst", "--overlay")
        assert svg.read_bytes() == before
        assert off["knockout"] == "off" and over["knockout"] == "off"
        assert [c["id"] for c in on["knockout"]["changes"]] == ["under"]
        assert (tmp_path / "off.dst").read_bytes() == (tmp_path / "over.dst").read_bytes()
        # the first colour block (the under fill) loses its hidden 9.5 x 20 mm
        def first_block_x(path):
            import pyembroidery as pe
            pat = pe.read(str(path))
            xs, blk = [], 0
            for x, _y, c in pat.stitches:
                c &= pe.COMMAND_MASK
                if c == pe.COLOR_CHANGE:
                    blk += 1
                elif c == pe.STITCH and blk == 0:
                    xs.append(x / 10.0)
            return max(xs) - min(xs)
        assert first_block_x(tmp_path / "off.dst") == pytest.approx(30, abs=0.6)
        assert first_block_x(tmp_path / "on.dst") == pytest.approx(20.5, abs=0.6)


class TestEveryExportPathKnocksOut:
    """`colorway export` and `multihoop split --format` handed the engine the
    design without the knockout `export file` applies (fills sewn under
    fills). They now go through export_knockout.apply_knockouts."""

    def test_multihoop_export_sews_the_knocked_out_copy(self, tmp_path, monkeypatch):
        import io

        import pyembroidery

        from cli_anything_inkstitch import binary as B
        from cli_anything_inkstitch.commands import multihoop as mh_cmd
        svg = tmp_path / "hoop_0.svg"
        svg.write_bytes(etree.tostring(_svg(EDGE)))
        original = svg.read_bytes()
        seen = {}

        def full(_b, ext, path, **k):
            seen["doc"] = etree.parse(path).getroot()
            pat = pyembroidery.EmbPattern()
            for x in (0, 10):
                pat.add_stitch_absolute(pyembroidery.STITCH, x, 0)
            buf = io.BytesIO()
            pyembroidery.write_dst(pat, buf)
            return buf.getvalue(), ""
        monkeypatch.setattr(B, "run_extension_full", full)
        mh_cmd._export("/fake", str(svg), "dst", 100, 100, session={})
        assert _area_mm2(seen["doc"], "under") == pytest.approx(20.5 * 20, abs=0.5)
        assert svg.read_bytes() == original          # the hooping file stays as cut
        mh_cmd._export("/fake", str(svg), "dst", 100, 100, session=None)   # --overlay
        assert _area_mm2(seen["doc"], "under") == pytest.approx(30 * 20, abs=0.5)
