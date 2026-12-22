"""P8-10: machine file -> editable elements (`document import-machine`).

The engine-backed tests drive the same file two ways and compare what the
engine sews (CLAUDE.md rule 3). The measurement itself is pinned first by
controls whose answers are known (rule 4a).
"""
from __future__ import annotations

import json
import math
import pathlib
from itertools import pairwise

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


# ---- P8-10a: satin halves, short-stitch dents --------------------------------

def _zig(start, end, width=3.0, step=0.2):
    """Satin zigzag needle points from `start` to `end` (centre line, mm):
    one row every `step` along, alternately on each rail."""
    (x0, y0), (x1, y1) = start, end
    L = math.dist(start, end)
    ux, uy = (x1 - x0) / L, (y1 - y0) / L
    nx, ny = -uy, ux
    pts = []
    for k in range(int(L / step) + 1):
        s = 1 if k % 2 else -1
        cx, cy = x0 + ux * k * step, y0 + uy * k * step
        pts.append((cx + nx * s * width / 2, cy + ny * s * width / 2))
    return pts


def _walk(a, b, step=2.0):
    n = max(1, int(math.dist(a, b) / step))
    return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(1, n + 1)]


def _satins(run):
    seq = mi._merge_satin_halves(mi.classify_run(run))
    return [o for o in seq if o.kind == "satin"]


class TestSatinHalvesRule:
    """lib/elements/satin_column.py to_stitch_groups / _split_top_layer: a
    column left in the middle is sewn start -> cut, travel to the far end,
    far end -> cut."""

    def test_halves_merge_into_one_column(self):
        a = _zig((0, 0), (10, 0))
        b = _zig((20, 0), (10.2, 0))
        satins = _satins(a + _walk(a[-1], b[0]) + b)
        assert len(satins) == 1
        mids = [((p[0][0] + p[1][0]) / 2) for p in satins[0].pairs]
        # one column from 0 to 20, its rungs in order along it
        assert mids[0] < 1 and mids[-1] > 19
        assert all(m2 > m1 - 0.3 for m1, m2 in zip(mids, mids[1:]))

    def test_corner_is_not_two_halves(self):
        # an L: the second column comes back to the first one's end, square to it
        a = _zig((0, 0), (10, 0))
        b = _zig((10, 12), (10, 1.6))
        assert len(_satins(a + _walk(a[-1], b[0]) + b)) == 2

    def test_column_sewn_on_is_not_two_halves(self):
        # the second column carries on from the first: no travel back
        a = _zig((0, 0), (10, 0))
        b = _zig((10.6, 0.5), (20, 6))
        assert len(_satins(a + _walk(a[-1], b[0]) + b)) == 2


def _dent_count(pairs, s):
    """Rail points inward of their neighbours' chord by 6-50 % of the row,
    with neighbours that are not: the short-stitch sawtooth (control for
    _drop_short_stitch_dents, counted independently)."""
    pts = []
    for p in pairs:
        if not pts or math.dist(p[s], pts[-1][0]) > 1e-6:
            pts.append((p[s], p[1 - s]))
    dev = [0.0] * len(pts)
    for j in range(1, len(pts) - 1):
        dev[j] = mi._inward(pts[j][0], pts[j - 1][0], pts[j + 1][0], pts[j][1])
    n = 0
    for j in range(1, len(pts) - 1):
        w = math.dist(*pts[j])
        if 0.06 * w < dev[j] <= 0.5 * w and dev[j - 1] < dev[j] / 2 > dev[j + 1]:
            n += 1
    return n


def _rail_pairs(path):
    import re
    subs = [[tuple(map(float, q.split(","))) for q in re.findall(r"[-\d.]+,[-\d.]+", sp)]
            for sp in re.split(r"(?=M)", path.get("d")) if sp.strip()]
    return list(zip(subs[0], subs[1]))


def _unmatched_mm(file_path, resew_path, shift=(0.0, 0.0)):
    """Thread of the re-sew whose stitch ends lie > 0.35 mm from every needle
    drop of the file (frames aligned by bounding box)."""
    import pyembroidery as pe
    from scipy.spatial import cKDTree

    def load(p):
        return [(x / 10, y / 10, c) for x, y, c in pe.read(str(p)).stitches]

    def low(s):
        return (min(p[0] for p in s if p[2] == pe.STITCH),
                min(p[1] for p in s if p[2] == pe.STITCH))
    f, r = load(file_path), load(resew_path)
    (fx, fy), (rx, ry) = low(f), low(r)
    r = [(x + fx - rx + shift[0], y + fy - ry + shift[1], c) for x, y, c in r]
    tree = cKDTree([p[:2] for p in f if p[2] == pe.STITCH])
    return sum(math.dist(a[:2], b[:2]) for a, b in zip(r, r[1:]) if b[2] == pe.STITCH
               and max(tree.query(a[:2])[0], tree.query(b[:2])[0]) > 0.35)


def _resew(tree, tmp_path, name):
    from cli_anything_inkstitch.binary import run_extension_full
    svg = tmp_path / f"{name}.svg"
    tree.write(str(svg))
    data, _err = run_extension_full(discover(), "output", str(svg), args={"format": "dst"},
                                    capture_stdout=True)
    out = tmp_path / f"{name}.dst"
    out.write_bytes(data)
    return out


@needs_binary
class TestSatinHalvesEngine:
    TC = BASE / "tight_curves" / "tight_curves.dst"

    def test_unmatched_measure_controls(self):
        assert _unmatched_mm(self.TC, self.TC) == 0
        # 1 mm off: nearly all the thread (measured 3239 mm); 0.3 mm (inside
        # the tolerance) still matches
        assert _unmatched_mm(self.TC, self.TC, (1.0, 0.0)) > 2500
        assert _unmatched_mm(self.TC, self.TC, (0.3, 0.0)) < 100

    def test_tight_curves_comes_back_as_one_column(self, tmp_path, monkeypatch):
        # the join is off by default since P8-10d (wrong 43 of 45 times on
        # the labelled corpus); this pins what it does when switched on
        monkeypatch.setattr(mi, "MERGE_SATIN_HALVES", True)
        tree, _p, ref = _import(self.TC)
        merged = _paths(tree, "satin")
        c_merged = _check(tree, ref, tmp_path, "m.svg")
        monkeypatch.setattr(mi, "MERGE_SATIN_HALVES", False)
        tree2, _p2, ref2 = _import(self.TC)
        halves = _paths(tree2, "satin")
        c_halves = _check(tree2, ref2, tmp_path, "h.svg")
        # the source (fixtures/reference/tight_curves.svg) is one satin
        assert len(halves) == 2 and len(merged) == 1
        # it re-sews as the halves did (the engine splits it again from its
        # neighbours) and closes the gap at the cut
        assert c_merged["outline_p95_mm"] <= c_halves["outline_p95_mm"] + 0.02
        assert c_merged["holes_mm2"] <= c_halves["holes_mm2"]

    def test_short_stitch_dents_leave_the_rails(self, tmp_path, monkeypatch):
        tree, _p, _r = _import(self.TC)
        sat = _rail_pairs(_paths(tree, "satin")[0])
        smooth = _resew(tree, tmp_path, "smooth")
        monkeypatch.setattr(mi, "_drop_short_stitch_dents", lambda p: p)
        tree2, _p2, _r2 = _import(self.TC)
        raw = _rail_pairs(_paths(tree2, "satin")[0])
        dented = _resew(tree2, tmp_path, "dented")
        # the control: drawn through the needle points, the inner rail of
        # each curve is a sawtooth
        assert max(_dent_count(raw, 0), _dent_count(raw, 1)) >= 20
        assert max(_dent_count(sat, 0), _dent_count(sat, 1)) <= 2
        # the engine puts its own short stitches back: the smooth rails
        # re-sew closer to the file (measured 1425 -> 1256 mm unmatched with
        # the halves joined; 1358 -> 1272 as two satins, P8-10d)
        assert _unmatched_mm(self.TC, smooth) < 0.95 * _unmatched_mm(self.TC, dented)


# ---- P8-10b: underlay recognition -------------------------------------------

ALEXANDER = REPO / "docs" / "evidence" / "P6-1" / "out" / "004-ALEXANDER.dst"


def _column(length=20.0, width=3.0):
    """A satin column along x from 0 to `length`, rails at y = -w/2, +w/2."""
    seq = [o for o in mi.classify_run(_zig((0, 0), (length, 0), width=width, step=0.2))
           if o.kind == "satin"]
    assert len(seq) == 1
    return seq[0]


def _line(a, b, step=2.5):
    return [a] + _walk(a, b, step)


class TestUnderlayFitRule:
    """lib/elements/satin_column.py _do_underlay_stitch_groups: do_contour_underlay
    (one rail inset, across, the other rail back), do_center_walk (the centre
    line down and back, center_walk_underlay_repeats)."""

    def test_contour_is_recognized_with_its_inset(self):
        host = _column()
        ul = _line((0.5, -1.0), (19.5, -1.0)) + _line((19.5, 1.0), (0.5, 1.0))
        kind, k, prm = mi.fit_satin_underlay(host, ul)
        assert (kind, k) == ("contour", 0)
        assert abs(prm["inset"] - 0.5) < 0.05

    def test_hand_run_before_the_contour_is_left_over(self):
        host = _column()
        hand = _line((-6.0, 5.0), (0.5, -1.0))           # arrives from outside
        ul = _line((0.5, -1.0), (19.5, -1.0))[1:] + _line((19.5, 1.0), (0.5, 1.0))
        kind, k, _prm = mi.fit_satin_underlay(host, hand + ul)
        assert kind == "contour" and 0 < k <= len(hand)

    def test_center_walk_counts_its_passes(self):
        host = _column()
        ul = _line((0.5, 0.0), (19.5, 0.0)) + _line((19.5, 0.0), (0.5, 0.0))[1:]
        kind, _k, prm = mi.fit_satin_underlay(host, ul)
        assert kind == "center" and prm["repeats"] == 2

    def test_a_hand_drawn_run_is_not_an_engine_underlay(self):
        host = _column()
        # a diagonal walk corner to corner, and a contour on one side only
        assert mi.fit_satin_underlay(host, _line((0.5, -1.0), (19.5, 1.0))) is None
        assert mi.fit_satin_underlay(host, _line((0.5, -1.0), (19.5, -1.0))) is None

    def test_unfitted_run_stays_an_element(self):
        col = _zig((0, 0), (20, 0), width=3.0, step=0.2)
        hand = _line((0.5, -1.0), (19.5, 1.0)) + _line((19.5, 1.0), col[0])[1:]
        seq = mi.recognize_block([hand + col], [(False, False)])
        kept = [o for o in seq if o.kind == "running"]
        assert kept and kept[0].keep and _len_mm(kept[0].pts) > 19

    def test_covered_zigzag_is_an_underlay_run(self):
        patch = _zig((2, 0), (5, 0), width=2.0, step=0.3)
        col = _zig((0, 0), (20, 0), width=3.0, step=0.2)
        seq = mi.recognize_block([patch + _walk(patch[-1], col[0]) + col], [(False, False)])
        assert [o.kind for o in seq if o.kind in ("satin", "running")][:1] == ["running"]
        assert sum(o.kind == "satin" for o in seq) == 1
        # sewn after the column it shows on top: it stays a satin
        seq = mi.recognize_block([col + _walk(col[-1], patch[0]) + patch], [(False, False)])
        assert sum(o.kind == "satin" for o in seq) == 2


def _len_mm(pts):
    return sum(math.dist(a, b) for a, b in pairwise(pts))


@needs_binary
class TestUnderlayEngine:
    """004-ALEXANDER.dst is Barstitch Bold (shipped font, fonts/src/
    barstitch_bold): 35 satins, every one with contour underlay and
    start/end_at_nearest_point False, plus hand-drawn running elements
    (junction zigzags, runs inside the columns). Before P8-10b the import
    re-sewed 1.118x the thread (p95 0.33 mm, 893 mm unmatched)."""

    def _imported(self, tmp_path):
        tree, _p, ref = _import(ALEXANDER)
        return tree, ref

    def test_alexander_resews_like_the_file(self, tmp_path):
        tree, ref = self._imported(tmp_path)
        sats = _paths(tree, "satin")
        assert 30 <= len(sats) <= 35
        contour = [p for p in sats if p.get(INK + "contour_underlay") == "True"]
        assert len(contour) >= 0.6 * len(sats)
        assert not any(p.get(INK + "center_walk_underlay") == "True" for p in sats)
        c = _check(tree, ref, tmp_path)
        # measured 1.036, p95 0.14 mm, 435 mm unmatched
        assert c["thread_ratio"] < 1.06 and c["outline_p95_mm"] <= 0.2
        assert _unmatched_mm(ALEXANDER, _resew(tree, tmp_path, "a")) < 600

    def test_nearest_point_flags_reach_the_engine(self, tmp_path):
        tree, _ref = self._imported(tmp_path)
        whole = _unmatched_mm(ALEXANDER, _resew(tree, tmp_path, "whole"))
        for p in _paths(tree, "satin"):
            for k in ("start_at_nearest_point", "end_at_nearest_point"):
                p.attrib.pop(INK + k, None)
        split = _unmatched_mm(ALEXANDER, _resew(tree, tmp_path, "split"))
        # the engine's defaults cut each column near its neighbours and
        # travel inside it: thread the file never sewed
        assert split > whole + 100

    def test_measured_inset_puts_the_underlay_where_the_file_had_it(self, tmp_path):
        tree, _ref = self._imported(tmp_path)

        def both_ways(name):
            r = _resew(tree, tmp_path, name)
            return _unmatched_mm(ALEXANDER, r) + _unmatched_mm(r, ALEXANDER)
        measured = both_ways("m")
        n = 0
        for p in _paths(tree, "satin"):
            if p.get(INK + "contour_underlay_inset_mm"):
                p.set(INK + "contour_underlay_inset_mm", "0.1")
                n += 1
        assert n >= 15
        # Both ways: re-sew thread off the file AND file thread the re-sew
        # missed. One way only rewards an underlay moved onto the rails
        # (next to the top's needle drops) or left out (measured: inset 0.1
        # reads 274 mm vs 435, no contour at all 269).
        # Measured 801 mm (inset as read) vs 905 (0.1) and 912 (0.4).
        assert both_ways("d") > measured + 50


# ---- P8-10c: underlay connector, travel stitch, end rows -----------------------

def _first_rung(seq):
    s = [o for o in seq if o.kind == "satin"]
    assert len(s) == 1
    return mi._row_pairs(s[0].rows)[0]


def _on_rails(pt, width=3.0, tol=0.05):
    return abs(abs(pt[1]) - width / 2) <= tol


class TestUnderlayConnectorRule:
    """lib/elements/satin_column.py to_stitch_groups: underlay, then
    connect_and_add -> add_running_stitches from the underlay's last point to
    the top's first. Contour underlay ends on the second side at the start
    (do_contour_underlay), so that connector crosses back against the first
    rung and reads as a row."""

    def _run(self):
        col = _zig((0, 0), (20, 0), width=3.0, step=0.2)
        ul = _line((0.5, -1.0), (19.5, -1.0)) + _line((19.5, 1.0), (0.5, 1.0))
        return ul + col

    def test_first_rung_is_on_the_rails(self):
        seq = mi.recognize_block([self._run()], [(False, False)])
        assert any(o.note == "contour underlay of satin" for o in seq)
        a, b = _first_rung(seq)
        assert _on_rails(a) and _on_rails(b)

    def test_control_without_the_rule_keeps_the_hook(self, monkeypatch):
        monkeypatch.setattr(mi, "_drop_underlay_connector", lambda h, e: False)
        a, b = _first_rung(mi.recognize_block([self._run()], [(False, False)]))
        # one rail starts at the underlay's end, 0.5 mm inside the column
        assert not (_on_rails(a) and _on_rails(b))
        assert (0.5, 1.0) in (a, b)

    def test_column_without_underlay_keeps_its_first_rung(self):
        col = _zig((0, 0), (20, 0), width=3.0, step=0.2)
        a, b = _first_rung(mi.recognize_block([col], [(False, False)]))
        assert (a, b) == (col[0], col[1])


class TestTravelStitchRule:
    """lib/elements/satin_column.py plot_points_on_rails / do_satin: inside a
    column each stitch moves one side by about the spacing. A stitch to a
    second column that happens to reverse joins the zigzag."""

    def test_travel_between_columns_splits_them(self, monkeypatch):
        c1 = _zig((0, 0), (10, 0))
        c2 = _zig((10.2, -6), (20, -6))
        sats = [o for o in mi.classify_run(c1 + c2) if o.kind == "satin"]
        assert len(sats) == 2
        # no rung of either spans the gap between them
        for s in sats:
            assert max(r.length for r in s.rows) < 3.5
        monkeypatch.setattr(mi, "BREAK_STEP_SPACINGS", 1e9)
        assert sum(o.kind == "satin" for o in mi.classify_run(c1 + c2)) == 1

    def test_zigzag_underlay_running_into_the_top_is_not_travel(self):
        """Sparse underlay rows (2.4 mm cycle) run straight on into the top
        (0.4 mm): the step is judged against the rows around it."""
        ul = _zig((0, 0), (12, 0), width=2.4, step=1.2)
        top = _zig((12.2, 0), (0, 0), width=3.0, step=0.2)
        segs = mi.segment(ul + top)
        zz = [p for p in segs if p.kind == "zigzag"]
        assert len(zz) == 2 and len(zz[1].rows) > 50


class TestEndRowRule:
    """An end row of an engine satin is at most ~1.3x the row two on (776
    labelled column ends); a running line that leaves the column across its
    rows came in at up to 1.8x and was taken as the last rung."""

    def test_running_line_leaving_across_the_rows_is_not_a_rung(self, monkeypatch):
        col = _zig((0, 0), (10, 0), width=3.0, step=0.2)
        end = col[-1]
        away = (end[0] + 0.1, end[1] - math.copysign(4.4, end[1]))   # 1.47x the width
        run = col + [away] + _walk(away, (away[0] + 8, away[1]))
        # the travel-stitch rule cuts this one too: judge the end rule alone
        monkeypatch.setattr(mi, "BREAK_STEP_SPACINGS", 1e9)
        s = next(o for o in mi.classify_run(run) if o.kind == "satin")
        assert s.rows[-1].length < 3.2
        monkeypatch.setattr(mi, "END_ROW_MAX_RATIO", 1.6)
        monkeypatch.setattr(mi, "END_ROW_SLACK_MM", 0.3)
        s = next(o for o in mi.classify_run(run) if o.kind == "satin")
        assert s.rows[-1].length > 4.0


MCKENZIE = REPO / "docs" / "evidence" / "P6-1" / "out" / "003-McKenzie.dst"


@needs_binary
class TestP810cEngine:
    """Both ways (re-sew thread off the file + file thread the re-sew missed),
    each rule on and off. Barstitch Bold batch output (P6-1), every satin with
    contour underlay."""

    def _both_ways(self, path, tmp_path, name):
        tree, _p, _r = _import(path)
        r = _resew(tree, tmp_path, name)
        return _unmatched_mm(path, r) + _unmatched_mm(r, path), tree

    @staticmethod
    def _short_first_rungs(tree):
        """Satins whose first rung is under 85 % of the next: a rail that
        starts inside the column."""
        n = 0
        for p in _paths(tree, "satin"):
            pairs = _rail_pairs(p)
            if len(pairs) > 2 and math.dist(*pairs[0]) < 0.85 * math.dist(*pairs[1]):
                n += 1
        return n

    def test_connector_drop_reaches_the_engine(self, tmp_path, monkeypatch):
        on, tree_on = self._both_ways(MCKENZIE, tmp_path, "on")
        monkeypatch.setattr(mi, "_drop_underlay_connector", lambda h, e: False)
        off, tree_off = self._both_ways(MCKENZIE, tmp_path, "off")
        assert self._short_first_rungs(tree_on) < self._short_first_rungs(tree_off)
        # measured 1138 mm with the rule, 1239 without
        assert off > on + 50

    def test_travel_split_reaches_the_engine(self, tmp_path, monkeypatch):
        # P8-10d's turn split and P8-10e's corner split cut ALEXANDER at the
        # same places (with the corner split on, this pair measured 859 vs
        # 855 mm: no signal left to judge): judge the travel rule alone
        monkeypatch.setattr(mi, "_split_at_turns", lambda rows, turns: [rows])
        monkeypatch.setattr(mi, "SPLIT_CORNERS", False)
        on, _t = self._both_ways(ALEXANDER, tmp_path, "on")
        monkeypatch.setattr(mi, "BREAK_STEP_SPACINGS", 1e9)
        off, _t = self._both_ways(ALEXANDER, tmp_path, "off")
        # measured 846 mm with the rule, 921 without (P8-10c: 840 vs 917)
        assert off > on + 40


# ---- P8-10d: a column sewn back over the previous one's end; satin halves ----

class TestTurnSplitRule:
    """lib/elements/satin_column.py do_satin: every row of an engine satin
    shares its end point with the next, so a separate turn stitch between two
    rows is where the file went from one column to another. A short column
    sewn back over the previous one's end (Barstitch A feet) reverses against
    it and was read as one zigzag."""

    def _run(self, turn=True):
        a = _zig((0, 0), (10, 0))
        b = _zig((11.6, 0), (8.0, 0))       # back over a's last 2 mm
        step = [(a[-1][0] + 0.6, a[-1][1])] if turn else []
        return a, b, a + step + b

    def test_column_sewn_back_over_the_end_is_its_own(self):
        a, b, run = self._run()
        sats = [o for o in mi.classify_run(run) if o.kind == "satin"]
        assert len(sats) == 2
        assert sats[0].rows[0].a == a[0] and sats[1].rows[-1].b == b[-1]

    def test_control_without_the_rule_merges_them(self, monkeypatch):
        monkeypatch.setattr(mi, "_split_at_turns", lambda rows, turns: [rows])
        _a, _b, run = self._run()
        assert sum(o.kind == "satin" for o in mi.classify_run(run)) == 1

    def test_one_column_is_not_cut(self):
        sats = [o for o in mi.classify_run(_zig((0, 0), (20, 0))) if o.kind == "satin"]
        assert len(sats) == 1 and len(sats[0].rows) == 100

    def test_tatami_rows_keep_their_turns(self):
        # rows joined by a turn stitch every time: a fill, not cut
        rows = []
        for k in range(12):
            y = 0.4 * k
            xs = (0.0, 10.0) if k % 2 == 0 else (10.0, 0.0)
            rows += [(xs[0], y), (xs[1], y)]
        objs = [o for o in mi.classify_run(rows) if o.kind in ("satin", "fill")]
        assert len(objs) == 1 and objs[0].kind == "fill"


CHRISTOPHER = REPO / "docs" / "evidence" / "P6-1" / "out" / "005-Christopher.dst"


@needs_binary
class TestP810dEngine:
    """Barstitch Bold batch output, source counted from the font: ALEXANDER
    35 satins, Christopher 31."""

    _both_ways = TestP810cEngine._both_ways

    def test_turn_split_reaches_the_engine(self, tmp_path, monkeypatch):
        on, tree_on = self._both_ways(ALEXANDER, tmp_path, "on")
        monkeypatch.setattr(mi, "_split_at_turns", lambda rows, turns: [rows])
        off, tree_off = self._both_ways(ALEXANDER, tmp_path, "off")
        assert len(_paths(tree_on, "satin")) == 35
        assert len(_paths(tree_off, "satin")) == 31
        # measured 775 mm with the rule, 840 without
        assert off > on + 40

    def test_halves_join_off_resews_closer(self, tmp_path, monkeypatch):
        off, tree_off = self._both_ways(CHRISTOPHER, tmp_path, "off")
        monkeypatch.setattr(mi, "MERGE_SATIN_HALVES", True)
        on, tree_on = self._both_ways(CHRISTOPHER, tmp_path, "on")
        # three pairs of different columns were joined (labelled corpus)
        assert len(_paths(tree_off, "satin")) == len(_paths(tree_on, "satin")) + 3
        # measured 696 mm off, 879 on
        assert on > off + 100


# ---- P8-10e: corners, hooks ---------------------------------------------------

class TestCornerSplitRule:
    """lib/elements/satin_column.py do_satin: an engine satin's rows go a ->
    b -> next a, each reversing against the one before (or, in an open
    zigzag underlay, turning the same way every row). One row at about a
    right angle between two runs of reversing rows is where the file turned
    from one column into another (DejaVu's L: stem, then foot); 16 of 17
    such joints on the labelled corpus were column boundaries."""

    def _run(self):
        # DejaVu's L as the file sews it: the stem's rows run across x; at
        # its last needle point the foot starts, rows across y, so the one
        # row between them is square to both
        stem = _zig((15.0, 1.0), (15.0, 13.2), width=1.7, step=0.35)
        x0, y0 = stem[-1]
        foot = [(x0 + 0.175 * (k // 2) * 2, y0 if k % 2 == 0 else y0 - 1.1)
                for k in range(1, 34)]
        return stem, foot, stem + foot

    def test_corner_splits_the_columns(self):
        stem, foot, run = self._run()
        sats = [o for o in mi.classify_run(run) if o.kind == "satin"]
        assert len(sats) == 2
        # no rung of the stem runs along y (the foot's direction)
        assert all(abs(r.dir[0]) > 0.9 for r in sats[0].rows)

    def test_control_without_the_rule_merges_them(self, monkeypatch):
        monkeypatch.setattr(mi, "SPLIT_CORNERS", False)
        _s, _f, run = self._run()
        assert sum(o.kind == "satin" for o in mi.classify_run(run)) == 1

    def test_open_zigzag_is_not_cut(self, monkeypatch):
        # underlay rows at 45 deg either side: every joint turns ~90 deg,
        # none of them is between two reversals
        pts = [(1.2 * k, 0.0 if k % 2 == 0 else 1.2) for k in range(20)]
        on = [(p.i0, p.i1) for p in mi.segment(pts) if p.kind == "zigzag"]
        monkeypatch.setattr(mi, "SPLIT_CORNERS", False)
        assert on == [(p.i0, p.i1) for p in mi.segment(pts) if p.kind == "zigzag"]
        assert len(on) == 1 and on[0][1] - on[0][0] >= 17


class TestHookRules:
    """The stitch that arrives at a column (lib/elements/satin_column.py
    to_stitch_groups -> connect_and_add) can read as its first row."""

    def test_end_row_in_extra_stitches_is_not_a_rung(self, monkeypatch):
        """satin_column.py _get_split_points_default: a row is cut into
        pieces only when longer than max_stitch_length, and the way back
        takes the same count; a first row sewn as two stitches, no longer than
        single-stitch rows after it, is a running line, not a rung."""
        col = _zig((0, 0), (10, 0), width=3.0, step=0.2)
        hook_start = (col[0][0] + 0.3, -col[0][1] * 0.6)
        mid = ((hook_start[0] + col[0][0]) / 2, (hook_start[1] + col[0][1]) / 2)
        run = [hook_start, mid] + col
        seq = mi.recognize_block([run], [(False, False)])
        s = next(o for o in seq if o.kind == "satin")
        assert s.rows[0].a == col[0]
        monkeypatch.setattr(mi, "TRIM_PIECES", False)
        seq = mi.recognize_block([run], [(False, False)])
        s = next(o for o in seq if o.kind == "satin")
        assert s.rows[0].a == hook_start

    def test_fit_past_hook_leaves_a_plain_fit_alone(self, monkeypatch):
        """The retry runs only when the plain fit fails (McKenzie's closed
        columns: TestP810eEngine); where the plain fit works it changes
        nothing."""
        col = _zig((0, 0), (20, 0), width=3.0, step=0.2)
        ul = _line((0.5, -1.0), (19.5, -1.0)) + _line((19.5, 1.0), (1.5, 1.0))
        run = ul + col
        seq = mi.recognize_block([run], [(False, False)])
        s = next(o for o in seq if o.kind == "satin")
        monkeypatch.setattr(mi, "FIT_PAST_HOOK", False)
        seq_off = mi.recognize_block([run], [(False, False)])
        s_off = next(o for o in seq_off if o.kind == "satin")
        # the plain fit already handles this column (P8-10c); the retry
        # must not change it
        assert [k for k, _ in s.ul_model] == [k for k, _ in s_off.ul_model] == ["contour"]


DEJAVU_ALEXANDER = REPO / "docs" / "evidence" / "P8-10e" / "dejavu_ALEXANDER.dst"


def _ex_mi_best(file_path, resew_path):
    """Excess + missing at the best of the 3 x 3 one-DST-step shifts around
    the bounding-box match (P8-10e: one step of difference in the box corner
    read as 1.4 m on wide_shape)."""
    steps = (-0.1, 0.0, 0.1)
    return min(_unmatched_mm(file_path, resew_path, (dx, dy))
               + _unmatched_mm(resew_path, file_path, (-dx, -dy))
               for dx in steps for dy in steps)


@needs_binary
class TestP810eEngine:
    def _ways(self, path, tmp_path, name):
        tree, _p, _r = _import(path)
        r = _resew(tree, tmp_path, name)
        return _ex_mi_best(path, r), tree

    def test_best_shift_measure_controls(self):
        f = BASE / "cap_logo" / "cap_logo.dst"
        # the file against itself: only the floor (stitches after jumps)
        base = _ex_mi_best(f, f)
        assert _unmatched_mm(f, f) + _unmatched_mm(f, f) == base
        # another design is far off
        assert _ex_mi_best(f, BASE / "round_patch" / "round_patch.dst") > base + 5000

    def test_corner_split_reaches_the_engine(self, tmp_path, monkeypatch):
        on, tree_on = self._ways(DEJAVU_ALEXANDER, tmp_path, "on")
        monkeypatch.setattr(mi, "SPLIT_CORNERS", False)
        off, tree_off = self._ways(DEJAVU_ALEXANDER, tmp_path, "off")
        assert len(_paths(tree_on, "satin")) == len(_paths(tree_off, "satin")) + 3
        # measured 545 mm with the rule, 583 without
        assert off > on + 20

    def test_fit_past_hook_reaches_the_engine(self, tmp_path, monkeypatch):
        ns = "{http://inkstitch.org/namespace}contour_underlay"
        sf = TestP810cEngine._short_first_rungs
        on, tree_on = self._ways(MCKENZIE, tmp_path, "on")
        monkeypatch.setattr(mi, "FIT_PAST_HOOK", False)
        off, tree_off = self._ways(MCKENZIE, tmp_path, "off")
        contour = [sum(p.get(ns) == "True" for p in _paths(t, "satin"))
                   for t in (tree_on, tree_off)]
        # measured 25 of 26 satins with their contour underlay, 19 without
        assert contour[0] >= contour[1] + 5
        assert sf(tree_on) < sf(tree_off)
        # measured 895 mm with the rule, 906 without
        assert off > on

    def test_extra_pieces_trim_reaches_the_engine(self, tmp_path, monkeypatch):
        on, tree_on = self._ways(CHRISTOPHER, tmp_path, "on")
        monkeypatch.setattr(mi, "TRIM_PIECES", False)
        off, tree_off = self._ways(CHRISTOPHER, tmp_path, "off")
        assert TestP810cEngine._short_first_rungs(tree_on) < \
            TestP810cEngine._short_first_rungs(tree_off)
        # measured 635 mm with the rule, 658 without
        assert off > on + 10


# ---------------------------------------------------------------------------
# Underlay passes, jumps with the thread uncut (PR #92)
# ---------------------------------------------------------------------------
def _box_layer(x0, x1, angle):
    from shapely.geometry import box
    return mi.Obj("fill", [], poly=box(x0, 0, x1, 10), angle=angle, spacing=3.0)


class TestUnderlayPasses:
    def _angles(self, *layers):
        return [[round(o.angle, 1) for o in p] for p in mi._underlay_passes(list(layers))]

    def test_sections_side_by_side_are_one_pass(self):
        assert self._angles(_box_layer(0, 10, 90), _box_layer(10, 20, 90), _box_layer(20, 30, 89.4)) \
            == [[90, 90, 89.4]]

    def test_same_angle_on_top_of_itself_is_two_passes(self):
        assert len(self._angles(_box_layer(0, 10, 90), _box_layer(1, 10, 90))) == 2

    def test_cross_hatch_stays_two_layers(self):
        assert self._angles(_box_layer(0, 10, 45), _box_layer(10, 20, 45), _box_layer(0, 20, -45)) \
            == [[45, 45], [-45]]


def _records(*items):
    import pyembroidery as pe
    code = {"S": pe.STITCH, "J": pe.JUMP, "T": pe.TRIM}
    return [[x, y, code[c]] for c, x, y in items]


class TestCarriedJumps:
    def test_a_jump_that_ends_at_the_needle_drop_is_carried(self):
        lengths, at = mi._carried_jumps(_records(
            ("S", 0, 0), ("S", 5, 0), ("J", 60, 0), ("S", 60, 0), ("S", 65, 0)))
        assert (lengths, at) == ([4], {2})

    def test_a_long_stitch_stored_as_a_jump_is_thread(self):
        """The format's split of one long stitch: the last part is the stitch, not a jump."""
        assert mi._carried_jumps(_records(
            ("S", 0, 0), ("S", 5, 0), ("J", 100, 0), ("S", 145, 0), ("S", 5, 4)))[1] == set()

    def test_short_or_cut_jumps_are_left(self):
        assert mi._carried_jumps(_records(
            ("S", 0, 0), ("S", 5, 0), ("J", 20, 0), ("S", 20, 0), ("S", 25, 0), ("T", 25, 0),
            ("J", 90, 0), ("S", 90, 0), ("S", 95, 0))) == ([4, 2], set())

    def test_rows_stored_as_jumps_are_not_cut_up(self):
        rows = [("S", 0, 0), ("S", 5, 0)]
        for i in range(4):
            x = 140 if i % 2 == 0 else 0
            rows += [("J", x, 4 * i), ("S", x, 4 * i)]
        assert mi._carried_jumps(_records(*rows, ("S", 5, 20)))[1] == set()


def test_the_cut_of_a_merged_section_is_kept():
    a, b, c = (mi.Obj(k, []) for k in ("fill", "merged", "fill"))
    b.trim_after = True
    mi._hand_back_cuts([a, b, c], "merged")
    assert (a.trim_after, c.trim_after) == (True, False)


@needs_binary
def test_a_carried_jump_is_not_sewn_as_a_line(tmp_path, monkeypatch):
    """Two bars with an uncut 20 mm jump between them, in one colour. Control: without the rule
    the importer sews across the gap."""
    import pyembroidery as pe
    pat = pe.EmbPattern()
    pat.add_thread({"hex": "#204080"})
    for x0 in (0, 250):
        if x0:
            pat.add_stitch_absolute(pe.JUMP, x0, 0)
        for i in range(60):
            pat.add_stitch_absolute(pe.STITCH, x0 + (50 if i % 2 else 0), i * 2)
    pat.add_stitch_absolute(pe.END, 0, 0)
    path = tmp_path / "bars.dst"
    pe.write(pat, str(path))

    def in_the_gap(tree):
        """Elements that span the gap (a bar is 5 mm wide)."""
        from cli_anything_inkstitch.svg.geometry import path_bbox
        boxes = [path_bbox(p.get("d")) for p in tree.getroot().iter("{http://www.w3.org/2000/svg}path")
                 if p.get(INK + "satin_column") or p.get(INK + "running_stitch_length_mm")]
        return sum(b[2] - b[0] > 10 * mi.PX_PER_MM for b in boxes)

    tree, payload, _ = _import(path)
    assert payload["carried_jumps_cut"] == 1 and in_the_gap(tree) == 0
    from cli_anything_inkstitch.embroidery import machine_replan
    monkeypatch.setattr(machine_replan, "cut_carried_jumps", lambda path, blocks: 0)
    tree, _, _ = _import(path)
    assert in_the_gap(tree) >= 1
