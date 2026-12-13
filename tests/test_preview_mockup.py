"""P7-7: `preview realistic` and `preview cap-mockup`.

Unit tests pin the pure pieces against controls with known answers (matting a
synthetic composite, the cap projection's arc-length wrap measured on a solid
rectangle). Engine-backed tests are differential: the page colour we write
must change the engine's background and nothing else, and the mockup must
change when the rendered elements change.
"""

from __future__ import annotations

import io
import json
import math
import shutil

import pytest
from click.testing import CliRunner
from lxml import etree

np = pytest.importorskip("numpy")
from PIL import Image  # noqa: E402

from cli_anything_inkstitch.binary import discover  # noqa: E402
from cli_anything_inkstitch.cli import root  # noqa: E402
from cli_anything_inkstitch.embroidery import mockup  # noqa: E402

SODI = mockup.SODIPODI_NS


def _png(img) -> bytes:
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


class TestPageColor:
    def test_adds_namedview_when_missing(self):
        out = mockup.set_pagecolor(b'<svg xmlns="http://www.w3.org/2000/svg"/>', "#00ff00")
        nv = etree.fromstring(out).find(f"{{{SODI}}}namedview")
        assert nv is not None and nv.get("pagecolor") == "#00FF00"

    def test_replaces_existing_pagecolor_only(self):
        src = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:sodipodi="{SODI}">'
               '<sodipodi:namedview id="nv" pagecolor="#ffffff" bordercolor="#666"/></svg>')
        root_ = etree.fromstring(mockup.set_pagecolor(src.encode(), "123456"))
        nvs = root_.findall(f"{{{SODI}}}namedview")
        assert len(nvs) == 1
        assert nvs[0].get("pagecolor") == "#123456" and nvs[0].get("bordercolor") == "#666"

    @pytest.mark.parametrize("bad", ["red", "#12345", "#GGGGGG", ""])
    def test_rejects_non_hex(self, bad):
        with pytest.raises(mockup.MockupError):
            mockup.norm_color(bad)

    def test_check_png_rejects_empty_engine_output(self):
        with pytest.raises(mockup.MockupError):
            mockup.check_png(b"", "")
        with pytest.raises(mockup.MockupError):
            mockup.check_png(b"<svg/>", "some engine message")


class TestMatte:
    def test_recovers_alpha_and_colour_of_a_known_composite(self):
        """Control: composite a known RGBA over black and over white, then
        matte; we must get the original back (to rounding)."""
        rng = np.random.default_rng(7)
        rgb = rng.integers(0, 256, (20, 30, 3)).astype(np.float64)
        a = rng.random((20, 30))
        a[0, :] = 0.0
        a[1, :] = 1.0
        on_k = (rgb * a[..., None]).round().astype(np.uint8)
        on_w = (rgb * a[..., None] + 255 * (1 - a[..., None])).round().astype(np.uint8)
        m = np.asarray(mockup.matte(_png(Image.fromarray(on_k)), _png(Image.fromarray(on_w))))
        assert np.abs(m[..., 3] / 255.0 - a).max() < 0.01
        solid = a > 0.5
        assert np.abs(m[..., :3][solid].astype(float) - rgb[solid]).max() <= 3
        assert (m[0, :, 3] == 0).all()


def _red_rect(w_mm, h_mm, dpi):
    px = lambda mm: int(round(mm * dpi / 25.4))  # noqa: E731
    return Image.new("RGBA", (px(w_mm), px(h_mm)), (255, 0, 0, 255))


def _red_extent(img, px_per_mm):
    a = np.asarray(img.convert("RGB")).astype(int)
    red = (a[..., 0] > 120) & (a[..., 1] < 60) & (a[..., 2] < 60)
    ys, xs = np.nonzero(red)
    return ((xs.max() - xs.min() + 1) / px_per_mm, (ys.max() - ys.min() + 1) / px_per_mm,
            ys.max(), ys.min())


class TestCapProjection:
    def test_forward_inverse_round_trip(self):
        p = mockup.CapProjection(mockup.CAP_MODELS["structured"], 12)
        s = np.array([-40.0, 0.0, 25.0, 50.0])
        t = np.array([5.0, 20.0, 45.0, 70.0])
        x, y = p.forward(s, t)
        s2, t2, _h, _a, on = p.inverse(x, y)
        assert on.all()
        assert np.allclose(s2, s, atol=0.05) and np.allclose(t2, t, atol=0.05)

    def test_width_wraps_by_arc_length(self):
        """A 60 mm strip on a 92 mm crown radius spans 2R sin(30/R) on screen
        (58.95 mm), not 60."""
        p = mockup.CapProjection(mockup.CAP_MODELS["structured"], 0)
        x0, _ = p.forward(-30.0, 10.0)
        x1, _ = p.forward(30.0, 10.0)
        R = mockup.CAP_MODELS["structured"].radius_mm
        assert float(x1 - x0) == pytest.approx(2 * R * math.sin(30 / R), abs=1e-6)

    def test_mockup_measured_on_a_known_rectangle(self):
        """Measure the composed image itself: a solid 60 x 20 mm red block,
        seen straight on, must come out 58.95 mm wide and 20 mm tall (it sits
        on the upright part of the crown)."""
        ppm = 4.0
        img, info = mockup.render_cap_mockup(_red_rect(60, 20, 254), 254, cap_color="#808080",
                                             px_per_mm=ppm, elevation_deg=0.0)
        w, h, _, _ = _red_extent(img, ppm)
        R = mockup.CAP_MODELS["structured"].radius_mm
        assert w == pytest.approx(2 * R * math.sin(30 / R), abs=0.6)
        assert h == pytest.approx(20.0, abs=0.6)
        assert info["design_mm"] == [60.0, 20.0]

    @pytest.mark.slow
    def test_bill_gap_moves_the_design_up_by_the_difference(self):
        ppm = 4.0
        bottoms = {}
        for gap in (10.0, 20.0):
            img, _ = mockup.render_cap_mockup(_red_rect(30, 10, 254), 254, cap_color="#808080",
                                              px_per_mm=ppm, elevation_deg=0.0, bill_gap_mm=gap)
            bottoms[gap] = _red_extent(img, ppm)[2]
        assert (bottoms[10.0] - bottoms[20.0]) / ppm == pytest.approx(10.0, abs=0.6)

    def test_tall_design_is_foreshortened_over_the_crown(self):
        """Above the upright front the crown rounds back, so a 70 mm tall
        design shows shorter than 70 mm even straight on."""
        img, _ = mockup.render_cap_mockup(_red_rect(30, 70, 254), 254, cap_color="#808080",
                                          px_per_mm=4.0, elevation_deg=0.0)
        assert _red_extent(img, 4.0)[1] < 68.0

    def test_unknown_style(self):
        with pytest.raises(mockup.MockupError):
            mockup.render_cap_mockup(_red_rect(10, 10, 100), 100, style="fedora")


# ---------------------------------------------------------------- engine

TWO = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"
 width="40mm" height="20mm" viewBox="0 0 151.18110 75.590551">
 <path id="sq" d="M10,10 H60 V60 H10 Z" fill="#cc0000" inkstitch:fill_method="tatami_fill"/>
 <path id="sq2" d="M90,10 H140 V60 H90 Z" fill="#0000cc" inkstitch:fill_method="tatami_fill"/>
</svg>"""

needs_engine = pytest.mark.skipif(
    discover() is None or shutil.which("inkscape") is None,
    reason="the realistic render needs the Ink/Stitch binary and Inkscape on PATH")


def _project(tmp_path, svg=TWO):
    s, p = tmp_path / "d.svg", tmp_path / "d.json"
    s.write_text(svg)
    r = CliRunner().invoke(root, ["document", "open", "--project", str(p), "--svg", str(s)],
                           catch_exceptions=False)
    assert r.exit_code == 0, r.output
    return str(p)


def _run(*args):
    r = CliRunner().invoke(root, ["--json", *args], catch_exceptions=False)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


@needs_engine
class TestRealisticEngine:
    def test_fabric_colour_changes_only_the_background(self, tmp_path):
        """Differential: the engine reads pagecolor (get_pagecolor) as the
        export background. Corners take the colour; thread pixels do not move."""
        proj = _project(tmp_path)
        imgs = {}
        for c in ("#000000", "#FFFFFF"):
            out = tmp_path / f"r{c[1:]}.png"
            p = _run("preview", "realistic", "--project", proj, "--out", str(out),
                     "--dpi", "100", "--fabric-color", c)
            assert p["fabric_color"] == c
            imgs[c] = np.asarray(Image.open(out).convert("RGB")).astype(int)
        k, w = imgs["#000000"], imgs["#FFFFFF"]
        assert k.shape == w.shape
        # the gap between the two squares is bare fabric
        mid = (k.shape[0] // 2, k.shape[1] // 2)
        assert tuple(k[mid]) == (0, 0, 0) and tuple(w[mid]) == (255, 255, 255)
        same = (np.abs(k - w).max(axis=2) == 0)
        # most of the design is opaque thread, identical on both backgrounds
        assert same.mean() > 0.4
        # and the background really differs where there is no thread
        assert (~same).mean() > 0.05

    def test_id_selection_reaches_the_engine(self, tmp_path):
        proj = _project(tmp_path)
        both = _run("preview", "realistic", "--project", proj, "--out",
                    str(tmp_path / "b.png"), "--dpi", "100")
        one = _run("preview", "realistic", "--project", proj, "--out",
                   str(tmp_path / "o.png"), "--dpi", "100", "--id", "sq")
        assert one["design_mm"][0] < both["design_mm"][0] * 0.6
        # the render covers the stitched square: 50 px units = 13.2 mm
        assert one["design_mm"][0] == pytest.approx(13.2, abs=1.0)

    def test_empty_design_is_an_error_not_a_silent_png(self, tmp_path):
        proj = _project(tmp_path, '<svg xmlns="http://www.w3.org/2000/svg" width="10mm" '
                                  'height="10mm" viewBox="0 0 10 10"/>')
        r = CliRunner().invoke(root, ["--json", "preview", "realistic", "--project", proj,
                                      "--out", str(tmp_path / "e.png")])
        assert r.exit_code != 0
        assert not (tmp_path / "e.png").exists()


@needs_engine
class TestCapMockupEngine:
    def test_mockup_matches_the_rendered_elements(self, tmp_path):
        """Differential: the two squares are red and blue; rendering only the
        red one must remove all blue thread from the cap."""
        proj = _project(tmp_path)
        _run("document", "set-context", "--project", proj, "--cap-style", "structured",
             "--cap-frame", "standard")
        p_both = _run("preview", "cap-mockup", "--project", proj, "--out",
                      str(tmp_path / "both.png"), "--cap-color", "#C8C8C8", "--dpi", "150")
        p_red = _run("preview", "cap-mockup", "--project", proj, "--out",
                     str(tmp_path / "red.png"), "--cap-color", "#C8C8C8", "--dpi", "150",
                     "--id", "sq")

        def blue_px(path):
            a = np.asarray(Image.open(path).convert("RGB")).astype(int)
            return int(((a[..., 2] > a[..., 0] + 60) & (a[..., 2] > a[..., 1] + 60)).sum())

        assert blue_px(tmp_path / "both.png") > 500
        assert blue_px(tmp_path / "red.png") == 0
        assert p_both["limit_box_mm"] == [114.3, 53.3]
        assert p_red["design_mm"][0] < p_both["design_mm"][0]
        assert p_both["findings"] == []

    def test_matte_of_real_renders_is_clean(self, tmp_path):
        """The gap between the squares is background (alpha 0); the middle
        of a tatami square is opaque thread."""
        from cli_anything_inkstitch.commands.preview import _engine_realistic_png
        from cli_anything_inkstitch.project import ProjectFile
        proj = ProjectFile.load(_project(tmp_path))

        class _Ctx:
            obj = {}
        k = _engine_realistic_png(_Ctx, proj, [], 100, "#000000")
        w = _engine_realistic_png(_Ctx, proj, [], 100, "#FFFFFF")
        m = np.asarray(mockup.matte(k, w))
        hgt, wid = m.shape[:2]
        red = m[hgt // 2, wid // 6]                 # inside the red square
        assert red[3] > 240 and red[0] > 120        # opaque red thread, not the black page
        assert m[hgt // 2, wid // 2, 3] < 20        # the gap

    def test_oversize_design_is_reported(self, tmp_path):
        proj = _project(tmp_path)
        _run("document", "set-context", "--project", proj, "--cap-style", "structured",
             "--cap-frame", "standard", "--set", "cap_max_width_mm=20")
        p = _run("preview", "cap-mockup", "--project", proj, "--out",
                 str(tmp_path / "m.png"), "--dpi", "100")
        assert [f["check"] for f in p["findings"]] == ["cap_width"]
