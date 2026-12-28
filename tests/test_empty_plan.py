"""P1-19: an empty engine plan raises the engine's own message, not lxml's
"Document is empty" (the one captured failure of the flaky test)."""

from __future__ import annotations

import pytest

from cli_anything_inkstitch.artifact import design_model as dm
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.engine_output import EngineOutputError


def test_empty_output_raises_with_stderr(monkeypatch):
    import cli_anything_inkstitch.binary as b
    monkeypatch.setattr(b, "run_extension_full",
                        lambda *a, **k: (b"", "Something went wrong in the engine\n"))
    with pytest.raises(EngineOutputError) as e:
        dm._render_plan("inkstitch", "x.svg", None)
    assert "wrote no SVG" in str(e.value)
    assert "Something went wrong" in e.value.stderr


def test_a_crash_names_the_exception():
    """The engine puts ~400 characters of bug-report help before the traceback."""
    from cli_anything_inkstitch.engine_output import engine_message
    err = ("Ink/Stitch experienced an unexpected error. This means it is a bug in Ink/Stitch.\n\n" + "help " * 100
           + '\nTraceback (most recent call last):\n  File "lib/elements/element.py", line 825, in handle\n    yield\n'
           '  File "lib/x.py", line 7, in f\nsqlite3.OperationalError: database is locked\n')
    assert engine_message(err) == ('Ink/Stitch crashed: sqlite3.OperationalError: database is locked '
                                   '(File "lib/x.py", line 7, in f)')
    assert engine_message("There is nothing to stitch.\n") == "There is nothing to stitch."


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_nothing_to_stitch_names_the_engine_reason(tmp_path):
    svg = tmp_path / "e.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10mm" height="10mm" '
                   'viewBox="0 0 10 10"><metadata><inkstitch_svg_version>4</inkstitch_svg_version>'
                   '</metadata><rect id="r" x="1" y="1" width="2" height="2" fill="none" '
                   'stroke="none"/></svg>')
    with pytest.raises(EngineOutputError) as e:
        dm._render_plan(discover(), str(svg), None)
    assert "no objects" in e.value.stderr
