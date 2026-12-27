"""`tools puff-check` / embroidery.puff_check.check_puff: each fault is put into
a design that passes without it, so every check is shown to fire on its own
fault and stay quiet on the control (CLAUDE.md rules 3 and 4a)."""

from __future__ import annotations

import hashlib
import json
import math

import pytest
from click.testing import CliRunner
from lxml import etree

pytest.importorskip("shapely")

from cli_anything_inkstitch.binary import discover  # noqa: E402
from cli_anything_inkstitch.cli import root  # noqa: E402
from cli_anything_inkstitch.embroidery import puff as pf  # noqa: E402
from cli_anything_inkstitch.embroidery import puff_check as pc  # noqa: E402

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
INK = "{http://inkstitch.org/namespace}"
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
FLAT = '<rect id="bg" x="2" y="40" width="50" height="10" fill="#e0e0e0"/>'


def _sat(i, d, extra=""):
    return (f'<path id="{i}" d="{d}" fill="none" stroke="#1565c0" stroke-width="0.3" '
            f'inkstitch:satin_column="True" {extra}/>')


def _col(i, y=10, w=4, x0=5, x1=35, extra=""):
    return _sat(i, f"M{x0},{y} L{x1},{y} M{x0},{y + w} L{x1},{y + w}", extra)


def _cli(*a, ok=True):
    r = CliRunner().invoke(root, ["--json", *a])
    assert not ok or r.exit_code == 0, r.output
    return json.loads(r.output) if r.exit_code == 0 else r


def _project(tmp_path, body, puff=None):
    svg = tmp_path / "d.svg"
    svg.write_text(f'<svg {NS} width="60mm" height="60mm" viewBox="0 0 60 60">{V4}{body}</svg>')
    proj = str(tmp_path / "d.json")
    _cli("document", "open", "--project", proj, "--svg", str(svg))
    if puff:
        _cli("tools", "puff", "--project", proj, "--ids", puff)
    return proj, svg


def _edit(proj, svg, change):
    """Change the design by hand, as another tool or the person would."""
    tree = etree.parse(str(svg))
    change({e.get("id"): e for e in tree.getroot().iter() if isinstance(e.tag, str)})
    tree.write(str(svg))
    _cli("document", "open", "--project", proj, "--svg", str(svg), "--force")


def _found(out, severity=None):
    return {f["check"] for f in out["findings"] if severity in (None, f["severity"])}


def _shape(proj, ids=None):
    return pc.check_puff(proj, ids=ids, stitches=False)


# ---- shapes ----------------------------------------------------------------------

def test_no_puff_does_not_apply(tmp_path):
    proj, _ = _project(tmp_path, FLAT + _col("p"))
    assert _shape(proj) == {"applies": False, "ok": True, "columns": [], "findings": [],
                            "stitches_checked": False}


def test_good_puff_is_clean_and_every_finding_has_the_agreed_shape(tmp_path):
    proj, _ = _project(tmp_path, FLAT + _col("p"), puff="p")
    out = _shape(proj)
    assert out["ok"] and out["findings"] == []
    assert out["columns"] == [{"id": "p", "state": "puffed", "narrowest_mm": 4.0,
                               "widest_mm": 4.0}]


@pytest.mark.parametrize("w,check,severity", [
    (1.5, "too_narrow", "error"), (2.5, "narrow", "warning"), (4, None, None),
    (8.5, "wide", "warning"), (12, "wide_split", "warning"), (22, "too_wide", "error")])
def test_width_of_a_column_not_puffed_yet(tmp_path, w, check, severity):
    proj, _ = _project(tmp_path, _col("p", w=w))
    out = _shape(proj, ["p"])
    assert out["columns"][0]["state"] == "planned"
    assert [(f["check"], f["severity"]) for f in out["findings"]] == \
        ([(check, severity)] if check else [])
    for f in out["findings"]:
        assert set(f) == {"severity", "object", "check", "message", "source", "at", "value",
                          "limit", "unit", "fix"}
        assert f["source"] == "puff" and f["value"] == pytest.approx(w, abs=0.05)
        assert 5 <= f["at"][0] <= 35 and 10 <= f["at"][1] <= 10 + w     # page mm, on the column
        assert set(f["fix"]) == {"command", "auto", "note"}


def test_at_is_page_mm_whatever_the_units(tmp_path):
    svg = tmp_path / "px.svg"
    svg.write_text(f'<svg {NS} width="60mm" height="60mm" viewBox="100 200 120 120">{V4}'
                   + _sat("p", "M110,220 L170,220 M110,223 L170,223") + "</svg>")
    proj = str(tmp_path / "px.json")
    _cli("document", "open", "--project", proj, "--svg", str(svg))
    f = _shape(proj, ["p"])["findings"][0]
    assert f["check"] == "too_narrow" and f["value"] == pytest.approx(1.5, abs=0.01)
    assert f["at"][1] == pytest.approx(10.75, abs=0.05) and 5 <= f["at"][0] <= 35


def test_fill_is_not_satin(tmp_path):
    proj, _ = _project(tmp_path, FLAT)
    assert _found(_shape(proj, ["bg"]), "error") == {"not_satin"}


def test_gap_between_columns(tmp_path):
    for gap, hit in ((0.8, True), (2.0, False)):
        proj, _ = _project(tmp_path, _col("p") + _col("q", y=14 + gap))
        assert ("narrow_gap" in _found(_shape(proj, ["p", "q"]))) is hit


def test_small_counter(tmp_path):
    def ring(r):
        c = lambda q: f"M{20 + q},20 A{q},{q} 0 1 1 {20 - q},20 A{q},{q} 0 1 1 {20 + q},20"  # noqa
        return _sat("o", f"{c(r + 4)} {c(r)}")
    for r, hit in ((0.8, True), (4, False)):
        proj, _ = _project(tmp_path, ring(r))
        assert ("small_counter" in _found(_shape(proj, ["o"]))) is hit


def test_crossing_columns_are_stacked_but_a_join_is_not(tmp_path):
    cross = _sat("q", "M18,2 L18,22 M22,2 L22,22")
    proj, _ = _project(tmp_path, _col("p") + cross)
    assert "stacked" in _found(_shape(proj, ["p", "q"]))
    proj, _ = _project(tmp_path, _col("p") + _sat("q", "M18,14 L18,24 M22,14 L22,24"), puff="p,q")
    assert _shape(proj)["findings"] == []


def test_sharp_corner(tmp_path):
    def bend(deg):
        a, L, w = math.radians(deg), 12, 4
        n0, n1 = (0, 1), (-math.sin(a), math.cos(a))
        k = 1 / (1 + n0[0] * n1[0] + n0[1] * n1[1])
        m = ((n0[0] + n1[0]) * k, (n0[1] + n1[1]) * k)
        rails = []
        for s in (-w / 2, w / 2):
            pts = [(8 + n0[0] * s, 20 + n0[1] * s), (20 + m[0] * s, 20 + m[1] * s),
                   (20 + L * math.cos(a) + n1[0] * s, 20 + L * math.sin(a) + n1[1] * s)]
            rails.append("M" + " L".join(f"{x:.3f},{y:.3f}" for x, y in pts))
        return _sat("p", " ".join(rails))
    for deg, hit in ((95, True), (30, False)):
        proj, _ = _project(tmp_path, bend(deg))
        assert ("sharp_corner" in _found(_shape(proj, ["p"]))) is hit


# ---- settings, ends, order ----------------------------------------------------------

@pytest.mark.parametrize("name,value,check,severity", [
    ("zigzag_spacing_mm", "0.4", "spacing_too_open", "error"),
    ("zigzag_spacing_mm", "0.25", "spacing_too_open", "warning"),
    ("zigzag_spacing_mm", "0.1", "spacing_too_tight", "warning"),
    ("zigzag_underlay", "True", "underlay_on", "error"),
    ("contour_underlay", "yes", "underlay_on", "error"),
    ("center_walk_underlay", "False", "no_tack_down", "warning"),
    ("pull_compensation_mm", "0.2", "pull_compensation_on", "warning"),
    ("pull_compensation_percent", "0 5", "pull_compensation_on", "warning"),
    ("max_stitch_length_mm", "2", "split_on", "error")])
def test_changed_setting_is_found_and_the_fix_repairs_it(tmp_path, name, value, check, severity):
    proj, svg = _project(tmp_path, FLAT + _col("p"), puff="p")
    _edit(proj, svg, lambda e: e["p"].set(INK + name, value))
    f = [f for f in _shape(proj)["findings"]]
    assert [(x["check"], x["severity"]) for x in f] == [(check, severity)]
    if f[0]["fix"]["command"]:
        assert f[0]["fix"]["auto"]
        _cli(*f[0]["fix"]["command"].split(), "--project", proj)
        assert _shape(proj)["findings"] == []


def test_fix_keeps_the_chosen_spacing_foam_and_cap_depth(tmp_path):
    proj, svg = _project(tmp_path, FLAT + _col("p"))
    _cli("tools", "puff", "--project", proj, "--ids", "p", "--spacing-mm", "0.2",
         "--foam-mm", "4", "--cap-depth-mm", "2")
    _edit(proj, svg, lambda e: e["p"].set(INK + "zigzag_underlay", "True"))
    assert _shape(proj)["findings"][0]["fix"]["command"] == \
        "tools puff --ids p --foam-mm 4 --spacing-mm 0.2 --cap-depth-mm 2"


def test_missing_cap_stop_and_order(tmp_path):
    proj, svg = _project(tmp_path, FLAT + _col("p"), puff="p")

    def drop_cap(e):
        e["p_puff_cap_end"].getparent().remove(e["p_puff_cap_end"])
    _edit(proj, svg, drop_cap)
    out = _shape(proj)
    assert _found(out, "error") == {"open_end"} and not out["ok"]
    assert out["findings"][0]["at"][0] == pytest.approx(35.3, abs=0.1)

    def no_stop(e):
        e["bg"].attrib.pop(INK + "stop_after")
    _edit(proj, svg, no_stop)
    assert _found(_shape(proj)) == {"open_end", "foam_stop_missing"}

    def flat_last(e):
        e["p"].getparent().append(e["bg"])
    _edit(proj, svg, flat_last)
    out = _shape(proj)
    assert "flat_over_foam" in _found(out, "error")
    _cli(*out["findings"][0]["fix"]["command"].split(), "--project", proj)
    assert _shape(proj)["findings"] == []


def test_sequencing_after_the_puff_moves_the_caps_and_the_fix_puts_them_back(tmp_path):
    proj, _ = _project(tmp_path, _col("flat", y=30) + FLAT + _col("p"), puff="p")
    assert _shape(proj)["findings"] == []
    _cli("tools", "sequence", "--project", proj, "--cap")
    out = _shape(proj)
    assert _found(out) == {"cap_over_column"}
    _cli(*out["findings"][0]["fix"]["command"].split(), "--project", proj)
    assert _shape(proj)["findings"] == []


def test_flat_after_a_stop_behind_the_puff_is_only_noted(tmp_path):
    proj, svg = _project(tmp_path, FLAT + _col("p"), puff="p")

    def after(e):
        e["p"].set(INK + "stop_after", "True")
        late = etree.SubElement(e["p"].getparent(), "{http://www.w3.org/2000/svg}rect")
        for k, v in dict(id="late", x="5", y="25", width="10", height="5", fill="#c00").items():
            late.set(k, v)
    _edit(proj, svg, after)
    out = _shape(proj)
    assert out["ok"] and _found(out) == {"flat_after_puff"}


def test_check_never_writes(tmp_path):
    proj, svg = _project(tmp_path, FLAT + _col("p"), puff="p")
    files = lambda: {p.name: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
                     for p in tmp_path.iterdir() if p.suffix in (".svg", ".json")}
    before = files()
    pc.check_puff(proj)
    assert files() == before


def test_command(tmp_path):
    proj, _ = _project(tmp_path, FLAT + _col("p"), puff="p")
    out = _cli("tools", "puff-check", "--project", proj, "--no-stitches")
    assert out["ok"] and out["applies"] and not out["stitches_checked"]
    assert _cli("tools", "puff-check", "--project", proj, "--ids", "nope", ok=False).exit_code


# ---- what tools puff does now --------------------------------------------------------

def test_a_second_run_does_not_push_the_bar_further_in(tmp_path):
    proj, svg = _project(tmp_path, _col("p") + _sat("t", "M18,14 L18,24 M22,14 L22,24"),
                         puff="p,t")
    d = lambda: next(e.get("d") for e in etree.parse(str(svg)).iter() if e.get("id") == "t")  # noqa
    from cli_anything_inkstitch.svg.path import flatten_path, split_subpaths
    top = lambda: min(y for _x, y in flatten_path(split_subpaths(d())[0]))  # noqa: E731
    assert top() == pytest.approx(13.2)
    for _ in range(3):
        _cli("tools", "puff", "--project", proj, "--ids", "p,t")
    assert top() == pytest.approx(13.2)


def test_flared_stem_gets_both_caps():
    """A D's stem: one rail flares out in the last 0.5 mm, so the rails differ
    in length and pairing them by length alone tilted the centre line."""
    a = [(0, 0), (0, 0.5), (0, 24.5), (0, 25)]
    b = [(8.5, 0), (6.45, 0.5), (6.45, 24.5), (8.5, 25)]
    assert all(end["rails"] for end in pf.end_caps(a, b, 1.0))
    # the column's own rungs pair the rails: the frame comes out square
    rungs = [[(-1, y), (9, y)] for y in (1, 24)]
    for end in pf.end_caps(a, b, 1.0, rungs=rungs):
        assert abs(end["outward"][1]) > 0.97


def test_slanted_end_gets_a_cap_along_its_edge():
    # a V's arm: rail A turns the corner and follows the top edge to rail B's tip
    a = [(8, 25), (0, 0), (5.6, 0)]
    b = [(14, 25), (6, 0)]
    top = pf.end_caps(a, b, 1.0)[1]
    assert top["slanted"] and top["width_mm"] == pytest.approx(6, abs=0.1)
    assert top["outward"] == pytest.approx((0, -1), abs=0.01)
    (q1, q2), outer = top["rails"]
    assert all(p[1] == pytest.approx(-0.5, abs=0.01) for p in outer)
    assert 1.4 < q1[1] < 2.2 and 1.4 < q2[1] < 2.2


def test_a_thin_tip_does_not_make_the_whole_column_flat(tmp_path):
    proj, _ = _project(tmp_path, _sat("t", "M8,10 L35,10 M5,14 L10,14 L35,14 M11,9 L11,15"))
    assert _cli("tools", "puff", "--project", proj, "--ids", "t", "--dry-run")["skipped"] == []
    body, tips = pf.split_tips([(k / 4, min(5, k / 4 * 2), (0, 0)) for k in range(80)])
    assert tips and min(w for _s, w, _p in body) >= 1.99
    # a column that is thin all along has no tips to forgive
    assert pf.split_tips([(k / 4, 1.5, (0, 0)) for k in range(80)])[1] == []


def test_a_short_piece_never_gets_two_rungs(tmp_path):
    """Two rails and two rungs: the engine takes the two longest as rails."""
    from cli_anything_inkstitch.svg.units import satin_parts
    proj, svg = _project(tmp_path, _sat("s", "M10,10 L10,12 M16,10 L16,12"), puff="s")
    d = next(e.get("d") for e in etree.parse(str(svg)).iter() if e.get("id") == "s")
    rails, rungs = satin_parts(d)
    assert len(rungs) != 2 and [r.split()[0] for r in rails] == ["M10,10", "M16,10"]


def test_unconnected_columns_are_trimmed_apart(tmp_path):
    proj, svg = _project(tmp_path, _col("p") + _col("q", y=25), puff="p,q")
    e = {x.get("id"): x for x in etree.parse(str(svg)).iter()}
    assert e["p"].get(INK + "trim_after") == "True" and e["q"].get(INK + "trim_after") is None


# ---- on Ink/Stitch's own stitches -----------------------------------------------------

def test_measures_on_known_controls():
    """Rule 4a: holes laid by hand, answers known."""
    from shapely.geometry import box
    row = lambda y, gap: [(5 + gap * k, y) for k in range(int(30 / gap) + 1)]  # noqa: E731
    side = lambda x: [(x, 10 + 0.28 * k) for k in range(15)]  # noqa: E731
    area = box(5, 10, 35, 14)
    closed = row(10, 0.18) + row(14, 0.18) + side(4.5) + side(35.5)
    assert pc.uncut_edges(area, closed) == []
    (length, at), = pc.uncut_edges(area, [p for p in closed if p[0] < 35.2])
    assert 2 < length < 4 and at[0] == pytest.approx(35) and 11 < at[1] < 13
    loose = pc.uncut_edges(area, row(10, 0.18) + row(14, 0.4) + side(4.5) + side(35.5))
    assert loose and max(loose)[0] > 25
    recs = [("STITCH", 0, 0), ("STITCH", 1, 0), ("JUMP", 5, 0), ("STITCH", 9, 0),
            ("TRIM", 9, 0), ("JUMP", 20, 0), ("STITCH", 20, 0)]
    holes, sewn, dragged = pc._threads(recs)
    assert (len(holes), sewn, dragged) == (4, [((0, 0), (1, 0))], [((1, 0), (9, 0))])


@engine
class TestStitches:
    def test_good_puff_passes_and_stitches_line_up_with_the_page(self, tmp_path):
        proj, _ = _project(tmp_path, FLAT + _col("p") + _sat("t", "M18,14 L18,24 M22,14 L22,24"),
                           puff="p,t")
        out = pc.check_puff(proj)
        assert out["stitches_checked"] and out["findings"] == []
        assert all(c["uncut_mm"] == 0 and c["bare_mm2"] == 0 for c in out["columns"])

    def test_open_end_is_measured_and_said_once(self, tmp_path):
        proj, svg = _project(tmp_path, FLAT + _col("p"), puff="p")
        _edit(proj, svg, lambda e: e["p_puff_cap_end"].getparent().remove(e["p_puff_cap_end"]))
        out = pc.check_puff(proj)
        assert _found(out) == {"open_end"} and out["columns"][0]["uncut_mm"] > 2

    def test_open_spacing_leaves_the_edge_uncut(self, tmp_path):
        proj, svg = _project(tmp_path, FLAT + _col("p"), puff="p")
        _edit(proj, svg, lambda e: e["p"].set(INK + "zigzag_spacing_mm", "0.6"))
        out = pc.check_puff(proj)
        f = next(f for f in out["findings"] if f["check"] == "foam_not_cut")
        assert f["severity"] == "error" and f["value"] > 20

    def test_split_and_crossing_stitches_perforate_the_foam(self, tmp_path):
        proj, svg = _project(tmp_path, FLAT + _col("p", w=6), puff="p")
        assert "foam_perforated" not in _found(pc.check_puff(proj))
        _edit(proj, svg, lambda e: e["p"].set(INK + "max_stitch_length_mm", "2.5"))
        assert {"foam_perforated", "split_on"} <= _found(pc.check_puff(proj), "error")

    def test_loose_thread_between_columns(self, tmp_path):
        proj, svg = _project(tmp_path, FLAT + _col("p") + _col("q", y=25), puff="p,q")
        assert pc.check_puff(proj)["findings"] == []
        _edit(proj, svg, lambda e: [x.attrib.pop(INK + "trim_after", None) for x in e.values()])
        assert "travel_loose_over_foam" in _found(pc.check_puff(proj), "warning")

    def test_bare_foam(self, tmp_path):
        """Rungs that skip part of the column: the stitches fan and leave a
        bare wedge. Control: the same column with square rungs."""
        proj, svg = _project(tmp_path, FLAT + _col("p", w=6), puff="p")
        assert pc.check_puff(proj)["columns"][0]["bare_mm2"] == 0

        def skew(e):
            e["p"].set("d", "M5,10 L35,10 M5,16 L35,16 M6,9.9 L6,16.1 M14,9.9 L14,16.1 "
                            "M14.2,9.9 L26,16.1 M34,9.9 L34,16.1")
        _edit(proj, svg, skew)
        out = pc.check_puff(proj)
        assert _found(out, "error") & {"foam_not_cut", "foam_shows"}

    def test_wide_corner_splits_only_its_wide_rows(self, tmp_path):
        """A column 5 mm wide with one 11 mm bulge: a split sized for the
        bulge riddled the whole column."""
        body = _sat("p", "M5,20 L15,20 L20,14 L25,20 L40,20 M5,25 L40,25")
        proj, svg = _project(tmp_path, FLAT + body, puff="p")
        e = next(x for x in etree.parse(str(svg)).iter() if x.get("id") == "p")
        assert e.get(INK + "max_stitch_length_mm") in ("10", None)
        assert "foam_perforated" not in _found(pc.check_puff(proj))

    def test_without_the_engine_it_says_so(self, tmp_path):
        proj, _ = _project(tmp_path, FLAT + _col("p"), puff="p")
        out = pc.check_puff(proj, binary="/nonexistent/inkstitch")
        assert not out["stitches_checked"] and _found(out) == {"stitches_not_checked"}
