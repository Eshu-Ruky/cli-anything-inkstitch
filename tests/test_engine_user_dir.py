"""Two engines started together on a fresh machine must not collide.

lib/utils/paths.py get_user_dir creates its folder without exist_ok, so the
loser of the race died with FileExistsError and wrote no stitch plan.
"""
import sys

import pytest

from cli_anything_inkstitch import binary

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
       'width="100" height="100" viewBox="0 0 100 100"><metadata><inkstitch:inkstitch_svg_version>3'
       '</inkstitch:inkstitch_svg_version></metadata>'
       '<path id="a" style="fill:#000" d="M10 10H60V60H10Z"/></svg>')

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="XDG_CONFIG_HOME is the Linux path")


def test_the_folder_is_there_before_the_engine_starts(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "fresh"))
    binary.engine_env()
    binary.engine_env()  # already there: no error
    assert (tmp_path / "fresh" / "inkstitch").is_dir()


def test_an_unusable_config_home_does_not_stop_the_cli(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(blocker))
    assert binary.engine_env()["LANGUAGE"] == "en_US"


@pytest.mark.skipif(binary.discover() is None, reason="needs the Ink/Stitch binary")
def test_it_is_the_folder_the_engine_uses(tmp_path, monkeypatch):
    """The path is ours, so prove the engine asks for the same one."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "fresh"))
    svg = tmp_path / "d.svg"
    svg.write_text(SVG)
    out = binary.run_extension(binary.discover(), "stitch_plan_preview", str(svg), capture_stdout=True)
    assert out
    assert (tmp_path / "fresh" / "inkstitch" / "cache" / "stitch_plan").is_dir()
