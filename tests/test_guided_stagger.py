"""P7-9f: guided fills keep their row stagger.

The engine's default stitch_position_method, "flexible", divides each guided
row into equal stitches (lib/stitches/guided_fill.py _apply_stagger ->
running_stitch.even_running_stitch with adapt_to_length=True ->
stitch_curve_evenly). Each row starts at its own stagger offset, so each row
gets a slightly different stitch length and the offsets wash out: on a band
the penetrations bunch into lines across it. "flexible_stagger"
(adapt_to_length=False, stitch_curve_evenly_strict) keeps the length, and the
rows keep their 1/staggers offsets. `tools guide-fill` and `tools
wide-satins` write it.

The measure: median distance from each penetration (row ends left out) to its
nearest other penetration. Known answers first (CLAUDE.md rule 4a): a tatami
fill (4 mm stitches, 0.25 mm rows) with the engine's 4 staggers is a lattice
whose nearest neighbour is the row four on, 1.0 mm away; with one stagger
every row repeats the last, 0.25 mm away.
"""

from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
INK = "{http://inkstitch.org/namespace}"
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
NO_UNDERLAY = ('inkstitch:center_walk_underlay="False" inkstitch:contour_underlay="False" '
               'inkstitch:zigzag_underlay="False"')


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body, name="d", w=60, h=80):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    return proj, svg


def _arc_band(i="band", width=14.0):
    """A satin bent like ')' -- 60 mm tall, `width` mm wide, mm user units."""
    cx, cy, r = -30.0, 40.0, 50.0
    angles = [math.radians(-36 + 72 * k / 24) for k in range(25)]

    def rail(rad):
        return "M " + " L ".join(f"{cx + rad * math.cos(t):.3f},{cy + rad * math.sin(t):.3f}"
                                 for t in angles)
    return (f'<path id="{i}" d="{rail(r)} {rail(r + width)}" fill="none" stroke="#c62828" '
            f'stroke-width="0.3" inkstitch:satin_column="True" {NO_UNDERLAY}/>')


def _elem(svg, i):
    return next(x for x in etree.parse(str(svg)).getroot().iter() if x.get("id") == i)


def _plan_points(proj):
    from cli_anything_inkstitch.artifact.design_model import stitch_sequence
    return [p for b in stitch_sequence(proj)["blocks"] for path in b["paths"] for p in path]


def _rows(pts, axis, min_len):
    """Runs of stitches heading the same way along `axis`."""
    ux, uy = axis
    out, cur, sign = [], [pts[0]], 0
    for a, b in zip(pts, pts[1:]):
        step = math.dist(a, b)
        if step < 1e-6:
            continue
        d = (b[0] - a[0]) * ux + (b[1] - a[1]) * uy
        s = 0 if abs(d) < 0.5 * step else (1 if d > 0 else -1)
        if s != sign and len(cur) > 1:
            out.append(cur)
            cur = [a]
        sign = s
        cur.append(b)
    out.append(cur)
    return [r for r in out if math.dist(r[0], r[-1]) > min_len]


def nearest_penetration_mm(pts, axis, min_len):
    """Median distance from each inner penetration to its nearest other one."""
    from scipy.spatial import cKDTree
    pens = [p for r in _rows(pts, axis, min_len) for p in r[1:-1]]
    d, _ = cKDTree(pens).query(pens, k=2)
    return statistics.median(float(x) for x in d[:, 1])


def test_guide_fill_offers_the_engine_values():
    from cli_anything_inkstitch.schema.cache import load_schema
    spec = load_schema()["stitch_types"]["guided_fill"]["params"]["stitch_position_method"]
    # mined (schema/engine_params.json), not hand-written: the CLI choice must
    # stay inside the engine's options
    assert set(spec["options"]) == {"flexible", "flexible_stagger"}
    assert spec["default"] == "flexible"


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def test_measure_known_answers(self, tmp_path):
        rect = "M5,30 L45,30 L45,40 L5,40 Z"
        got = {}
        for st in ("4", "1"):
            proj, _ = _project(tmp_path, f'<path id="r" d="{rect}" style="fill:#6a1b9a" '
                                         f'inkstitch:fill_underlay="False" '
                                         f'inkstitch:staggers="{st}"/>', name=f"tat{st}")
            got[st] = nearest_penetration_mm(_plan_points(proj), (1, 0), 10)
        assert got["4"] == pytest.approx(1.0, abs=0.05)
        assert got["1"] == pytest.approx(0.25, abs=0.03)

    def _band_fill(self, tmp_path, name, position=None):
        proj, svg = _project(tmp_path, _arc_band(), name=name)
        d = json.loads(_cli("tools", "wide-satins", "--project", proj, "--to", "fill").output)
        assert d["filled"] == 1
        e = _elem(svg, "band")
        assert e.get(INK + "stitch_position_method") == "flexible_stagger"
        e.set(INK + "fill_underlay", "False")
        if position:
            e.set(INK + "stitch_position_method", position)
        e.getroottree().write(str(svg))
        assert _cli("document", "open", "--project", proj, "--svg", str(svg),
                    "--force").exit_code == 0
        return proj

    def test_stagger_kept_on_a_bent_band(self, tmp_path):
        # the differential: the same fill, only stitch_position_method differs
        flexible = nearest_penetration_mm(
            _plan_points(self._band_fill(tmp_path, "flex", "flexible")), (0, 1), 10)
        stagger = nearest_penetration_mm(
            _plan_points(self._band_fill(tmp_path, "stag")), (0, 1), 10)
        # wide_shape's band: 0.38 -> 0.75 mm (docs/evidence/P7-9f); the
        # 3 mm-stitch tatami lattice is 0.79 mm
        assert flexible < 0.5
        assert stagger > 0.65

    def test_guide_fill_writes_the_position(self, tmp_path):
        body = '<path id="f" d="M5,10 L45,10 L45,24 L5,24 Z" style="fill:#2e7d32"/>'
        proj, svg = _project(tmp_path, body, name="gf")
        assert _cli("tools", "guide-fill", "--project", proj, "--ids", "f").exit_code == 0
        assert _elem(svg, "f").get(INK + "stitch_position_method") == "flexible_stagger"
        proj2, svg2 = _project(tmp_path, body, name="gf2")
        r = _cli("tools", "guide-fill", "--project", proj2, "--ids", "f",
                 "--stitch-position", "flexible")
        assert r.exit_code == 0
        assert _elem(svg2, "f").get(INK + "stitch_position_method") == "flexible"
