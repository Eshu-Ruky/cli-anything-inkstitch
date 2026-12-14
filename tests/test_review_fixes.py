"""Regression tests for the 2026-12-14 refinement review (PR #81).

Each test pins one bug the review found; each failed before its fix."""

from __future__ import annotations

from pathlib import Path

import pytest
from lxml import etree

SVG_NS = "http://www.w3.org/2000/svg"
INK_NS = "http://inkstitch.org/namespace"


# --- document scale in any CSS unit ------------------------------------------

@pytest.mark.parametrize("width,vb,expect", [
    ("4in", "0 0 101.6 101.6", 1.0),       # 4 in = 101.6 mm over 101.6 units
    ("10.16cm", "0 0 101.6 101.6", 1.0),
    ("100mm", "0 0 100 100", 1.0),
    ("288pt", "0 0 101.6 101.6", 1.0),     # 288 pt = 4 in
    ("400", "0 0 400 400", 25.4 / 96),     # unitless = px
    ("400px", "0 0 400 400", 25.4 / 96),
    (None, None, 25.4 / 96),
])
def test_every_scale_helper_agrees_with_the_engine(width, vb, expect):
    """gate.mm_per_unit and design_model._uu_per_mm read only width="Xmm" and
    measured an in/cm document as px: every width 3.78x off. They must match
    svg/units.py mm_per_user_unit (the engine's get_viewbox_transform)."""
    from cli_anything_inkstitch.artifact.design_model import _uu_per_mm
    from cli_anything_inkstitch.artifact.gate import mm_per_unit
    from cli_anything_inkstitch.svg.units import mm_per_user_unit
    root = etree.Element(f"{{{SVG_NS}}}svg")
    if width:
        root.set("width", width)
        root.set("height", width)
    if vb:
        root.set("viewBox", vb)
    assert mm_per_unit(width, vb, width) == pytest.approx(expect)
    assert 1 / _uu_per_mm(root) == pytest.approx(expect)
    assert mm_per_user_unit(root) == pytest.approx(expect)


def test_scale_follows_the_engines_aspect_rule():
    """get_viewbox_transform scales uniformly (min for meet, the default)
    unless preserveAspectRatio="none"; document_scale used sx alone."""
    from cli_anything_inkstitch.svg.units import document_scale
    root = etree.Element(f"{{{SVG_NS}}}svg", width="200mm", height="100mm",
                         viewBox="0 0 100 100")
    assert document_scale(root)[0] == pytest.approx(96 / 25.4)       # min(2, 1) mm/uu
    root.set("preserveAspectRatio", "none")
    assert document_scale(root)[0] == pytest.approx(2 * 96 / 25.4)
    root.set("preserveAspectRatio", "xMidYMid slice")
    assert document_scale(root)[1] == pytest.approx(2 * 96 / 25.4)


# --- the shipped command registry --------------------------------------------

INVENTED = {"fill_start", "fill_end", "satin_start", "satin_end", "pause", "ignore"}


def test_bootstrap_commands_are_the_engines():
    """The hand list held invented names; with no source checkout `commands
    attach` refused the real ones. The shipped table is mined."""
    from cli_anything_inkstitch.schema.bootstrap import bootstrap_schema
    names = {c["name"] for c in bootstrap_schema()["commands"]}
    assert not names & INVENTED
    assert {"starting_point", "ending_point", "ignore_object", "satin_cut_point",
            "autoroute_start", "trim", "stop"} <= names


def test_shipped_command_table_matches_a_fresh_extraction():
    from cli_anything_inkstitch.schema.bootstrap import load_command_table
    from cli_anything_inkstitch.schema.extract import extract_commands, find_inkstitch_source
    src = find_inkstitch_source()
    if src is None or not (Path(src) / "lib" / "commands.py").is_file():
        pytest.skip("no Ink/Stitch source checkout")
    assert load_command_table() == extract_commands(src), (
        "regenerate with `schema extract --write-clamp-table`")


# --- collapse_len from the document ------------------------------------------

def _doc(collapse=None):
    root = etree.Element(f"{{{SVG_NS}}}svg", nsmap={None: SVG_NS, "inkstitch": INK_NS})
    if collapse is not None:
        md = etree.SubElement(root, f"{{{SVG_NS}}}metadata")
        etree.SubElement(md, f"{{{INK_NS}}}collapse_len_mm").text = str(collapse)
    return etree.ElementTree(root)


def test_collapse_len_reads_the_metadata_the_engine_reads():
    from cli_anything_inkstitch.svg.document import collapse_len_mm
    assert collapse_len_mm(_doc()) == 3.0
    assert collapse_len_mm(_doc(1.5)) == 1.5
    assert collapse_len_mm(_doc("null")) == 3.0


def test_routed_handoff_trims_follow_the_documents_collapse_len():
    """Differential: a 2 mm gap is stitched through under the default 3 mm
    collapse_len (no trim) but jumped under 1.5 mm, so it must be trimmed
    there. The planner hard-coded 3.0 and missed it."""
    from cli_anything_inkstitch.commands.tools import _routed_handoffs
    px = 96 / 25.4
    g = etree.Element(f"{{{SVG_NS}}}g")
    for i, (x0, x1) in enumerate([(0, 10), (12, 22)]):
        etree.SubElement(g, f"{{{SVG_NS}}}path", id=f"r{i}", style="stroke:#000;fill:none",
                         d=f"M {x0 * px},0 L {x1 * px},0")
    assert _routed_handoffs(g, px, 3.0) == []
    got = _routed_handoffs(g, px, 1.5)
    assert [h["after"].get("id") for h in got] == ["r0"]


# --- trace/review.py number reader -------------------------------------------

def test_review_numbers_read_compact_svg_numbers():
    from cli_anything_inkstitch.trace.review import _NUM
    assert [float(v) for v in _NUM.findall("M-3.3.5 1e-2,.25")] == [-3.3, 0.5, 0.01, 0.25]


# --- coverage: the satin's rails, not its two longest subpaths ---------------

def test_coverage_satin_area_uses_the_engines_rails():
    """A short wide column: the rung (12 long) is longer than either rail (4
    long). Taking the two longest subpaths built the area from rung + rail."""
    from cli_anything_inkstitch.embroidery.coverage import _satin_area
    d = "M 0,0 L 4,0 M 0,10 L 4,10 M 2,-1 L 2,11"
    area = _satin_area(d)
    assert area.area == pytest.approx(40, rel=0.01)
    assert area.bounds == pytest.approx((0, 0, 4, 10))


# --- booleans the way the engine reads them ----------------------------------

@pytest.mark.parametrize("raw,expect", [
    ("True", True), ("true", True), ("1", True), ("yes", True), ("y", True), ("t", True),
    ("False", False), ("0", False), ("no", False), ("", False), (None, False), ("maybe", False),
])
def test_engine_bool_matches_get_boolean_param(raw, expect):
    """lib/elements/element.py get_boolean_param: lower() in yes/y/true/t/1."""
    from cli_anything_inkstitch.svg.attrs import engine_bool
    assert engine_bool(raw) is expect


@pytest.mark.parametrize("raw", ["1", "t", "yes"])
def test_every_satin_reader_agrees_with_the_engine(raw):
    """A satin_column="1" is a satin to the engine; trims and route repair
    read only "true", and classify raised on "t"."""
    from cli_anything_inkstitch.svg.elements import classify
    from cli_anything_inkstitch.svg.route_repair import _is_satin
    el = etree.Element(f"{{{SVG_NS}}}path", d="M0,0 L10,0 M0,5 L10,5")
    el.set(f"{{{INK_NS}}}satin_column", raw)
    assert classify(el) == "satin_column"
    assert _is_satin(el)


# --- rail order: index order, as SatinColumn.rails builds it -----------------

def test_hash_shaped_satin_rails_come_back_in_index_order():
    """'#': rails and rungs all cross two others, so the engine falls back to
    the two longest, then sews them in subpath order (SatinColumn.rails
    enumerates filtered_subpaths). Rail 0 sets the direction; the fallback
    returned longest first and swapped them."""
    from cli_anything_inkstitch.commands.tools import _engine_rail_indices
    from cli_anything_inkstitch.svg.units import satin_rail_indices
    lines = [[(3, -1), (3, 11)], [(0, 2), (20, 2)], [(7, -1), (7, 11)],
             [(0, 8), (25, 8)]]           # rails 1 (20 long) and 3 (25 long)
    assert satin_rail_indices(lines) == [1, 3]
    assert _engine_rail_indices(lines) == (1, 3)


# --- trims measure in root space ---------------------------------------------

def test_trim_economy_measures_jumps_through_group_transforms():
    """Differential: the same two runs, 2 px apart as drawn but 202 px apart on
    the fabric (the second sits in a translated group). Raw `d` called it a
    short jump and stripped the trim."""
    from cli_anything_inkstitch.embroidery.trims import plan_trim_economy

    def doc(offset):
        root = etree.fromstring(
            f'<svg xmlns="{SVG_NS}" xmlns:inkstitch="{INK_NS}" width="400" height="100" '
            f'viewBox="0 0 400 100"><g><path id="a" d="M 0,10 L 10,10" '
            f'style="stroke:#000;fill:none" inkstitch:trim_after="True"/></g>'
            f'<g transform="translate({offset},0)"><path id="b" d="M 12,10 L 20,10" '
            f'style="stroke:#000;fill:none"/></g></svg>')
        return etree.ElementTree(root)
    near = {r["id"]: r for r in plan_trim_economy(doc(0))}
    far = {r["id"]: r for r in plan_trim_economy(doc(200))}
    assert near["a"]["action"] == "strip"
    assert far["a"]["action"] == "keep"
    assert far["a"]["jump_mm"] == pytest.approx(202 * 25.4 / 96, abs=0.05)


def test_machine_files_are_read_in_one_place():
    """JEF needs read settings (engine_output.JEF_READ_SETTINGS); 7 of 10 raw
    pyembroidery reads skipped them. Every read goes through
    engine_output.read_machine_file."""
    import re
    src = Path(__file__).parent.parent / "src" / "cli_anything_inkstitch"
    hits = [p.relative_to(src).as_posix() for p in src.rglob("*.py")
            if re.search(r"\b(pe|pyembroidery)\.read\(", p.read_text(encoding="utf-8"))]
    # planner/ is self-contained by contract and keeps a pinned copy
    assert sorted(hits) == ["engine_output.py", "planner/columns.py"], hits
    from cli_anything_inkstitch.engine_output import JEF_READ_SETTINGS
    from cli_anything_inkstitch.planner.columns import _JEF_READ_SETTINGS
    assert JEF_READ_SETTINGS == _JEF_READ_SETTINGS


# --- machine file -> SVG paths: masked commands ------------------------------

def test_stop_and_needle_set_end_a_path():
    """analysis._emb_to_svg_paths compared the raw command (thread bits
    included) and ignored STOP: a needle change or stop was sewn through."""
    import pyembroidery as pe

    from cli_anything_inkstitch.embroidery.analysis import _emb_to_svg_paths
    pat = pe.EmbPattern()
    pat.add_command(pe.NEEDLE_SET | (1 << 16))          # leading: picks thread 1
    for x in (0, 10, 20):
        pat.add_stitch_absolute(pe.STITCH, x, 0)
    pat.add_command(pe.STOP)
    for x in (30, 40):
        pat.add_stitch_absolute(pe.STITCH, x, 0)
    pat.add_command(pe.NEEDLE_SET | (2 << 16))
    for x in (50, 60):
        pat.add_stitch_absolute(pe.STITCH, x, 0)
    pat.add_command(pe.END)
    els = _emb_to_svg_paths(pat)
    assert len(els) == 3
    idx = [e.get(f"{{{INK_NS}}}color_sort_index") for e in els]
    assert idx == ["0", "0", "1"]


def test_thread_blocks_and_machine_summary_cut_the_same_blocks():
    """The worksheet zips the two by index; a one-stitch colour block was
    dropped by thread_blocks only, shifting every later colour."""
    import pyembroidery as pe

    from cli_anything_inkstitch.embroidery.needle_path import thread_blocks
    from cli_anything_inkstitch.embroidery.worksheet import machine_summary
    pat = pe.EmbPattern()
    for x in (0, 10, 20):
        pat.add_stitch_absolute(pe.STITCH, x, 0)
    pat.add_command(pe.COLOR_CHANGE)
    pat.add_stitch_absolute(pe.STITCH, 30, 0)            # a one-stitch block
    pat.add_command(pe.COLOR_CHANGE)
    for x in (40, 50):
        pat.add_stitch_absolute(pe.STITCH, x, 0)
    pat.add_command(pe.END)
    tb = thread_blocks(pat, "dst")
    ms = machine_summary(pat)["blocks"]
    assert len(tb) == len(ms) == 3
    assert [b["stitches"] for b in ms] == [3, 1, 2]
    assert [sum(k == "stitch" for *_ab, k in b["segments"]) for b in tb] == [2, 0, 1]


def test_editor_cut_flags_use_the_gates_cut_rule():
    """One flag per JUMP: cut when TRIM / COLOR_CHANGE / STOP came since the
    last STITCH. The 3-record window lost the trim on long jump runs and
    ignored STOP."""
    from cli_anything_inkstitch.artifact.design_model import _cut_from_commands

    def csv(*cmds):
        return "\n".join(f'"*","{i}","{c}"' for i, c in enumerate(cmds)).encode()
    out = csv("STITCH", "TRIM", "JUMP", "JUMP", "JUMP", "JUMP", "STITCH",
              "STOP", "JUMP", "STITCH", "JUMP", "STITCH")
    assert _cut_from_commands(out) == [True, True, True, True, True, False]


# --- checkpoint materialization moves engine-read metadata -------------------

def test_materialized_state_has_that_states_collapse_len():
    """set-collapse-len writes <metadata> and records a session diff, which
    apply_patch skips: a state reconstructed from before it kept today's
    value, and the engine would sew it."""
    from cli_anything_inkstitch.checkpoints import materialize_state
    from cli_anything_inkstitch.history import attr_diff, make_entry, metadata_diff, push
    from cli_anything_inkstitch.svg.document import collapse_len_mm, set_inkstitch_metadata
    tree = _doc()
    etree.SubElement(tree.getroot(), f"{{{SVG_NS}}}path", id="p", d="M0,0 L1,1")
    hist = {"entries": [], "cursor": -1}
    push(hist, make_entry("edit", attr_diff("//*[@id='p']", {"d": "M0,0"}, {"d": "M0,0 L1,1"})))
    first = hist["entries"][-1]["id"]
    set_inkstitch_metadata(tree, "collapse_len_mm", 1.5)
    push(hist, make_entry("document set-collapse-len",
                          metadata_diff({"collapse_len_mm": None}, {"collapse_len_mm": 1.5}),
                          scope="project"))
    then = etree.ElementTree(etree.fromstring(materialize_state(tree, hist, first)))
    assert collapse_len_mm(then) == 3.0          # unset then: the engine default
    assert collapse_len_mm(tree) == 1.5          # the live document is untouched
