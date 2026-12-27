"""AU-2: an export says when its stitches are too long."""

from __future__ import annotations

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.cli import root as cli
from test_cascade import _open, _run, needs_binary


def _satin(width_mm):
    w = width_mm * 96 / 25.4
    return (f'<path id="s" d="M20,20 V120 M{20 + w},20 V120" style="fill:none;stroke:#ff0000" '
            'inkstitch:satin_column="True"/>')


@needs_binary
class TestExportLongStitches:
    @pytest.mark.parametrize("fmt", ["dst", "pes", "jef"])
    def test_wide_satin(self, tmp_path, fmt):
        _svg_path, proj = _open(tmp_path, _satin(14))
        got = _run("export", "file", "--project", proj, "--format", fmt, "--out",
                   str(tmp_path / f"o.{fmt}"), "--no-engine-check")["long_stitches"]
        # the format stores these split; on the fabric they are 14 mm
        assert got["count"] == got["over_max"] > 50
        assert 13.9 < got["longest_mm"] < 14.7

    def test_narrow_satin_is_the_control(self, tmp_path):
        _svg_path, proj = _open(tmp_path, _satin(4))
        got = _run("export", "file", "--project", proj, "--format", "dst", "--out",
                   str(tmp_path / "o.dst"), "--no-engine-check")["long_stitches"]
        assert got["count"] == got["over_max"] == 0

    def test_zip_and_the_line_people_see(self, tmp_path):
        _svg_path, proj = _open(tmp_path, _satin(14))
        r = CliRunner().invoke(cli, ["export", "zip", "--project", proj, "--formats", "dst,pes",
                                     "--out", str(tmp_path / "o.zip"), "--no-engine-check"])
        assert r.exit_code == 0, r.output
        assert "longer than 8 mm" in r.stderr
