"""P7-6: `export worksheet`, the production worksheet PDF.

Every number on the sheet is read from the engine: thread names, sizes and
the plan count from its Thread List extension, stitches/trims/colour changes
from the machine file `output` writes. The unit tests pin the parsers to the
engine's text layout (lib/extensions/thread_list.py get_threadlist) and to
pyembroidery command streams with known answers; the binary-backed tests
prove the sheet follows the engine (CLAUDE.md rule 3): change what the engine
reads (palette metadata, an element's colour) and the sheet must change.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pyembroidery as pe
import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import worksheet as ws

REF = Path(__file__).parent / "fixtures" / "reference"

# shaped exactly like get_threadlist's output (3.3.0)
THREADLIST = """Design Details
==============================

Title: cap_logo
Size (mm): 50.0 x 49.99
Stitches: 4885
Colors: 3

Thread Order
===========================

1 Royal #1767 - Madeira Polyneon (#1f3a68)
2 Pollen Gold #1724 - Madeira Polyneon (#d4a017)
3 Blanc de Blanc #1804 - Madeira Polyneon (#ffffff)

Thread Used
===========================

Royal #1767 - Madeira Polyneon (#1f3a68)
Blanc de Blanc #1804 - Madeira Polyneon (#ffffff)
Pollen Gold #1724 - Madeira Polyneon (#d4a017)
"""


class TestParseThreadlist:
    def test_named_threads(self):
        t = ws.parse_threadlist(THREADLIST)
        assert (t["width_mm"], t["height_mm"], t["stitches"], t["colors"]) == (50.0, 49.99, 4885, 3)
        assert [x["name"] for x in t["threads"]] == ["Royal", "Pollen Gold", "Blanc de Blanc"]
        assert t["threads"][1] == {"index": 2, "name": "Pollen Gold", "number": "1724",
                                   "manufacturer": "Madeira Polyneon", "hex": "#d4a017"}

    def test_unmatched_thread_prints_none(self):
        # no palette: ThreadColor name/number/manufacturer are None
        text = THREADLIST.replace("1 Royal #1767 - Madeira Polyneon (#1f3a68)",
                                  "1 None #None - None (#c62828)")
        first = ws.parse_threadlist(text)["threads"][0]
        assert (first["name"], first["number"], first["manufacturer"], first["hex"]) == \
            ("", "", "", "#c62828")

    def test_labels_are_not_read(self):
        # the labels are translated (_()), so a German locale must parse too
        text = (THREADLIST.replace("Size", "Größe").replace("Stitches", "Stiche")
                .replace("Colors", "Farben"))
        t = ws.parse_threadlist(text)
        assert (t["width_mm"], t["stitches"], t["colors"]) == (50.0, 4885, 3)

    def test_used_section_is_not_a_colour_block(self):
        assert len(ws.parse_threadlist(THREADLIST)["threads"]) == 3


def _pattern(cmds):
    p = pe.EmbPattern()
    for c, x, y in cmds:
        p.add_stitch_absolute(c, x, y)
    return p


class TestMachineSummary:
    def test_known_counts(self):
        S, J, T, C = pe.STITCH, pe.JUMP, pe.TRIM, pe.COLOR_CHANGE
        p = _pattern([(S, 0, 0), (S, 10, 0), (S, 20, 0), (T, 20, 0), (J, 100, 0),
                      (S, 100, 0), (S, 110, 0), (C, 110, 0), (J, 0, 50), (S, 0, 50),
                      (pe.STOP, 0, 50), (S, 10, 50), (pe.END, 10, 50)])
        m = ws.machine_summary(p)
        assert (m["stitches"], m["trims"], m["jumps"], m["color_changes"], m["stops"]) == \
            (7, 1, 2, 1, 1)
        # a stop pauses on the same thread: two blocks, not three
        assert [b["stitches"] for b in m["blocks"]] == [5, 2]

    def test_leading_needle_set_opens_no_block(self):
        p = _pattern([(pe.NEEDLE_SET, 0, 0), (pe.STITCH, 0, 0), (pe.STITCH, 5, 0),
                      (pe.NEEDLE_SET, 5, 0), (pe.STITCH, 9, 0)])
        m = ws.machine_summary(p)
        assert [b["stitches"] for b in m["blocks"]] == [2, 1] and m["color_changes"] == 1


def _machine(*block_stitches):
    return {"stitches": sum(block_stitches), "trims": 0, "jumps": 0, "stops": 0,
            "color_changes": len(block_stitches) - 1,
            "blocks": [{"stitches": n, "trims": 0, "jumps": 0} for n in block_stitches]}


class TestBuild:
    TL = ws.parse_threadlist(THREADLIST)

    def _session(self, **ctx):
        return {"hoop": {"name": "100x100", "width_mm": 100.0, "height_mm": 100.0},
                "context": ctx, "thread_palette": "Madeira Polyneon"}

    def test_per_thread_stitches_when_blocks_line_up(self):
        d = ws.build(self.TL, _machine(3000, 900, 600), self._session(), title="t",
                     fmt="dst", spm=800)
        assert [t["stitches"] for t in d["threads"]] == [3000, 900, 600]
        assert d["notes"] == []

    def test_mismatch_is_said_not_guessed(self):
        d = ws.build(self.TL, _machine(3000, 1500), self._session(), title="t",
                     fmt="dst", spm=800)
        assert all("stitches" not in t for t in d["threads"])
        assert "2 colour block(s)" in d["notes"][0]

    def test_cap_frame_replaces_the_hoop(self):
        d = ws.build(self.TL, _machine(1, 1, 1),
                     self._session(cap_style="structured", cap_frame="standard"),
                     title="t", fmt="dst", spm=800)
        assert d["frame"]["kind"] == "cap frame"
        assert (d["frame"]["width_mm"], d["frame"]["height_mm"]) == (114.3, 53.3)

    def test_flat_cap_is_hooped(self):
        d = ws.build(self.TL, _machine(1, 1, 1),
                     self._session(cap_style="beanie", cap_frame="flat"),
                     title="t", fmt="dst", spm=800)
        assert d["frame"]["kind"] == "hoop" and d["frame"]["cap_style"] == "beanie"

    def test_fit_either_way_round_in_a_hoop(self):
        tl = dict(self.TL, width_mm=170.0, height_mm=120.0)
        s = self._session()
        s["hoop"] = {"name": "130x180", "width_mm": 130.0, "height_mm": 180.0}
        assert ws.build(tl, _machine(1, 1, 1), s, title="t", fmt="dst",
                        spm=800)["frame"]["fits"] is True
        s["hoop"] = {"name": "100x100", "width_mm": 100.0, "height_mm": 100.0}
        assert ws.build(tl, _machine(1, 1, 1), s, title="t", fmt="dst",
                        spm=800)["frame"]["fits"] is False

    def test_fabric_and_backing_from_context(self):
        d = ws.build(self.TL, _machine(1, 1, 1),
                     self._session(fabric="knit", stabilizer="medium cut-away"),
                     title="t", fmt="dst", spm=800)
        assert d["fabric"] == [{"label": "Fabric preset", "value": "knit"}]
        assert d["backing"] == "medium cut-away" and d["missing"] == []
        bare = ws.build(self.TL, _machine(1, 1, 1), self._session(), title="t",
                        fmt="dst", spm=800)
        assert bare["missing"] == ["fabric", "backing"]


def test_pdf_renders_without_the_engine(tmp_path):
    d = ws.build(TestBuild.TL, _machine(3000, 900, 600),
                 {"hoop": {"name": "100x100", "width_mm": 100.0, "height_mm": 100.0},
                  "context": {"stabilizer": "tear-away"}}, title="Sample", fmt="dst", spm=800)
    segs = [[((0, 0), (40, 0)), ((40, 0), (40, 30))], [((5, 5), (35, 25))], [((0, 30), (40, 30))]]
    out = tmp_path / "s.pdf"
    ws.render_pdf(d, segs, str(out))
    assert out.read_bytes()[:5] == b"%PDF-"
    if shutil.which("pdftotext"):
        text = subprocess.run(["pdftotext", str(out), "-"], capture_output=True, check=False,
                              text=True).stdout
        for want in ("Sample", "Royal", "1767", "3,000", "tear-away", "100x100"):
            assert want in text


# --- against the engine ----------------------------------------------------

needs_engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not found")


def _cli(*args):
    r = CliRunner().invoke(root, ["--json", *args])
    assert r.exit_code == 0, r.output
    return json.loads(r.stdout)


@pytest.fixture
def wide(tmp_path):
    svg, proj = tmp_path / "wide_shape.svg", tmp_path / "p.json"
    shutil.copy(REF / "wide_shape.svg", svg)
    _cli("document", "open", "--svg", str(svg), "--project", str(proj))
    return svg, proj


def test_the_printed_sheet_names_no_command(tmp_path, monkeypatch):
    """Digitize Studio's customers get the sheet: the `document set-palette` hint stays in the JSON."""
    import re
    monkeypatch.setattr("reportlab.rl_config.pageCompression", 0)
    text = re.sub(r"Royal #1767 - Madeira Polyneon|Pollen Gold #1724 - Madeira Polyneon|"
                  r"Blanc de Blanc #1804 - Madeira Polyneon", "None #None - None", THREADLIST)
    d = ws.build(ws.parse_threadlist(text), _machine(10, 20, 30), {}, title="x", fmt="dst", spm=800)
    assert any("document set-palette" in n for n in d["notes"])
    out = tmp_path / "s.pdf"
    ws.render_pdf(d, [[], [], []], str(out))
    raw = out.read_bytes()
    assert b"match the colour swatch" in raw
    assert b"set-palette" not in raw and b"no palette" not in raw


@needs_engine
class TestAgainstTheEngine:
    def test_counts_are_the_machine_files(self, wide, tmp_path):
        _svg, proj = wide
        sheet = _cli("export", "worksheet", "--project", str(proj),
                     "--out", str(tmp_path / "w.pdf"))
        exp = _cli("export", "file", "--project", str(proj), "--format", "dst",
                   "--out", str(tmp_path / "w.dst"), "--no-engine-check")
        from cli_anything_inkstitch.engine_output import decode_machine_file
        dec = decode_machine_file(str(tmp_path / "w.dst"))
        assert sheet["stitches"] == exp["stitches"] == dec["stitches"]
        assert sheet["trims"] == dec["trims"]
        assert sheet["color_changes"] == dec["color_changes"]
        # control: per-thread counts add up to the file's total
        assert sum(t["stitches"] for t in sheet["threads"]) == sheet["stitches"]
        assert len(sheet["threads"]) == 3
        # the size is the engine's, and agrees with the file to within a stitch
        assert abs(sheet["width_mm"] - dec["bounding_box"]["width_mm"]) < 0.5
        assert abs(sheet["height_mm"] - dec["bounding_box"]["height_mm"]) < 0.5

    def test_palette_metadata_changes_the_names(self, wide, tmp_path):
        """Differential: the names come from the engine's palette matching,
        which reads <inkstitch:thread-palette>; set it and they appear."""
        _svg, proj = wide
        before = _cli("export", "worksheet", "--project", str(proj),
                      "--out", str(tmp_path / "a.pdf"))
        assert all(t["name"] == "" for t in before["threads"])
        _cli("document", "set-palette", "--project", str(proj), "--palette", "Madeira Polyneon")
        after = _cli("export", "worksheet", "--project", str(proj),
                     "--out", str(tmp_path / "b.pdf"))
        assert all(t["name"] and t["manufacturer"] == "Madeira Polyneon"
                   for t in after["threads"])
        # matching names a thread, it does not reorder or recount the design
        assert [t["stitches"] for t in after["threads"]] == \
            [t["stitches"] for t in before["threads"]]

    def test_element_colour_changes_the_sheet(self, wide, tmp_path):
        svg, proj = wide
        a = _cli("export", "worksheet", "--project", str(proj), "--out", str(tmp_path / "a.pdf"))
        svg.write_text(svg.read_text().replace("#2e7d32", "#ffd600"))
        r = CliRunner().invoke(root, ["--json", "export", "worksheet", "--project", str(proj),
                                      "--out", str(tmp_path / "b.pdf")])
        # edited outside the CLI: the project refuses until re-opened
        assert r.exit_code != 0
        _cli("document", "open", "--svg", str(svg), "--project", str(proj))
        b = _cli("export", "worksheet", "--project", str(proj), "--out", str(tmp_path / "b.pdf"))
        assert "#2e7d32" in [t["hex"] for t in a["threads"]]
        assert "#ffd600" in [t["hex"] for t in b["threads"]]
        assert "#2e7d32" not in [t["hex"] for t in b["threads"]]

    def test_context_reaches_the_pdf(self, wide, tmp_path):
        _svg, proj = wide
        _cli("document", "set-context", "--project", str(proj),
             "--stabilizer", "2.5 oz cut-away", "--set", "fabric=knit")
        out = tmp_path / "w.pdf"
        d = _cli("export", "worksheet", "--project", str(proj), "--out", str(out),
                 "--title", "Sleeve")
        assert d["backing"] == "2.5 oz cut-away" and d["missing"] == []
        if shutil.which("pdftotext"):
            text = subprocess.run(["pdftotext", str(out), "-"], capture_output=True, check=False,
                                  text=True).stdout
            for want in ("Sleeve", "2.5 oz cut-away", "knit", f"{d['stitches']:,}"):
                assert want in text

    def test_format_option_reads_that_format(self, wide, tmp_path):
        _svg, proj = wide
        d = _cli("export", "worksheet", "--project", str(proj), "--format", "pes",
                 "--out", str(tmp_path / "w.pdf"))
        assert d["format"] == "pes" and len(d["threads"]) == 3


# --- P7-9 second review: label the laydown thread for the operator ----------

class TestKnockdownLabel:
    TL = ws.parse_threadlist(THREADLIST)

    def test_own_block_is_labelled_and_noted(self):
        first = self.TL["threads"][0]["hex"]
        d = ws.build(self.TL, _machine(300, 900, 600), {"context": {}}, title="t",
                     fmt="dst", spm=800, laydown={"color": first.upper(), "own_block": True})
        assert d["threads"][0]["role"] == "knockdown"
        assert ws._thread_label(d["threads"][0]).startswith("Knockdown (match fabric)")
        assert any("matches the garment" in n for n in d["notes"])
        assert "role" not in d["threads"][1]

    def test_shared_thread_says_so(self):
        d = ws.build(self.TL, _machine(300, 900, 600), {"context": {}}, title="t",
                     fmt="dst", spm=800, laydown={"color": "#123456", "own_block": False})
        assert d["threads"][0]["role"] == "knockdown+art"
        assert ws._thread_label(d["threads"][0]).endswith("+ knockdown")

    def test_laydown_thread_from_the_document(self):
        from lxml import etree
        svg = ('<svg xmlns="http://www.w3.org/2000/svg">'
               '<path id="laydown" d="M0,0 H9 V9 Z" style="fill:#ffffff;stroke:none"/>'
               '<path id="laydown_edge" d="M1,1 H8" style="fill:none;stroke:#ffffff"/>'
               '<path id="a" d="M2,2 H7 V7 Z" fill="#222222"/></svg>')
        root = etree.fromstring(svg)
        assert ws.laydown_thread(root) == {"color": "#ffffff", "own_block": True}
        root[2].set("fill", "#FFFFFF")
        assert ws.laydown_thread(root)["own_block"] is False
        root.remove(root[0]); root.remove(root[0])
        assert ws.laydown_thread(root) is None


@needs_engine
def test_knockdown_label_end_to_end(tmp_path):
    svg, proj = tmp_path / "small_lettering.svg", tmp_path / "p.json"
    shutil.copy(REF / "small_lettering.svg", svg)
    _cli("document", "open", "--svg", str(svg), "--project", str(proj))
    _cli("document", "set-context", "--project", str(proj), "--set", "garment_color=#ffffff")
    _cli("tools", "laydown", "--project", str(proj))
    d = _cli("export", "worksheet", "--project", str(proj), "--out", str(tmp_path / "w.pdf"))
    assert d["threads"][0]["role"] == "knockdown" and d["threads"][0]["hex"] == "#ffffff"
    assert "role" not in d["threads"][1]
