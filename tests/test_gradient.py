"""P8-3: `gradient` — linear gradient fills the engine sews as colour blends.

Engine readers are cited in embroidery/gradient.py. The binary-backed classes
are the differential proof (CLAUDE.md rule 3): each drives the input two ways
and asserts the stitch plans differ the way the engine contract says.
"""

from __future__ import annotations

import json
import tempfile

import pytest
from lxml import etree
from test_resize import _attrs, _cli, _el, _project

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import gradient as gr

SVG = "{http://www.w3.org/2000/svg}"
RECT = '<path id="r" d="M5,5 H55 V35 H5 Z" style="fill:#cc0000;stroke:none" inkstitch:fill_underlay="false"/>'
needs_engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")


def _run(proj, *a, ok=True):
    r = _cli("gradient", a[0], "--project", proj, *a[1:])
    if ok:
        assert r.exit_code == 0, r.output
        return json.loads(r.output)
    assert r.exit_code != 0
    return r.output


def _grads(svg):
    return list(etree.parse(str(svg)).getroot().iter(f"{SVG}linearGradient"))


# ---- pure logic ----

class TestParse:
    def test_colors(self):
        assert gr.parse_colors("#C00, #00c,none") == ["#c00", "#00c", "none"]
        for bad in ("#c00", "red,#00c", "none,none", ""):
            with pytest.raises(gr.GradientError):
                gr.parse_colors(bad)

    def test_offsets(self):
        assert gr.parse_offsets(None, 3) == [0, 0.5, 1]
        assert gr.parse_offsets("0,0.3,1", 3) == [0, 0.3, 1]
        for bad in ("0,1", "0,0.8,0.5", "0,0.5,2", "a,b,c"):
            with pytest.raises(gr.GradientError):
                gr.parse_offsets(bad, 3)


class TestSet:
    def test_writes_user_space_gradient_across_the_shape(self, tmp_path):
        proj, svg = _project(tmp_path, RECT)
        d = _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc")
        g = d["gradient"]
        assert g["units"] == "userSpaceOnUse" and not g["warnings"]
        assert (g["x1"], g["y1"], g["x2"], g["y2"]) == ("5", "20", "55", "20")
        assert [s["color"] for s in g["stops"]] == ["#cc0000", "#0000cc"]
        el = _el(svg, "r")
        # style would win the cascade over the attribute: fill must leave style
        assert "fill" not in (el.get("style") or "") and el.get("fill") == "url(#r_blend)"
        assert _attrs(svg, "r")["fill_method"] == "linear_gradient_fill"

    def test_angle_90_runs_top_to_bottom(self, tmp_path):
        proj, _ = _project(tmp_path, RECT)
        g = _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc", "--angle", "90")["gradient"]
        assert (g["x1"], g["y1"], g["x2"], g["y2"]) == ("30", "5", "30", "35")

    def test_angle_is_on_the_page_inside_a_rotated_group(self, tmp_path):
        proj, _ = _project(tmp_path, f'<g transform="rotate(30 30 20)">{RECT}</g>')
        g = _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc")["gradient"]
        assert g["page_angle_deg"] == pytest.approx(0, abs=0.01)
        assert float(g["y1"]) != pytest.approx(float(g["y2"]))   # rotated in local space

    def test_curved_shape_ends_on_its_outline_not_its_box(self, tmp_path):
        # off bounding-box corners the end stop lands outside a circle and
        # its colour never goes solid (measured before this fix)
        proj, _ = _project(tmp_path, '<circle id="c" cx="30" cy="30" r="25" fill="#f60"/>')
        g = _run(proj, "set", "--id", "c", "--colors", "#ff6600,#3366ff", "--angle", "60")["gradient"]
        for x, y in ((g["x1"], g["y1"]), (g["x2"], g["y2"])):
            assert ((float(x) - 30) ** 2 + (float(y) - 30) ** 2) ** 0.5 == pytest.approx(25, abs=0.05)

    def test_from_to_and_none_stop(self, tmp_path):
        proj, svg = _project(tmp_path, RECT)
        g = _run(proj, "set", "--id", "r", "--colors", "#cc0000,none,#0000cc",
                 "--from", "10,10", "--to", "50,30")["gradient"]
        assert (g["x1"], g["y1"], g["x2"], g["y2"]) == ("10", "10", "50", "30")
        assert [s["color"] for s in g["stops"]] == ["#cc0000", "none", "#0000cc"]
        stop = _grads(svg)[0].findall(f"{SVG}stop")[1]
        assert "stop-opacity:0" in stop.get("style")

    def test_reapply_replaces_and_keep_leaves_fill_method(self, tmp_path):
        proj, svg = _project(tmp_path, RECT)
        _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc")
        _cli("params", "unset", "--project", proj, "--id", "r", "--param", "fill_method")
        d = _run(proj, "set", "--id", "r", "--colors", "#00cc00,#0000cc", "--method", "keep")
        assert len(_grads(svg)) == 1
        assert d["fill_method"] == "tatami_fill" and "gradient blocks" in d["note"]

    def test_refuses_satin_and_undo_restores(self, tmp_path):
        sat = ('<path id="s" d="M5,5 L50,5 M5,9 L50,9" fill="none" stroke="#000" '
               'inkstitch:satin_column="True"/>')
        proj, svg = _project(tmp_path, RECT + sat)
        assert "satin" in _run(proj, "set", "--id", "s", "--colors", "#c00,#00c", ok=False)
        before = svg.read_bytes()
        _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc")
        r = _cli("session", "undo", "--project", proj)
        assert r.exit_code == 0, r.output
        assert _el(svg, "r").get("style") == etree.fromstring(
            before).find(f".//{SVG}path").get("style")
        assert not _grads(svg)


class TestInfoClear:
    def test_info_warns_on_bounding_box_units(self, tmp_path):
        body = ('<defs><linearGradient id="g" x1="0" x2="1"><stop offset="0" stop-color="#c00"/>'
                '<stop offset="1" stop-color="#00c"/></linearGradient></defs>'
                '<path id="r" d="M5,5 H55 V35 H5 Z" fill="url(#g)"/>')
        proj, _ = _project(tmp_path, body)
        d = _run(proj, "info", "--id", "r")
        assert d["gradient"]["units"] == "objectBoundingBox"
        assert "1 px" in d["gradient"]["warnings"][0]
        assert "first stop colour" in d["note"]

    def test_info_follows_href_for_stops(self, tmp_path):
        body = ('<defs><linearGradient id="s"><stop offset="0" style="stop-color:#c00"/>'
                '<stop offset="1" style="stop-color:#00c"/></linearGradient>'
                '<linearGradient id="g" xlink:href="#s" gradientUnits="userSpaceOnUse" '
                'x1="5" y1="0" x2="55" y2="0" xmlns:xlink="http://www.w3.org/1999/xlink"/></defs>'
                '<path id="r" d="M5,5 H55 V35 H5 Z" fill="url(#g)"/>')
        proj, _ = _project(tmp_path, body)
        assert [s["color"] for s in _run(proj, "info", "--id", "r")["gradient"]["stops"]] == ["#c00", "#00c"]

    def test_clear(self, tmp_path):
        proj, svg = _project(tmp_path, RECT)
        _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc")
        assert _run(proj, "clear", "--id", "r")["fill"] == "#cc0000"
        assert not _grads(svg) and "fill_method" not in _attrs(svg, "r")
        assert "no gradient" in _run(proj, "clear", "--id", "r", ok=False)


# ---- engine: differential proof ----

def _plan(svg_path, src=None):
    """[(colour, stitch count, centroid x mm, y mm)] per colour block, from a .vp3
    export (vp3 keeps real RGB). Jumps/trims excluded: centroid of needle drops."""
    import pyembroidery as pe

    from cli_anything_inkstitch.binary import run_extension_full
    path = svg_path
    if src is not None:
        path = tempfile.mktemp(suffix=".svg")
        with open(path, "w") as f:
            f.write(src)
    out, _ = run_extension_full(discover(), "output", str(path), args={"format": "vp3"},
                                capture_stdout=True)
    q = tempfile.mktemp(suffix=".vp3")
    with open(q, "wb") as f:
        f.write(out)
    res = []
    for blk, th in pe.read(q).get_as_colorblocks():
        st = [(x / 10, y / 10) for x, y, c in blk if c & pe.COMMAND_MASK == pe.STITCH]
        if st:
            res.append((th.hex_color(), len(st), sum(p[0] for p in st) / len(st),
                        sum(p[1] for p in st) / len(st)))
    return res


@needs_engine
class TestEngineReadsTheBlend:
    def test_control_flat_fill_centres_on_the_shape(self, tmp_path):
        # rule 4a: the centroid measure on a known answer (one colour, centred)
        _, svg = _project(tmp_path, RECT)
        (blk,) = _plan(svg)
        assert blk[0] == "#cc0000" and abs(blk[2]) < 1.0 and abs(blk[3]) < 1.0

    def test_blend_sews_both_colours_and_direction_flips_them(self, tmp_path):
        proj, svg = _project(tmp_path, RECT)
        _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc", "--angle", "0")
        a = {c: (n, x) for c, n, x, _ in _plan(svg)}
        _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc", "--angle", "180")
        b = {c: (n, x) for c, n, x, _ in _plan(svg)}
        assert set(a) == set(b) == {"#cc0000", "#0000cc"}
        assert a["#cc0000"][1] < -3 < 3 < a["#0000cc"][1]       # red left, blue right
        assert b["#cc0000"][1] > 3 > -3 > b["#0000cc"][1]       # flipped
        # a two-stop blend across the whole shape splits the rows about evenly
        assert a["#cc0000"][0] == pytest.approx(a["#0000cc"][0], rel=0.15)

    def test_bounding_box_units_are_not_honoured(self, tmp_path):
        # Why `set` always writes userSpaceOnUse: the same gradient in the SVG
        # default objectBoundingBox units is read as a 1 px line.
        body = ('<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="0">'
                '<stop offset="0" style="stop-color:#cc0000"/><stop offset="1" style="stop-color:#0000cc"/>'
                '</linearGradient></defs><path id="r" d="M5,5 H55 V35 H5 Z" fill="url(#g)" '
                'inkstitch:fill_method="linear_gradient_fill" inkstitch:fill_underlay="false"/>')
        proj, svg = _project(tmp_path, body)
        bbox = {c: n for c, n, *_ in _plan(svg)}
        # measured: the red band is under a row wide, all or nearly all rows go blue
        assert bbox["#0000cc"] > 2 * bbox.get("#cc0000", 0)
        _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc")
        ours = {c: n for c, n, *_ in _plan(svg)}
        assert ours["#cc0000"] == pytest.approx(ours["#0000cc"], rel=0.15)

    def test_angle_follows_the_page_in_a_rotated_group(self, tmp_path):
        proj, svg = _project(tmp_path, f'<g transform="rotate(30 30 20)">{RECT}</g>')
        _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc", "--angle", "0")
        p = {c: x for c, _, x, _ in _plan(svg)}
        assert p["#cc0000"] < -3 < 3 < p["#0000cc"]

    def test_underlay_is_first_colour_and_no_underlay_removes_it(self, tmp_path):
        proj, svg = _project(tmp_path, RECT.replace(' inkstitch:fill_underlay="false"', ""))
        d = _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc")
        assert "#cc0000" in d["warning"]
        on = {c: n for c, n, *_ in _plan(svg)}
        d = _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc", "--no-underlay")
        assert "warning" not in d
        off = {c: n for c, n, *_ in _plan(svg)}
        assert on["#0000cc"] == pytest.approx(off["#0000cc"], rel=0.02)   # blue untouched
        assert on["#cc0000"] > off["#cc0000"] + 200                       # red lost its underlay

    def test_tatami_sews_only_the_first_stop(self, tmp_path):
        proj, svg = _project(tmp_path, RECT)
        _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc", "--method", "keep")
        assert [c for c, *_ in _plan(svg)] == ["#cc0000"]


@needs_engine
class TestBlocks:
    def test_blocks_ramp_only_without_the_gradient_method(self, tmp_path):
        """gradient_blocks copies every inkstitch attr onto the blocks; with
        fill_method=linear_gradient_fill copied, each block is sewn evenly
        (that method never reads end_row_spacing). `gradient blocks` drops
        it first, so the rows thin out toward each block's far stop."""
        three = "#cc0000,#ffcc00,#0000cc"
        # through the CLI (blend method set, then dropped by `blocks`)
        proj, svg = _project(tmp_path, RECT)
        _run(proj, "set", "--id", "r", "--colors", three)
        d = _run(proj, "blocks", "--id", "r")
        assert d["fill_method_dropped"] == "linear_gradient_fill"
        ramp = {c: x for c, _, x, _ in _plan(svg)}
        # the engine directly on the same input with the method kept
        proj2, svg2 = _project(tmp_path, RECT, name="kept")
        _run(proj2, "set", "--id", "r", "--colors", three)
        from cli_anything_inkstitch.binary import run_extension_full
        out, _ = run_extension_full(discover(), "gradient_blocks", str(svg2),
                                    args={"end-row-spacing": 0.0}, ids=["r"], capture_stdout=True)
        even = {c: x for c, _, x, _ in _plan(None, src=out.decode())}
        assert set(ramp) == set(even) == {"#cc0000", "#ffcc00", "#0000cc"}
        # blue covers the right half (x 0..25 mm about the centre): evenly sewn its
        # centroid sits mid-block; ramped it leans to the right edge, where blue is solid
        assert even["#0000cc"] == pytest.approx(12.5, abs=0.6)
        assert ramp["#0000cc"] > even["#0000cc"] + 1.0
        assert ramp["#cc0000"] < even["#cc0000"] - 0.5


# ---- P8-3a: underlay params reachable through `params set`, bootstrap too ----

@pytest.fixture
def bootstrap_only(monkeypatch):
    """Run `params set` on the packaged bootstrap schema, as an install with no
    engine source does (the case P8-3a found refusing fill_underlay)."""
    import cli_anything_inkstitch.commands.params as params_mod
    from cli_anything_inkstitch.schema.bootstrap import bootstrap_schema
    monkeypatch.setattr(params_mod, "load_schema", lambda *a, **k: bootstrap_schema())


def test_bootstrap_accepts_underlay_params_on_a_gradient_fill(tmp_path, bootstrap_only):
    proj, svg = _project(tmp_path, RECT)
    r = _cli("params", "set", "--project", proj, "--id", "r",
             "--stitch-type", "linear_gradient_fill", "--fill_underlay=true",
             "--fill_underlay_row_spacing_mm=1.0")
    assert r.exit_code == 0, r.output
    a = _attrs(svg, "r")
    assert a["fill_underlay"] == "True" and a["fill_underlay_row_spacing_mm"] == "1"


@needs_engine
def test_underlay_set_through_params_reaches_the_engine(tmp_path, bootstrap_only):
    """Differential (rule 3): the same blend with fill_underlay set true vs
    false by `params set`; the underlay sews in the first stop colour."""
    proj, svg = _project(tmp_path, RECT)
    _run(proj, "set", "--id", "r", "--colors", "#cc0000,#0000cc", "--no-underlay")

    def plan_with(v):
        r = _cli("params", "set", "--project", proj, "--id", "r", f"--fill_underlay={v}")
        assert r.exit_code == 0, r.output
        return {c: n for c, n, *_ in _plan(svg)}
    off, on = plan_with("false"), plan_with("true")
    assert on["#0000cc"] == pytest.approx(off["#0000cc"], rel=0.02)
    assert on["#cc0000"] > off["#cc0000"] + 200
