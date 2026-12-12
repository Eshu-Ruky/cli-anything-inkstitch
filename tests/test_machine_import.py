"""P8-10: machine file -> editable elements (`document import-machine`).

The engine-backed tests drive the same file two ways and compare what the
engine sews (CLAUDE.md rule 3). The measurement itself is pinned first by
controls whose answers are known (rule 4a).
"""
from __future__ import annotations

import json
import math
import pathlib

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import machine_import as mi

REPO = pathlib.Path(__file__).parent.parent
BASE = REPO / "docs" / "evidence" / "baseline"
BO_PES = REPO / "docs" / "evidence" / "P6-8" / "out" / "001-Bo_on_navy_cap.pes"
needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
INK = "{http://inkstitch.org/namespace}"


def _fill_block(x0=0.0, y0=0.0, w=20.0, h=10.0, spacing=0.25, skip=None):
    """Tatami-like back-and-forth rows, as thread segments (mm)."""
    segs = []
    y, k, prev = y0, 0, None
    while y <= y0 + h:
        a, b = ((x0, y), (x0 + w, y)) if k % 2 == 0 else ((x0 + w, y), (x0, y))
        if not (skip and skip[0] <= y <= skip[1]):
            if prev is not None:
                segs.append((prev, a, "stitch"))
            segs.append((a, b, "stitch"))
            prev = b
        else:
            prev = None
        y += spacing
        k += 1
    return {"segments": segs}


class TestCompareControls:
    """compare_blocks against answers known in advance."""

    def test_self_is_perfect(self):
        b = [_fill_block()]
        c = mi.compare_blocks(b, b)
        assert c["outline_within_0_5mm"] == 1.0
        assert c["outline_p95_mm"] == 0.0
        assert c["thread_ratio"] == 1.0
        assert c["holes_mm2"] == 0 and c["excess_mm2"] == 0

    def test_shift_reads_as_shift(self):
        a = [_fill_block()]
        b = [_fill_block(x0=1.5)]
        c = mi.compare_blocks(a, b)
        assert 1.3 <= c["outline_p95_mm"] <= 1.6
        assert c["outline_within_0_5mm"] < 0.8

    def test_rephased_rows_are_not_a_difference(self):
        """A re-plan lays its rows on another phase: half a row off is the
        same fill."""
        a = [_fill_block()]
        b = [_fill_block(y0=0.125)]
        c = mi.compare_blocks(a, b)
        assert c["outline_within_0_5mm"] == 1.0 and c["holes_mm2"] == 0

    def test_missing_stripe_is_a_hole(self):
        """A gap the outline test can miss when a running line still crosses
        it (the Bo cap sun lost a stripe of rows that way)."""
        a = [_fill_block()]
        b = [_fill_block(skip=(4.0, 6.0))]
        b[0]["segments"].append(((10.0, 0.0), (10.0, 10.0), "stitch"))
        c = mi.compare_blocks(a, b)
        assert c["holes_mm2"] >= 20


def test_param_names_are_mined():
    mi.check_param_names("satin_column", {"zigzag_spacing_mm": "0.4"})
    mi.check_param_names("auto_fill", {"fill_method": "tatami_fill", "angle": "0"})
    with pytest.raises(AssertionError):
        mi.check_param_names("satin_column", {"zigzag_spacing": "0.4"})
    with pytest.raises(AssertionError):
        mi.check_param_names("auto_fill", {"fill_method": "tatami"})


def _import(path, exact=False):
    tree, payload = mi.import_machine_file(discover(), str(path), exact=exact)
    return tree, payload, payload.pop("_reference")


def _check(tree, ref, tmp_path, name="d.svg"):
    svg = tmp_path / name
    tree.write(str(svg))
    return mi.replan_check(discover(), str(svg), ref)


def _paths(tree, prefix):
    return [p for p in tree.getroot().iter("{http://www.w3.org/2000/svg}path")
            if (p.get("id") or "").startswith(prefix)]


@needs_binary
class TestExact:
    def test_exact_resews_the_file(self, tmp_path):
        tree, payload, ref = _import(BASE / "cap_logo" / "cap_logo.dst", exact=True)
        assert payload["elements"]["manual"] > 0
        assert sum(v for k, v in payload["elements"].items() if k != "manual") == 0
        c = _check(tree, ref, tmp_path)
        assert c["outline_p95_mm"] <= 0.1 and c["thread_ratio"] == 1.0

    def test_origin_command_reaches_the_engine(self, tmp_path):
        """lib/output.py get_origin: export coordinates are relative to a
        global origin command, else to the plan's bounding-box centre.
        Differential: move every element 20 px. With the import's origin
        command the export moves with it (the command anchors the frame);
        without it the engine re-centres and the move disappears."""
        tree, _payload, ref = _import(BO_PES, exact=True)
        assert _check(tree, ref, tmp_path, "a.svg")["outline_p95_mm"] <= 0.1
        for p in _paths(tree, "manual"):
            p.set("transform", "translate(20,0)")
        moved = _check(tree, ref, tmp_path, "b.svg")
        assert 4.5 <= moved["outline_p95_mm"] <= 6.0, moved    # 20 px = 5.3 mm
        for u in list(tree.getroot().iter("{http://www.w3.org/2000/svg}use")):
            if u.get("id") == "machine_file_origin":
                u.getparent().remove(u)
        recentred = _check(tree, ref, tmp_path, "c.svg")
        assert recentred["outline_p95_mm"] <= 0.2, recentred


@needs_binary
@pytest.mark.parametrize("name", ["cap_logo", "round_patch", "small_lettering",
                                  "tight_curves", "wide_shape"])
def test_reference_designs_resew_like_the_file(name, tmp_path):
    tree, payload, ref = _import(BASE / name / f"{name}.dst")
    el = payload["elements"]
    assert el["manual"] == 0 and el["satin"] + el["fill"] > 0
    c = _check(tree, ref, tmp_path)
    assert c["outline_within_0_5mm"] >= 0.98, c
    assert c["outline_p95_mm"] <= 0.4, c
    assert c["holes_mm2"] <= 10, c
    assert 0.95 <= c["thread_ratio"] <= 1.15, c


@needs_binary
class TestRecognizedMatchesTheSource:
    """The reference designs' sources are in tests/fixtures/reference: the
    import must find the same stitch types and settings."""

    def test_cap_logo(self):
        tree, _p, _r = _import(BASE / "cap_logo" / "cap_logo.dst")
        fills = _paths(tree, "fill")
        assert len(fills) == 1
        f = fills[0]
        assert f.get(INK + "fill_underlay") == "True"
        assert abs(float(f.get(INK + "row_spacing_mm")) - 0.25) < 0.02
        assert float(f.get(INK + "angle")) % 180 in (0.0,)
        satins = _paths(tree, "satin")
        assert len(satins) >= 5
        assert all(abs(float(s.get(INK + "zigzag_spacing_mm")) - 0.4) <= 0.03 for s in satins)

    def test_small_lettering_center_walk(self):
        tree, _p, _r = _import(BASE / "small_lettering" / "small_lettering.dst")
        satins = _paths(tree, "satin")
        walk = [s for s in satins if s.get(INK + "center_walk_underlay") == "True"]
        assert len(walk) >= 0.8 * len(satins)

    def test_wide_shape_split_only_where_split(self):
        """wide_satin is one 14 mm stitch per row, wide_split is split at 7 mm
        (fixtures/reference/wide_shape.svg); DST stores both as jump + stitch,
        but the engine's import keeps only needle drops."""
        tree, _p, _r = _import(BASE / "wide_shape" / "wide_shape.dst")
        satins = _paths(tree, "satin")
        split = [s for s in satins if s.get(INK + "max_stitch_length_mm")]
        plain = [s for s in satins if not s.get(INK + "max_stitch_length_mm")]
        assert split and plain
        assert all(7.0 <= float(s.get(INK + "max_stitch_length_mm")) <= 7.2 for s in split)
        assert all(s.get(INK + "zigzag_underlay") == "True" for s in satins)


def _row_angle(blocks, i) -> float:
    """Dominant direction (deg, mod 180) of a block's long stitches."""
    hist = {}
    for a, b, k in blocks[i]["segments"]:
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if k == "stitch" and L > 1.5:
            ang = round(math.degrees(math.atan2(-(b[1] - a[1]), b[0] - a[0])) % 180) % 180
            hist[ang] = hist.get(ang, 0) + L
    return max(hist, key=hist.get)


@needs_binary
class TestMeasuredParamsReachTheEngine:
    def _replan_blocks(self, tree, tmp_path, name):
        import tempfile

        from cli_anything_inkstitch.binary import run_extension
        from cli_anything_inkstitch.embroidery.needle_path import (
            read_pattern,
            thread_blocks,
        )
        svg = tmp_path / name
        tree.write(str(svg))
        data = run_extension(discover(), "output", str(svg), args={"format": "dst"},
                             capture_stdout=True)
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / "x.dst"
            p.write_bytes(data)
            return thread_blocks(read_pattern(str(p)), "dst")

    def test_fill_angle_convention(self, tmp_path):
        """angle = atan2(-dy, dx) for rows along (dx, dy) (fill.py
        intersect_region_with_grating). Control: the imported angle sews rows
        the file's way; +90 does not."""
        tree, _p, ref = _import(BASE / "round_patch" / "round_patch.dst")
        f = _paths(tree, "fill")[0]
        want = _row_angle(ref, 0)
        assert _row_angle(self._replan_blocks(tree, tmp_path, "a.svg"), 0) in (
            want, (want + 1) % 180, (want - 1) % 180)
        f.set(INK + "angle", str(float(f.get(INK + "angle")) + 90))
        got = _row_angle(self._replan_blocks(tree, tmp_path, "b.svg"), 0)
        assert abs(((got - want + 90) % 180) - 90) > 45

    def test_spacing_is_read(self, tmp_path):
        tree, _p, ref = _import(BASE / "cap_logo" / "cap_logo.dst")
        base = _check(tree, ref, tmp_path, "a.svg")["blocks"]
        for s in _paths(tree, "satin"):
            s.set(INK + "zigzag_spacing_mm", "0.8")
        f = _paths(tree, "fill")[0]
        f.set(INK + "row_spacing_mm", "0.5")
        thin = _check(tree, ref, tmp_path, "b.svg")["blocks"]
        # fill block (1) and the satin blocks (2, 3) lose about half their thread
        for a, b in zip(base, thin):
            assert b["thread_ratio"] < 0.8 * a["thread_ratio"], (a, b)


@needs_binary
def test_pes_colours_come_from_the_file():
    _t, payload, _r = _import(BO_PES)
    assert payload["colors"] == "file"
    assert payload["blocks"][0]["color"] == "#f0f0f0"     # white, not darkened


@needs_binary
def test_dst_colours_are_a_fixed_palette():
    _t, p1, _ = _import(BASE / "cap_logo" / "cap_logo.dst")
    _t, p2, _ = _import(BASE / "cap_logo" / "cap_logo.dst")
    assert [b["color"] for b in p1["blocks"]] == [b["color"] for b in p2["blocks"]]
    assert p1["colors"].startswith("palette")


@needs_binary
def test_cli_import_machine(tmp_path):
    proj = tmp_path / "bo.json"
    r = CliRunner().invoke(root, ["--json", "document", "import-machine", "--project",
                                  str(proj), "--file", str(BO_PES)])
    assert r.exit_code == 0, r.output
    d = json.loads(r.output)
    assert d["elements"]["satin"] > 0 and d["elements"]["fill"] > 0
    assert d["check"]["outline_p95_mm"] <= 0.5
    assert pathlib.Path(d["svg"]).exists()
    assert json.loads(proj.read_text())["svg_path"] == d["svg"]
    # every element's inkstitch attrs are mined engine params
    tree = etree.parse(d["svg"])
    paths = [p for layer in tree.getroot().findall("{http://www.w3.org/2000/svg}g")
             for p in layer.iter("{http://www.w3.org/2000/svg}path")]
    assert paths
    for p in paths:
        kind = (p.get("id") or "").split("_")[0]
        names = {k[len(INK):]: v for k, v in p.attrib.items() if k.startswith(INK)}
        stype = {"satin": "satin_column", "fill": "auto_fill", "running": "running_stitch",
                 "manual": "manual_stitch"}[kind]
        mi.check_param_names(stype, names)
    r2 = CliRunner().invoke(root, ["--json", "document", "import-machine", "--project",
                                   str(proj), "--file", str(BO_PES)])
    assert r2.exit_code != 0     # exists without --force
