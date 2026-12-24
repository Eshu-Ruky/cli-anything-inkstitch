"""P7-1 Auto Fabric: `document set-fabric` applies a fabric's settings to every element."""

from __future__ import annotations

import json
import math

import pytest
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import fabric as fb

from test_resize import SQUARE, _attrs, _cli, _col, _points, _project, _row_spacing


def _set(proj, *a):
    r = _cli("document", "set-fabric", "--project", proj, *a)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


FILL = ('<path id="f" d="M10,10 H40 V40 H10 Z" fill="#c00" stroke="none" '
        'inkstitch:angle="0"/>')


class TestRules:
    def test_satin_takes_the_fabric_ladder_at_its_width(self):
        r = fb.recalc_satin({}, {"median": 3.0, "widest": 3.0}, "fleece", "standard")
        s = r["set"]
        assert s["contour_underlay"] == "true"                    # 3 mm: edge walk
        assert s["zigzag_underlay"] == "true"                     # fleece zigzag from 3 mm
        assert s["pull_compensation_mm"] == "0.3"
        assert s["zigzag_spacing_mm"] == "0.38"
        assert s["short_stitch_inset"] == "30 50"
        assert r["unmanaged"] == []                               # unset values are adopted

    def test_hand_set_value_is_kept_unless_overwrite(self):
        p = {"contour_underlay": "true", "pull_compensation_mm": "0.55"}
        r = fb.recalc_satin(p, {"median": 3.0, "widest": 3.0}, "knit", "standard")
        assert "pull_compensation" in r["kept"]
        assert "pull_compensation_mm" not in r["set"]
        r = fb.recalc_satin(p, {"median": 3.0, "widest": 3.0}, "knit", "standard",
                            overwrite=True)
        assert r["set"]["pull_compensation_mm"] == "0.3"

    def test_tatami_fill_and_other_methods(self):
        r = fb.recalc_fill({}, "fleece", "standard")
        assert r["set"] == {"row_spacing_mm": "0.35", "fill_underlay_angle": "45 -45",
                            "fill_underlay_row_spacing_mm": "1", "pull_compensation_mm": "0.4",
                            "fill_underlay_inset_mm": "0.4",
                            "running_stitch_length_mm": "2"}
        r = fb.recalc_fill({"fill_method": "contour_fill"}, "fleece", "standard")
        assert set(r["set"]) == {"fill_underlay_angle", "fill_underlay_row_spacing_mm",
                                 "fill_underlay_inset_mm"}
        r = fb.recalc_fill({"fill_method": "cross_stitch"}, "fleece", "standard")
        assert r["set"] == {} and r["unmanaged"]

    def test_small_fill_keeps_a_single_underlay(self):
        # skill section 12: under 5 mm in any dimension, no cross-hatch (P7-9 gate)
        r = fb.recalc_fill({}, "fleece", "standard", size_mm=(4.9, 6.0))
        assert set(r["set"]) == {"row_spacing_mm", "pull_compensation_mm",
                                 "fill_underlay_inset_mm", "running_stitch_length_mm"} and r["small_fill"]
        big = fb.recalc_fill({}, "fleece", "standard", size_mm=(5.0, 6.0))["set"]
        assert big["fill_underlay_angle"] == "45 -45"
        # a fill set for fleece before, now small: the cross-hatch is taken back off
        r = fb.recalc_fill(big, "fleece", "fleece", size_mm=(4.0, 4.0))
        assert r["set"] == {"fill_underlay_angle": None, "fill_underlay_row_spacing_mm": None}

    def test_underlay_inset_never_cuts_a_shape_in_two(self):
        from shapely.geometry import box
        from shapely.ops import unary_union

        def dumbbell(neck):
            return unary_union([box(0, 0, 8, 8), box(16, 0, 24, 8),
                                box(7, 4 - neck / 2, 17, 4 + neck / 2)])
        assert fb.underlay_inset_for(dumbbell(1.0), 1.0) == "0.4"
        assert fb.underlay_inset_for(dumbbell(0.6), 1.0) == "0.2"
        assert fb.underlay_inset_for(dumbbell(0.3), 1.0) is None
        # user units: the same drawing at 0.5 mm a unit has a 0.5 mm neck
        assert fb.underlay_inset_for(dumbbell(1.0), 0.5) == "0.2"

    def test_underlay_inset_follows_an_edited_shape_and_keeps_a_hand_value(self):
        r = fb.recalc_fill({"fill_underlay_inset_mm": "0.4"}, "knit", "knit", inset_mm="0.2")
        assert r["set"]["fill_underlay_inset_mm"] == "0.2"
        r = fb.recalc_fill({"fill_underlay_inset_mm": "0.7"}, "knit", "standard")
        assert "fill_underlay_inset_mm" in r["kept"]

    def test_going_back_removes_what_the_fabric_added(self):
        # standard -> knit -> standard lands on what standard sets from scratch
        std = fb.recalc_fill({}, "standard", "standard", overwrite=True)["set"]
        start = {**std}
        knit = {**start, **fb.recalc_fill(start, "knit", "standard")["set"]}
        back = {**knit, **fb.recalc_fill(knit, "standard", "knit")["set"]}
        assert {k: v for k, v in back.items() if v is not None} == std

    def test_standard_fill_follows_rukys_review(self):
        """Ruky's review of the P9-1 demo: 90 deg underlay at 1.0-1.5 mm rows,
        0.2-0.4 mm pull compensation, 1.5-2.0 mm travel stitches. Engine-measured
        in docs/evidence/P9-1-review (underlay rows 0.75 -> 1.0 mm, longest
        travel 4.0 -> 2.0 mm)."""
        std = fb.FILL_FABRICS["standard"]
        assert 1.0 <= float(std["fill_underlay_row_spacing_mm"]) <= 1.5
        assert 0.2 <= float(std["pull_compensation_mm"]) <= 0.4
        assert "fill_underlay_angle" not in std     # engine default: fill angle + 90
        for fabric, p in fb.FILL_FABRICS.items():
            assert 1.5 <= float(p["running_stitch_length_mm"]) <= 2.0, fabric


ENGINE_DEFAULTS = {"zigzag_underlay": "false", "zigzag_spacing_mm": "0.4",
                   "center_walk_underlay": "false", "contour_underlay": "false"}


def _effective(attrs):
    return {k: v for k, v in attrs.items() if ENGINE_DEFAULTS.get(k) != v}


class TestCommand:
    def test_small_fill_in_the_document(self, tmp_path):
        small = '<path id="s" d="M10,10 h4 v8 h-4 Z" fill="#00c" inkstitch:angle="0"/>'
        proj, svg = _project(tmp_path, small + FILL)
        _set(proj, "knit")
        assert "fill_underlay_angle" not in _attrs(svg, "s")
        assert _attrs(svg, "f")["fill_underlay_angle"] == "45 -45"

    def test_disc_drawn_with_arcs_is_not_small(self, tmp_path):
        # path_bbox takes an arc to its endpoint: this disc measured 0 mm tall
        disc = ('<path id="c" d="M10,30 A20,20 0 0 1 50,30 A20,20 0 0 1 10,30 Z" '
                'fill="#0a0" inkstitch:angle="0"/>')
        proj, svg = _project(tmp_path, disc)
        _set(proj, "knit")
        assert _attrs(svg, "c")["fill_underlay_angle"] == "45 -45"

    def test_applies_to_every_element_and_stores_the_fabric(self, tmp_path):
        proj, svg = _project(tmp_path, _col("c", 5, 3) + FILL)
        d = _set(proj, "knit")
        assert d["elements"]["satin"] == 1 and d["elements"]["fill"] == 1
        assert d["from"] == "standard" and d["from_source"] == "detected"
        assert _attrs(svg, "c")["pull_compensation_mm"] == "0.3"
        assert _attrs(svg, "f")["row_spacing_mm"] == "0.3"
        ctx = json.loads(_cli("document", "get-context", "--project", proj).output)
        assert ctx["context"]["fabric"] == "knit"

    def test_round_trip_is_reversible(self, tmp_path):
        proj, svg = _project(tmp_path, _col("c", 5, 3) + FILL)
        _set(proj, "twill")
        twill = (_attrs(svg, "c"), _attrs(svg, "f"))
        d = _set(proj, "fleece")
        assert d["from"] == "twill" and d["from_source"] == "project"
        assert _attrs(svg, "f")["row_spacing_mm"] == "0.35"
        _set(proj, "twill")
        # the same settings as the engine reads them: an explicit engine default
        # (zigzag_underlay false, zigzag_spacing_mm 0.4) equals leaving it unset
        assert (_effective(_attrs(svg, "c")), _attrs(svg, "f")) == (_effective(twill[0]), twill[1])

    def test_dry_run_and_undo(self, tmp_path):
        proj, svg = _project(tmp_path, _col("c", 5, 3) + FILL)
        before = svg.read_bytes()
        d = _set(proj, "fleece", "--dry-run")
        assert d["recalculated"]["f"]["row_spacing_mm"] == "0.35"
        assert svg.read_bytes() == before
        _set(proj, "fleece")
        assert svg.read_bytes() != before
        for _ in range(2):    # the context change, then the document change
            assert _cli("session", "undo", "--project", proj).exit_code == 0
        assert etree.tostring(etree.parse(str(svg)).getroot(), method="c14n") == \
            etree.tostring(etree.fromstring(before), method="c14n")

    def test_resize_follows_the_project_fabric(self, tmp_path):
        proj, svg = _project(tmp_path, _col("c", 5, 4))
        _set(proj, "fleece")
        r = _cli("document", "resize", "--project", proj, "--scale", "0.3")
        d = json.loads(r.output)
        assert d["fabric"] == "fleece" and d["fabric_source"] == "project"
        a = _attrs(svg, "c")      # 1.2 mm now: fleece's centre walk; under 2 mm on pile the
        # comp is capped at 0.15 a side (P7-9a)
        assert a["center_walk_underlay"] == "true" and a["pull_compensation_mm"] == "0.15"

    def test_unknown_fabric_and_list(self, tmp_path):
        proj, _ = _project(tmp_path, FILL)
        assert _cli("document", "set-fabric", "--project", proj, "silk").exit_code != 0
        d = json.loads(_cli("document", "set-fabric", "--list").output)
        assert d["fabrics"]["fleece"]["fill"]["row_spacing_mm"] == "0.35"


# ---- the engine sews it (CLAUDE.md rule 3) ----

def _directions(pts, min_len=1.5):
    """Stitches longer than min_len, binned by direction (15 degree bins, 0-180)."""
    from collections import Counter
    c = Counter()
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if math.hypot(x1 - x0, y1 - y0) >= min_len:
            c[round(math.degrees(math.atan2(y1 - y0, x1 - x0)) / 15) * 15 % 180] += 1
    return c


def _span_y(pts, xlo, xhi):
    ys = [p[1] for p in pts if xlo < p[0] < xhi]
    return max(ys) - min(ys)


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def test_fill_rows_open_for_fleece(self, tmp_path):
        ctl, _ = _project(tmp_path, SQUARE, name="ctl")
        proj, _ = _project(tmp_path, SQUARE, name="fl")
        _set(proj, "fleece")
        assert _row_spacing(_points(ctl), 15, 35) == pytest.approx(0.25, rel=0.05)
        assert _row_spacing(_points(proj), 15, 35) == pytest.approx(0.35, rel=0.05)

    def test_knit_sews_a_cross_hatch_underlay(self, tmp_path):
        ctl, _ = _project(tmp_path, FILL, name="ctl")        # underlay at angle + 90
        proj, _ = _project(tmp_path, FILL, name="kn")
        _set(proj, "knit")
        # control (the measure): top rows at 0, the one underlay layer at 90,
        # a few diagonal travel/lock stitches (25 of ~1280 measured)
        c, k = _directions(_points(ctl)), _directions(_points(proj))
        assert c[0] > 500 and c[90] > 200 and c[45] + c[135] < 40
        # knit: the underlay is two layers at 45 and -45, none at 90
        assert k[0] > 500 and k[45] > 200 and k[135] > 200 and k[90] < 20

    def test_fleece_satin_sews_wider(self, tmp_path):
        # pull comp 0.2 (standard) vs 0.3 (fleece) per side on a 3 mm column
        std, _ = _project(tmp_path, _col("c", 10, 3), name="std")
        _set(std, "standard")
        fl, _ = _project(tmp_path, _col("c", 10, 3), name="fl")
        _set(fl, "fleece")
        w_std, w_fl = _span_y(_points(std), 15, 35), _span_y(_points(fl), 15, 35)
        assert w_std == pytest.approx(3.4, abs=0.05)
        assert w_fl - w_std == pytest.approx(0.2, abs=0.05)


# ---- P7-1a: a seamed split satin is not closed to the wide band ----

class TestSeam:
    def test_rule(self):
        from cli_anything_inkstitch.embroidery import spacing as sp
        assert sp.has_seam(14, 7) and not sp.has_seam(14, 7, method="staggered")
        assert not sp.has_seam(14, 7, random_phase=True) and not sp.has_seam(6, 7)
        sewn = sp.sewn_length_mm(14, 7)                       # two 7.0 mm pieces
        assert sp.spacing_for(sewn) == 0.36                   # the old, seam-blind answer
        assert sp.spacing_for(sewn, seam=True) == 0.4
        # staggered keeps the wide band (no seam; P6-6a's test)
        assert sp.spacing_for(sp.sewn_length_mm(10, 7, method="staggered")) == 0.36

    def test_set_fabric_leaves_the_seamed_column_at_0_4(self, tmp_path):
        col = _col("s", 10, 14, 'inkstitch:contour_underlay="true" inkstitch:zigzag_underlay="true" '
                                'inkstitch:max_stitch_length_mm="7"')
        proj, svg = _project(tmp_path, col)
        _set(proj, "standard")
        assert _attrs(svg, "s").get("zigzag_spacing_mm", "0.4") == "0.4"


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestSeamEngine:
    def test_closed_seam_is_a_density_error_open_is_not(self, tmp_path):
        # reference wide_shape under set-fabric standard: its 14 mm column split
        # at 7 (measured 36 vs 28 /mm² on the seam)
        import shutil
        from pathlib import Path
        ref = Path(__file__).parent / "fixtures" / "reference" / "wide_shape.svg"
        peaks = {}
        for s in ("0.36", "0.4"):
            svg = tmp_path / f"w{s}.svg"
            shutil.copy(ref, svg)
            proj = str(tmp_path / f"w{s}.json")
            assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
            _set(proj, "standard")      # pull comp 0.3 on the 14 mm columns (width rule)
            r = _cli("params", "set", "--project", proj, "--id", "wide_split",
                     "--zigzag-spacing-mm", s)
            assert r.exit_code == 0, r.output
            r = _cli("preview", "density", "--project", proj, "--out", str(tmp_path / f"{s}.png"))
            peaks[s] = json.loads(r.output)["peak_per_mm2"]
        assert peaks["0.36"] >= 35 > peaks["0.4"]
