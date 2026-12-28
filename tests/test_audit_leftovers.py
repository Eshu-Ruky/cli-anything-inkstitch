"""AU-7, AU-8, AU-9: warnings that say nothing, formats nobody can write, and
apostrophes in ids."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.svg.document import rename_quoted_ids
from cli_anything_inkstitch.svg.validation import mark_harmless

needs_engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
       'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
       'xmlns:inkstitch="http://inkstitch.org/namespace" width="60mm" height="40mm" '
       'viewBox="0 0 226.77 151.18">{}</svg>')
SATIN = ('<path id="{}" d="{}" style="fill:none;stroke:#000;stroke-width:1" '
         'inkstitch:satin_column="True"/>')
RAIL_A = "M20,20 L60,18 L100,22 L140,20"
LADDER = f"{RAIL_A} M20,32 L60,30 L100,34 L140,32"
# as many nodes, but the second rail's sit further along: the zigzag leans
LEANING = f"{RAIL_A} M20,32 L95,33 L130,33 L140,32"
UNEVEN = f"{RAIL_A} M20,32 L60,30 L140,32"
RUNGS = " M60,16 L60,32 M100,20 L100,36"


def _cli(*args, code=0):
    r = CliRunner().invoke(root, ["--json", *args])
    assert r.exit_code == code, r.output
    return json.loads(r.stdout)


def _project(tmp_path, body, name="d"):
    svg, proj = tmp_path / f"{name}.svg", str(tmp_path / f"{name}.json")
    svg.write_text(SVG.format(body), encoding="utf-8")
    return svg, proj, _cli("document", "open", "--project", proj, "--svg", str(svg))


class TestHarmlessWarnings:
    def _mark(self, d, name="Satin has no rungs"):
        pytest.importorskip("shapely")
        issues = [{"name": name, "id": "s"}]
        n = mark_harmless(etree.fromstring(SVG.format(SATIN.format("s", d))), issues)
        assert n == ("harmless" in issues[0])
        return bool(n)

    def test_matching_nodes_are_harmless(self):
        assert self._mark(LADDER)
        assert self._mark(LADDER, "Unequal number of points")   # said of curved rails too

    def test_second_rail_drawn_backwards_is_harmless(self):
        assert self._mark(f"{RAIL_A} M140,32 L100,34 L60,30 L20,32")

    @pytest.mark.parametrize("d", [LEANING, UNEVEN])
    def test_a_satin_that_can_twist_keeps_its_warning(self, d):
        assert not self._mark(d)

    def test_other_warnings_are_never_touched(self):
        assert not self._mark(LADDER, "Satin has exactly two rungs")

    @needs_engine
    def test_export_says_which_ones_matter(self, tmp_path):
        body = SATIN.format("good", LADDER) + SATIN.format("bad", LEANING).replace(
            "<path", '<path transform="translate(0,60)"')
        _svg, proj, _ = _project(tmp_path, body)
        args = ["export", "file", "--project", proj, "--format", "dst",
                "--out", str(tmp_path / "x.dst")]
        check = _cli(*args)["engine_check"]
        flagged = {i["id"]: i.get("harmless", False) for i in check["issues"]}
        assert flagged == {"good": True, "bad": False}
        assert (check["warnings"], check["harmless"]) == (2, 1)
        assert "1 warning(s)" in CliRunner().invoke(root, args).stderr
        assert _cli("validate", "run", "--project", proj)["counts"]["harmless"] == 1

    @needs_engine
    def test_drawing_the_rungs_in_changes_nothing_only_when_harmless(self, tmp_path):
        """What `harmless` claims, asked of the engine."""
        def sewn(name, d):
            _svg, proj, _ = _project(tmp_path, SATIN.format("s", d), name)
            out = tmp_path / f"{name}.dst"
            _cli("export", "file", "--project", proj, "--format", "dst", "--out", str(out),
                 "--no-engine-check")
            return out.read_bytes()[512:]       # after the header, which holds the name
        assert sewn("plain", LADDER) == sewn("drawn", LADDER + RUNGS)
        assert sewn("leaning", LEANING) != sewn("leaning_drawn", LEANING + RUNGS)


class TestFormats:
    def test_only_writable_formats_are_listed(self):
        rows = _cli("export", "formats")["formats"]
        assert all(r["writer"] for r in rows)
        names = {r["extension"] for r in rows}
        assert {"dst", "pes", "jef", "vp3", "exp"} <= names
        assert not {"hus", "sew", "shv"} & names

    @pytest.mark.parametrize("args", [("file", "--format", "hus"),
                                      ("zip", "--formats", "dst,hus")])
    def test_an_unwritable_format_is_refused_by_name(self, tmp_path, args):
        _svg, proj, _ = _project(tmp_path, "")
        err = _cli("export", args[0], "--project", proj, *args[1:],
                   "--out", str(tmp_path / "x"), code=1)["error"]
        assert err["type"] == "UserError"
        assert "cannot write hus" in err["message"] and "dst" in err["message"]

    @needs_engine
    def test_capitals_still_work(self, tmp_path):
        _svg, proj, _ = _project(tmp_path, SATIN.format("s", LADDER))
        for cmd, opt in (("file", "--format"), ("zip", "--formats")):
            _cli("export", cmd, "--project", proj, opt, "DST", "--out", str(tmp_path / cmd))

    @needs_engine
    def test_the_engine_writes_every_format_listed(self, tmp_path):
        from concurrent.futures import ThreadPoolExecutor

        from cli_anything_inkstitch.binary import run_extension
        svg, _proj, _ = _project(tmp_path, SATIN.format("s", LADDER))
        names = [r["extension"] for r in _cli("export", "formats")["formats"]]
        with ThreadPoolExecutor(4) as pool:
            sizes = list(pool.map(lambda f: len(run_extension(
                discover(), "output", str(svg), args={"format": f}, capture_stdout=True)), names))
        assert all(sizes), dict(zip(names, sizes))


class TestQuotedIds:
    BODY = ("<style>#it\\'s{fill:#0000ff}</style>"
            '<path id="it\'s" d="M20,20 H50 V50 H20 Z"/>'
            '<path id="it\'s2" d="M60,20 H90 V50 H60 Z" style="clip-path:url(#it\'s)"/>'
            '<path id="it_s" d="M100,20 H130 V50 H100 Z" style="fill:#ff0000"/>'
            '<use id="u" xlink:href="#it\'s" y="60"/>'
            '<path id="c" d="M0,0 L1,1" inkscape:connection-start="#it\'s2" aria-label="it\'s #1"/>')

    def test_ids_and_everything_that_points_at_them(self):
        tree = etree.fromstring(SVG.format(self.BODY))
        assert rename_quoted_ids(tree) == {"it's": "it_s_2", "it's2": "it_s2"}
        text = etree.tostring(tree).decode()
        assert "#it_s_2{" in text and 'href="#it_s_2"' in text
        assert "url(#it_s2)" not in text and "url(#it_s_2)" in text
        assert 'connection-start="#it_s2"' in text
        assert "aria-label=\"it's #1\"" in text         # words stay as they are
        assert rename_quoted_ids(tree) == {}

    def test_open_says_what_it_renamed(self, tmp_path):
        svg, _proj, payload = _project(tmp_path, '<path id="it\'s" d="M20,20 H50 V50 H20 Z"/>')
        assert payload["renamed_ids"] == {"it's": "it_s"}
        assert 'id="it_s"' in svg.read_text()
        _svg, _proj, payload = _project(tmp_path, '<path id="a" d="M20,20 H50 V50 H20 Z"/>', "b")
        assert "renamed_ids" not in payload

    @needs_engine
    def test_the_engine_sews_it(self, tmp_path):
        fill = '<path id="it\'s" d="M20,20 H50 V50 H20 Z" style="fill:#ff0000"/>'
        svg, proj, _ = _project(tmp_path, fill)
        args = ["export", "file", "--project", proj, "--format", "dst",
                "--out", str(tmp_path / "x.dst")]
        assert _cli(*args)["stitches"] > 50

    def test_an_id_that_got_past_open_is_named_as_the_cause(self):
        from cli_anything_inkstitch.errors import BinaryError
        err = BinaryError("output", 1, "Traceback ... lxml.etree.XPathEvalError: Invalid predicate")
        assert "apostrophe" in str(err) and "document open" in str(err)
