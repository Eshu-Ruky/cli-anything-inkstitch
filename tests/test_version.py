"""P9-3e: one version. `--version` said 0.1.0 while pyproject said 0.1.3;
pyproject now reads the version from the package ([tool.hatch.version])."""

from pathlib import Path

from click.testing import CliRunner

from cli_anything_inkstitch import __version__
from cli_anything_inkstitch.cli import root

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def test_pyproject_has_no_second_version():
    text = PYPROJECT.read_text(encoding="utf-8")
    assert 'dynamic = ["version"]' in text
    assert 'path = "src/cli_anything_inkstitch/__init__.py"' in text
    assert "\nversion = " not in text


def test_version_flag_prints_the_package_version():
    r = CliRunner().invoke(root, ["--version"])
    assert r.exit_code == 0 and __version__ in r.output
