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
