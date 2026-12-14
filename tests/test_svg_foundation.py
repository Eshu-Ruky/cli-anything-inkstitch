"""B1 shared foundation (M-4): the svg/ geometry kernel is the one place path
flattening, polyline maths and document scale live.

* golden: svg.path.flatten_path reproduces the old artifact.gate.flatten_path
  output exactly (recorded before the move, tests/fixtures/golden/).
* boundary: svg/ is the bottom layer; it must not import commands/, artifact/,
  embroidery/, trace/ or planner/.
* one scale authority: no module outside svg/units.py hand-computes 96/25.4.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

from cli_anything_inkstitch.svg.path import flatten_path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "src" / "cli_anything_inkstitch"
GOLDEN = Path(__file__).parent / "fixtures" / "golden" / "flatten_path.json"


def _golden():
    data = json.loads(GOLDEN.read_text())
    for key, cases in data.items():
        per_curve = int(key.rsplit("_", 1)[1])
        for d, pts in cases.items():
            yield per_curve, d, pts


@pytest.mark.parametrize("per_curve,d,expected", list(_golden()))
def test_flatten_path_matches_golden(per_curve, d, expected):
    got = flatten_path(d, per_curve=per_curve)
    assert len(got) == len(expected)
    for (gx, gy), (ex, ey) in zip(got, expected):
        assert gx == pytest.approx(ex, abs=1e-9)
        assert gy == pytest.approx(ey, abs=1e-9)


def test_gate_reexports_are_the_kernel():
    from cli_anything_inkstitch.artifact import gate
    from cli_anything_inkstitch.svg import path, polyline
    assert gate.flatten_path is path.flatten_path
    assert gate.poly_length is polyline.poly_length
    assert gate.seg_to_poly_distance is polyline.seg_to_poly_distance


_UPPER_LAYERS = ("commands", "artifact", "embroidery", "trace", "planner",
                 "regress", "cli", "repl")


def _imports(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            yield node.module
        elif isinstance(node, ast.Import):
            for a in node.names:
                yield a.name


@pytest.mark.parametrize("path", sorted((PKG / "svg").glob("*.py")),
                         ids=lambda p: p.name)
def test_svg_layer_imports_nothing_above_it(path):
    bad = [m for m in _imports(path)
           if m.startswith("cli_anything_inkstitch.")
           and m.split(".")[1] in _UPPER_LAYERS]
    assert not bad, f"svg/{path.name} imports upper layers: {bad}"


_HAND_SCALE = re.compile(r"^\s*\w+\s*=\s*(96(\.0)?\s*/\s*25\.4|25\.4\s*/\s*96(\.0)?)\s*(#.*)?$",
                         re.M)


def test_one_scale_authority():
    allowed = {PKG / "svg" / "units.py",
               PKG / "schema" / "extract.py"}   # mirrors the engine source it mines
    offenders = [str(p.relative_to(PKG)) for p in PKG.rglob("*.py")
                 if p not in allowed and "planner" not in p.parts
                 and _HAND_SCALE.search(p.read_text(encoding="utf-8"))]
    assert not offenders, f"hand-written 96/25.4 constants: {offenders}"


# B2: the command layer sits on top; pure logic never reaches up into it
_CLICK_LAYER_OK = {"cli.py", "repl.py", "mcp_server.py"}


def test_nothing_below_the_command_layer_imports_it():
    offenders = []
    for path in PKG.rglob("*.py"):
        rel = path.relative_to(PKG)
        if rel.parts[0] == "commands" or rel.as_posix() in _CLICK_LAYER_OK:
            continue
        bad = [m for m in _imports(path)
               if m == "cli_anything_inkstitch.commands"
               or m.startswith("cli_anything_inkstitch.commands.")]
        if bad:
            offenders.append(f"{rel.as_posix()}: {bad}")
    assert not offenders, offenders


class TestToolsFacade:
    """M-4e: commands/tools.py was split into sibling modules behind a re-export facade."""

    MOVED = {
        "tools_lettering": ["shapes_to_satin", "text_to_satin", "review"],
        "tools_layout": ["laydown", "auto_overlap", "auto_knockout", "letter_spacing",
                         "wide_satins", "_satin_colour"],
        "tools_lineart": ["digitize_lineart", "_style_autorun_tops"],
    }

    def test_every_command_still_registered(self):
        from cli_anything_inkstitch.commands.tools import tools
        for name in ("shapes-to-satin", "text-to-satin", "review", "laydown", "auto-overlap",
                     "auto-knockout", "letter-spacing", "wide-satins", "digitize-lineart",
                     "auto-run", "auto-satin", "cleanup"):
            assert name in tools.commands, name

    def test_moved_names_resolve_through_tools(self):
        import importlib

        from cli_anything_inkstitch.commands import tools
        for mod_name, names in self.MOVED.items():
            mod = importlib.import_module(f"cli_anything_inkstitch.commands.{mod_name}")
            for name in names:
                assert getattr(tools, name) is getattr(mod, name), (mod_name, name)
        with pytest.raises(AttributeError):
            tools.no_such_name  # noqa: B018


class TestFontFacade:
    """M-4f: commands/font.py was split into font_check.py and font_imports.py behind a facade."""

    MOVED = {
        "font_check": ["font_validate", "_validate_font", "font_adjust_advances", "font_set_field",
                       "font_align"],
        "font_imports": ["font_import", "font_import_bx_pack", "font_import_sheet", "_split_sheet"],
    }

    def test_every_command_still_registered(self):
        from cli_anything_inkstitch.commands.font import font
        for name in ("fonts", "batch", "suggest", "compose", "init", "add-glyph", "set-advance",
                     "info", "remove-glyph", "import", "set-baseline", "preview", "render-test",
                     "validate", "adjust-advances", "set-field", "import-bx-pack", "import-sheet",
                     "align"):
            assert name in font.commands, name

    def test_moved_names_resolve_through_font(self):
        import importlib

        from cli_anything_inkstitch.commands import font
        for mod_name, names in self.MOVED.items():
            mod = importlib.import_module(f"cli_anything_inkstitch.commands.{mod_name}")
            for name in names:
                assert getattr(font, name) is getattr(mod, name), (mod_name, name)


class TestDesignModelFacade:
    """M-4g: artifact/design_model.py was split into design_edit.py and design_route.py."""

    MOVED = {
        "design_edit": ["apply_edits", "apply_history_step", "_apply_one", "_knife", "_add_element",
                        "_convert_element", "_convert_via_engine"],
        "design_route": ["route_plan"],
    }

    def test_moved_names_resolve_through_design_model(self):
        import importlib

        from cli_anything_inkstitch.artifact import design_model
        for mod_name, names in self.MOVED.items():
            mod = importlib.import_module(f"cli_anything_inkstitch.artifact.{mod_name}")
            for name in names:
                assert getattr(design_model, name) is getattr(mod, name), (mod_name, name)

    def test_patched_names_stay_in_design_model(self):
        # tests monkeypatch these on design_model; moving one would silently stop the patch reaching
        # the code that calls it
        from cli_anything_inkstitch.artifact import design_model
        for name in ("stitch_sequence", "extract_stitch_blocks", "engine_snapshot", "_render_plan",
                     "_cut_moves"):
            assert name in vars(design_model), name


class TestGlyphAndImportFacades:
    """M-4h: glyph_columns.py and machine_import.py split behind re-export facades."""

    MOVED = {
        ("trace", "glyph_columns"): {
            "glyph_svg": ["make_transform", "satin_d", "satin_d_curves", "fill_ds"],
            "glyph_route": ["route_walk", "plan_one_pass", "route_order", "exposed_hops",
                            "exposed_travel_mm", "column_ends", "centre_line"],
        },
        ("embroidery", "machine_import"): {
            "machine_replan": ["compare_blocks", "set_file_origin", "thread_colors",
                               "run_engine_import", "import_machine_file", "replan_check"],
        },
    }

    def test_moved_names_resolve_through_the_source(self):
        import importlib

        for (pkg, src_name), groups in self.MOVED.items():
            src = importlib.import_module(f"cli_anything_inkstitch.{pkg}.{src_name}")
            for mod_name, names in groups.items():
                mod = importlib.import_module(f"cli_anything_inkstitch.{pkg}.{mod_name}")
                for name in names:
                    assert getattr(src, name) is getattr(mod, name), (mod_name, name)

    def test_patched_names_stay_in_the_source(self):
        # tests monkeypatch these on the source module; moving one (or a function reading it)
        # would silently stop the patch reaching the code
        from cli_anything_inkstitch.embroidery import machine_import as mi
        from cli_anything_inkstitch.trace import glyph_columns as gc
        assert "dot_ball_columns" in vars(gc)
        for name in ("SPLIT_CORNERS", "MERGE_SATIN_HALVES", "TRIM_PIECES", "FIT_PAST_HOOK",
                     "recognize", "recognize_block", "satin_attrs"):
            assert name in vars(mi), name


class TestPlannerFacade:
    """M-4i: planner/columns.py split into caps.py, checks.py and builtin_tables.py."""

    def test_moved_names_resolve_through_columns(self):
        from cli_anything_inkstitch.planner import builtin_tables, caps, checks, columns
        for mod, names in ((caps, ["end_name", "open_ends", "plan_letter_extras", "sewing_runs",
                                   "check_letter_order", "CAP_DEPTH_MM"]),
                           (checks, ["check_letter", "ring_overlaps", "sewn_closeups"]),
                           (builtin_tables, ["BUILTIN", "builtin_strokes"])):
            for name in names:
                assert getattr(columns, name) is getattr(mod, name), (mod.__name__, name)

    def test_census_patch_target_stays(self):
        # regress/census._nudged monkeypatches columns.glyph_outline; it and its callers must stay
        from cli_anything_inkstitch.planner import columns
        assert "glyph_outline" in vars(columns)
