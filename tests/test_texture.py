"""P8-5: texture effects. `tools carve` (carving lines, emboss areas: the
engine's pattern markers) and `tools hand-stitch` (random length and angle).

Rules, sources and engine readers: src/cli_anything_inkstitch/embroidery/
texture.py. Engine tests are differential (CLAUDE.md rule 3): each effect
against the same design without it.
"""

from __future__ import annotations

import json
import math
import statistics

import pytest
from click.testing import CliRunner
from lxml import etree
from shapely.geometry import LineString

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import texture as tx

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
INK = "{http://inkstitch.org/namespace}"
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
BOX = '<rect id="box" x="5" y="5" width="30" height="20" fill="#2e7d32" inkstitch:fill_underlay="False"/>'
DOT = '<circle id="dot" cx="20" cy="15" r="5" fill="#000"/>'
COL = ('<path id="col" d="M45,8 L75,8 M45,14 L75,14" fill="none" stroke="#1565c0" '
       'stroke-width="0.3" inkstitch:satin_column="True" inkstitch:center_walk_underlay="False"/>')
RUN = '<path id="run" d="M5,40 L75,40" fill="none" stroke="#6d4c41" stroke-width="0.3"/>'


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="80mm" height="50mm" viewBox="0 0 80 50">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    return proj, svg


def _ok(*a):
    r = _cli(*a)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


def _elem(svg, i):
    return next(x for x in etree.parse(str(svg)).getroot().iter() if x.get("id") == i)


class TestRules:
    def test_carve_lines_are_parallel_and_spaced(self):
        lines = tx.carve_lines((0, 0, 20, 10), 0, 2.0, 0)
        ys = sorted({round(l[0][1], 6) for l in lines})
        assert all(abs((b - a) - 2.0) < 1e-6 for a, b in zip(ys, ys[1:]))
        d45 = tx.carve_lines((0, 0, 20, 20), 45, 2.0, 0)[0]
        # counter-clockwise on screen: y decreases as x grows
        assert (d45[1][0] - d45[0][0]) > 0 and (d45[1][1] - d45[0][1]) < 0

    def test_hand_points_vary_and_stay_near_the_line(self):
        line = [(0, 0), (100, 0)]
        pts = tx.hand_stitch_points(line, 4.0, 25, 6, 0.4, "s")
        steps = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
        assert pts[0] == (0, 0) and pts[-1] == (100, 0)
        assert 3.0 * 0.95 < statistics.median(steps) < 5.0
        assert statistics.pstdev(steps[:-1]) > 0.3
        assert max(abs(y) for _, y in pts) <= 0.4 + 1e-9
        assert max(abs(y) for _, y in pts) > 0.1
        assert tx.hand_stitch_points(line, 4.0, 25, 6, 0.4, "s") == pts     # seeded

    def test_settings(self):
        assert tx.satin_hand_settings(25, 30)["random_width_decrease_percent"] == "12.5"
        assert tx.fill_hand_settings(20)["enable_random_stitch_length"] == "True"


class TestCarveCommand:
    def test_carve_wraps_the_target_and_marks_a_pattern(self, tmp_path):
        proj, svg = _project(tmp_path, BOX + COL)
        out = _ok("tools", "carve", "--project", proj, "--ids", "box", "--spacing-mm", "3")
        g = _elem(svg, "box").getparent()
        assert g.get("id") == "box_texture" and out["targets"][0]["group"] == "box_texture"
        pat = _elem(svg, "box_carve")
        assert pat.getparent() is not None and pat.getparent().get("id") == "box_texture"
        assert tx.PATTERN_MARK in pat.get("style")
        assert pat.get(f"{INK}pattern_interval") == "1"
        assert _elem(svg, "col").getparent().get("id") != "box_texture"

    def test_rerun_replaces_and_remove_takes_away(self, tmp_path):
        proj, svg = _project(tmp_path, BOX + DOT)
        _ok("tools", "carve", "--project", proj, "--ids", "box", "--emboss", "dot")
        _ok("tools", "carve", "--project", proj, "--ids", "box", "--emboss", "dot")
        ids = [e.get("id") for e in etree.parse(str(svg)).getroot().iter() if e.get("id")]
        assert ids.count("box_carve") == 1 and "box_texture2" not in ids
        out = _ok("tools", "carve", "--project", proj, "--ids", "box", "--remove")
        assert out["targets"][0]["unmarked"] == ["dot"]
        assert tx.PATTERN_MARK not in (_elem(svg, "dot").get("style") or "")

    def test_runs_are_skipped_and_bad_interval_refused(self, tmp_path):
        proj, _ = _project(tmp_path, BOX + RUN)
        out = _ok("tools", "carve", "--project", proj, "--ids", "run,box")
        assert [s["id"] for s in out["skipped"]] == ["run"]
        assert _cli("tools", "carve", "--project", proj, "--ids", "box",
                    "--interval", "0").exit_code != 0

    def test_emboss_float_is_warned(self, tmp_path):
        """Ruky's review 3a: over 8.0 mm, warned in Ruky's words. Without the
        engine the estimate is the chord along the rows plus a row stitch each
        side: 4 x (floor(10 / 4) + 2) = 16, what the engine plans."""
        proj, _ = _project(tmp_path, BOX + DOT)
        out = _ok("tools", "carve", "--project", proj, "--ids", "box", "--emboss", "dot",
                  "--no-lines", "--no-measure")
        assert out["warnings"] and "dot" in out["warnings"][0]
        assert tx.FLOAT_WARNING in out["warnings"][0]
        assert tx.FLOAT_WARNING == ("Embossed float exceeds 8.0 mm max safe satin length; "
                                    "risk of machine auto-split or snagging")
        f = out["targets"][0]["float"]
        assert f["measured_by"].startswith("estimate") and f["longest_mm"] == pytest.approx(16, abs=0.2)

    def test_small_emboss_is_not_warned(self, tmp_path):
        proj, _ = _project(tmp_path, BOX + '<circle id="pip" cx="20" cy="15" r="0.5" fill="#000"/>')
        out = _ok("tools", "carve", "--project", proj, "--ids", "box", "--emboss", "pip",
                  "--no-lines", "--no-measure")
        assert out["warnings"] == []

    def test_split_needs_the_engine(self, tmp_path):
        proj, _ = _project(tmp_path, BOX + DOT)
        r = _cli("tools", "carve", "--project", proj, "--ids", "box", "--emboss", "dot",
                 "--no-lines", "--no-measure", "--split-floats")
        assert r.exit_code != 0 and "--split-floats" in r.output


class TestHandStitchCommand:
    def test_run_becomes_a_manual_stitch_and_comes_back(self, tmp_path):
        proj, svg = _project(tmp_path, RUN)
        _ok("tools", "hand-stitch", "--project", proj, "--ids", "run")
        e = _elem(svg, "run")
        assert e.get(f"{INK}stroke_method") == "manual_stitch"
        assert e.get(f"{INK}force_lock_stitches") == "True"
        assert e.get("data-cli-hand-source") == "M5,40 L75,40"
        _ok("tools", "hand-stitch", "--project", proj, "--ids", "run", "--angle", "0")
        e = _elem(svg, "run")
        assert e.get("d") == "M5,40 L75,40" and e.get(f"{INK}stroke_method") is None
        assert e.get(f"{INK}enable_random_stitch_length") == "True"

    def test_satin_and_fill(self, tmp_path):
        proj, svg = _project(tmp_path, BOX + COL)
        out = _ok("tools", "hand-stitch", "--project", proj, "--ids", "col,box")
        assert [e["as"] for e in out["elements"]] == ["satin_column", "auto_fill"]
        assert _elem(svg, "col").get(f"{INK}random_zigzag_spacing_percent") == "30"
        assert _elem(svg, "box").get(f"{INK}random_stitch_length_jitter_percent") == "25"


def _pts(proj):
    from cli_anything_inkstitch.artifact.design_model import stitch_sequence
    return [p for b in stitch_sequence(proj)["blocks"] for path in b["paths"] for p in path]


def _on_lines(pts, lines, tol=0.05):
    geo = [LineString(l) for l in lines]
    from shapely.geometry import Point
    return sum(1 for p in pts if any(g.distance(Point(p)) < tol for g in geo))


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def test_carving_puts_penetrations_on_the_lines(self, tmp_path):
        lines = [l for l in tx.carve_lines((45, 8, 75, 14), 0, 1.5, 1.0)]
        ctrl, _ = _project(tmp_path, COL, name="ctrl")
        base = _on_lines([p for p in _pts(ctrl) if 9 < p[1] < 13], lines)
        proj, _ = _project(tmp_path, COL, name="carved")
        _ok("tools", "carve", "--project", proj, "--ids", "col", "--angle", "0",
            "--spacing-mm", "1.5")
        carved = _on_lines([p for p in _pts(proj) if 9 < p[1] < 13], lines)
        # every satin stitch crosses each inner line once: ~ 75 stitches x 3 lines
        assert base < 10 and carved > 150

    def test_emboss_removes_the_splits_inside(self, tmp_path):
        ctrl, _ = _project(tmp_path, BOX, name="ctrl")
        inside = lambda pts: sum(1 for p in pts if math.dist(p, (20, 15)) < 4.5)  # noqa
        assert inside(_pts(ctrl)) > 50
        proj, _ = _project(tmp_path, BOX + DOT, name="emb")
        _ok("tools", "carve", "--project", proj, "--ids", "box", "--emboss", "dot",
            "--no-lines")
        pts = _pts(proj)
        assert inside(pts) < 10
        assert max(math.dist(a, b) for a, b in zip(pts, pts[1:])) > 9     # the float

    def test_float_measure_on_a_known_control(self, tmp_path):
        """CLAUDE.md 4a: with no emboss the longest stitch through the dot is
        the fill's own max_stitch_length_mm (default 4.0)."""
        from shapely.geometry import Point
        from cli_anything_inkstitch.commands.texture import _engine_float
        ctrl, svg = _project(tmp_path, BOX, name="ctrl")
        r = etree.parse(str(svg)).getroot()
        got = _engine_float(discover(), r, "box", Point(20, 15).buffer(5), 1.0)
        assert got == pytest.approx(4.0, abs=0.15)

    def test_emboss_float_is_measured_and_split(self, tmp_path):
        proj, svg = _project(tmp_path, BOX + DOT, name="emb")
        out = _ok("tools", "carve", "--project", proj, "--ids", "box", "--emboss", "dot",
                  "--no-lines")
        f = out["targets"][0]["float"]
        assert f["measured_by"] == "engine" and f["longest_mm"] > 12
        assert tx.FLOAT_WARNING in out["warnings"][0]
        before = _pts(proj)
        out = _ok("tools", "carve", "--project", proj, "--ids", "box", "--emboss", "dot",
                  "--no-lines", "--split-floats")
        f = out["targets"][0]["float"]
        assert f["longest_mm"] <= 7.5 and f["split"]["id"] == "box_emboss_split"
        assert out["warnings"] == []
        after = _pts(proj)
        # differential: the split lines add penetrations inside the dot
        inside = lambda pts: sum(1 for p in pts if math.dist(p, (20, 15)) < 4.5)  # noqa
        assert inside(after) > inside(before) + 20
        out = _ok("tools", "carve", "--project", proj, "--ids", "box", "--remove")
        assert not any((e.get("id") or "").endswith("_emboss_split")
                       for e in etree.parse(str(svg)).getroot().iter())

    def test_hand_stitch_run_varies_length_and_leaves_the_line(self, tmp_path):
        ctrl, _ = _project(tmp_path, RUN.replace('stroke-width="0.3"', 'stroke-width="0.3" '
                                                 'inkstitch:running_stitch_length_mm="4"'),
                           name="ctrl")
        steps = [math.dist(a, b) for a, b in zip(_pts(ctrl), _pts(ctrl)[1:]) if math.dist(a, b) > 1]
        assert statistics.pstdev(steps) < 0.05                   # control: even
        proj, _ = _project(tmp_path, RUN, name="hand")
        _ok("tools", "hand-stitch", "--project", proj, "--ids", "run")
        pts = _pts(proj)
        steps = [math.dist(a, b) for a, b in zip(pts, pts[1:]) if math.dist(a, b) > 1]
        assert statistics.pstdev(steps) > 0.3
        off = [abs(y - 40) for x, y in pts if 8 < x < 72]
        assert 0.1 < max(off) <= 0.41

    def test_hand_stitch_satin_varies_width(self, tmp_path):
        def widths(proj):
            pts = [p for p in _pts(proj) if 50 < p[0] < 70]
            return max(y for _, y in pts) - min(y for _, y in pts), \
                statistics.pstdev([y for _, y in pts if y > 13] or [14])
        ctrl, _ = _project(tmp_path, COL, name="ctrl")
        proj, _ = _project(tmp_path, COL, name="hand")
        _ok("tools", "hand-stitch", "--project", proj, "--ids", "col")
        assert widths(ctrl)[1] < 0.01 < widths(proj)[1]
