"""AU-4: turned photos, files that are not what they should be, and failures nobody foresaw."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.cli import root as cli
from test_cascade import _open

RED = '<path id="s" d="M20,20 H50 V50 H20 Z" fill="#ff0000"/>'


class TestPicturesAndFonts:
    def test_a_turned_photo_comes_in_upright(self, tmp_path):
        from PIL import Image

        from cli_anything_inkstitch.trace.image_import import load_flat
        img = Image.new("RGB", (40, 20), "white")
        img.paste((255, 0, 0), (0, 0, 10, 20))          # red at the sensor's left
        exif = Image.Exif()
        exif[0x0112] = 6                                # "rotate 90 clockwise to view"
        img.save(tmp_path / "p.png", exif=exif)
        flat, _clear = load_flat(tmp_path / "p.png")
        assert flat.size == (20, 40)
        assert flat.getpixel((10, 2)) == (255, 0, 0)    # now at the top
        assert flat.getpixel((10, 30)) == (255, 255, 255)

    @pytest.mark.parametrize("args", [
        ["document", "import-image", "--image", "{bad}", "--svg-out", "{out}", "--width-mm", "50"],
        ["photo", "stitch", "--image", "{bad}", "--svg-out", "{out}", "--width-mm", "50"],
        ["photo", "engrave", "--image", "{bad}", "--svg-out", "{out}", "--width-mm", "50"],
        ["tools", "digitize-lineart", "--image", "{bad}", "--width-mm", "50"],
        ["tools", "text-to-satin", "--font", "{bad}", "--text", "A", "--height-mm", "10"],
    ], ids=lambda a: a[1])
    def test_a_wrong_file_is_a_plain_error(self, tmp_path, args):
        bad = tmp_path / "notes.txt"
        bad.write_text("not a picture, not a font")
        _svg_path, proj = _open(tmp_path, RED)
        fill = {"bad": str(bad), "out": str(tmp_path / "new.svg")}
        project = proj if args[0] == "tools" else str(tmp_path / "new.json")
        r = CliRunner().invoke(cli, ["--json", *args[:2], "--project", project,
                                     *[a.format(**fill) for a in args[2:]]])
        assert r.exit_code == 1, r.output
        error = json.loads(r.stdout)["error"]
        assert error["type"] == "UserError" and "notes.txt" in error["message"]

    def test_an_unforeseen_failure_still_speaks_json(self, tmp_path, monkeypatch):
        from cli_anything_inkstitch.commands import document
        monkeypatch.setattr(document, "open_project",
                            lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
        r = CliRunner().invoke(cli, ["--json", "document", "list-thread-colors"])
        assert r.exit_code == 1
        assert json.loads(r.stdout)["error"] == {"type": "InternalError",
                                                 "message": "RuntimeError: boom"}
        assert "Traceback" in r.stderr


class TestClearEdge:
    """A white page cropped a pixel or two past the paper: the page is still
    the background, and was sewn white."""

    def _page(self, path, page=(255, 255, 255), edge=2):
        from PIL import Image, ImageDraw
        im = Image.new("RGBA", (300, 200), (255, 255, 255, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([edge, edge, 299 - edge, 199 - edge], fill=page + (255,))
        d.ellipse([80, 40, 200, 160], fill=(200, 20, 20, 255))
        im.save(path)
        return path

    def _colors(self, png, **kw):
        from cli_anything_inkstitch.trace.image_import import import_image
        return [lay.hex for lay in import_image(png, width_mm=60, **kw)[2].layers]

    @pytest.mark.parametrize("page", [(255, 255, 255), (250, 248, 245)])
    def test_white_page_is_the_background(self, tmp_path, page):
        assert self._colors(self._page(tmp_path / "a.png", page)) == ["#c81414"]

    def test_dark_patch_keeps_its_fill(self, tmp_path):
        assert self._colors(self._page(tmp_path / "a.png", (10, 20, 60))) == ["#0a143c", "#c81414"]

    def test_wide_clear_margin_is_the_background(self, tmp_path):
        png = self._page(tmp_path / "a.png", edge=12)
        assert self._colors(png) == ["#ffffff", "#c81414"]

    def test_background_none_still_sews_the_page(self, tmp_path):
        png = self._page(tmp_path / "a.png")
        assert self._colors(png, background="none") == ["#ffffff", "#c81414"]

    def test_named_background_on_a_see_through_picture(self, tmp_path):
        # crashed: the clear pixels came out as a layer with no colour
        png = self._page(tmp_path / "a.png", edge=12)
        assert self._colors(png, background="#ffffff") == ["#c81414"]

    def test_artwork_check_and_engrave_read_it_the_same(self, tmp_path):
        from cli_anything_inkstitch.embroidery.artwork_check import load_art
        from cli_anything_inkstitch.trace.engrave import subject_mask
        png = self._page(tmp_path / "a.png")
        art = load_art(str(png))
        assert art.background == (255, 255, 255)
        assert 0.15 < art.mask.mean() < 0.22        # the disc: 0.19 of the picture
        mask, how = subject_mask(png, (120, 80), work_mm=0.5)
        assert how == "surround"
        assert 0.15 < mask.mean() < 0.22


class TestFastFilters:
    """AU-4a: the quick versions give the very same pixels as the slow ones."""

    @pytest.mark.parametrize("size", [3, 5, 7, 19])
    def test_grow_and_shrink_match_pil(self, size):
        import numpy as np
        from PIL import Image, ImageFilter

        from cli_anything_inkstitch.trace.raster import grow, shrink
        mask = np.random.default_rng(size).random((60, 90)) > 0.5
        im = Image.fromarray(mask.astype(np.uint8) * 255)
        assert (grow(mask, size) == (np.asarray(im.filter(ImageFilter.MaxFilter(size))) > 0)).all()
        assert (shrink(mask, size) == (np.asarray(im.filter(ImageFilter.MinFilter(size))) > 0)).all()

    def test_unique_rgb_matches_numpy(self):
        import numpy as np

        from cli_anything_inkstitch.trace.raster import unique_rgb
        px = np.random.default_rng(0).integers(0, 256, (5000, 3), dtype=np.uint8)
        px[1000:3000] = px[0]
        want = np.unique(px, axis=0, return_inverse=True, return_counts=True)
        for got, ref in zip(unique_rgb(px), want):
            assert (got == ref.reshape(got.shape)).all()
