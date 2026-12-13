"""P9-2a: the engine's messages are read in English whatever the user's locale.

The engine translates troubleshoot problem names (`lib/i18n.py get_languages`
reads LANGUAGE, LC_ALL, LC_MESSAGES, LANG in that order;
`lib/elements/fill_stitch.py SmallFillWarning.name = _("Small Fill")`), and
`commands/validate.py AUTO_FIX_NAMES` matches English names. On a German
machine `validate fix` sorted every auto-fixable issue as manual, silently.
`binary.run_extension_full` now pins LANGUAGE=en_US for engine children.

Differential (CLAUDE.md rule 3): the raw binary under LANGUAGE=de_DE:de
names the control's issue in German (the control proves the locale matters),
and the same run through our wrapper names it "Small Fill".
"""

from __future__ import annotations

import os
import subprocess

import pytest

from cli_anything_inkstitch.binary import discover, run_extension_full
from cli_anything_inkstitch.commands.validate import AUTO_FIX_NAMES
from cli_anything_inkstitch.svg.validation import parse_validation_layer

# one 2 px fill (under the engine's Small Fill area) and one ordinary fill
CONTROL = ('<svg xmlns="http://www.w3.org/2000/svg" '
           'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
           'width="100mm" height="100mm" viewBox="0 0 377.95 377.95"><metadata/>'
           '<g inkscape:groupmode="layer" id="l1">'
           '<path id="tiny" d="M 10,10 h 2 v 2 h -2 z" style="fill:#ff0000"/>'
           '<path id="big" d="M 50,50 h 100 v 100 h -100 z" style="fill:#0000ff"/>'
           '</g></svg>')


def test_child_env_pins_english(monkeypatch):
    from cli_anything_inkstitch import binary
    monkeypatch.setenv("LANGUAGE", "de_DE:de")
    monkeypatch.setenv("LC_ALL", "de_DE.UTF-8")
    env = binary.engine_env()
    assert env["LANGUAGE"] == "en_US"
    assert env["INKSTITCH_OFFLINE_SCRIPT"] == "true"


def _names(svg_bytes: bytes) -> list[str]:
    return [i["name"] for i in parse_validation_layer(svg_bytes)["issues"]]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_troubleshoot_names_are_english_under_a_german_locale(tmp_path, monkeypatch):
    svg = tmp_path / "control.svg"
    svg.write_text(CONTROL)
    binary = discover()

    # control: the engine itself, German locale -> German name
    raw = subprocess.run(
        [binary, "--extension=troubleshoot", str(svg)], capture_output=True,
        stdin=subprocess.DEVNULL, timeout=300,
        env={**os.environ, "LANGUAGE": "de_DE:de", "INKSTITCH_OFFLINE_SCRIPT": "true"})
    german = _names(raw.stdout)
    assert german and "Small Fill" not in german, german

    # through our wrapper with the same user locale -> English, auto-fixable
    monkeypatch.setenv("LANGUAGE", "de_DE:de")
    out, _err = run_extension_full(binary, "troubleshoot", str(svg), capture_stdout=True)
    names = _names(out)
    assert "Small Fill" in names and "Small Fill" in AUTO_FIX_NAMES
    assert len(names) == len(german)
