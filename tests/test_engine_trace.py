"""P9-2g/h: the element behind every stitch, and why each trim.

The trace runs Ink/Stitch from source (engine_trace.py) and tags each element's
stitches where `lib/extensions/base.py elements_to_stitch_groups` calls
`element.embroider`. Proof that this is the engine's own export and not a
re-implementation: the traced DST is byte-identical to the binary's. Proof
the reasons are the engine's: each reason is driven two ways and the plan
changes the way `lib/stitch_plan/stitch_plan.py stitch_groups_to_stitch_plan`
says it must (rule 3).
"""
from __future__ import annotations

import json

import pyembroidery
import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover, trace_available
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery.plan_trace import (
    align_records,
    element_summary,
    explain_trims,
)

needs_trace = pytest.mark.skipif(not trace_available(), reason="Ink/Stitch source runtime not configured "
                                 "(INKSTITCH_SRC_PYTHON; scripts/setup_engine_source.sh)")
needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")

NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
META = '<metadata><inkstitch:inkstitch_svg_version>3</inkstitch:inkstitch_svg_version></metadata>'
PX_MM = 96 / 25.4


def design(a_attrs='inkstitch:trim_after="true"', b_attrs="", runb_x=200, extra=""):
    """px-unit document: red square A, red runs B and C (1.3 mm apart), blue square D."""
    return (f'<svg {NS} width="378" height="378" viewBox="0 0 378 378">{META}<g id="layer1">'
            f'<path id="sqA" d="M 20 20 L 80 20 L 80 80 L 20 80 Z" fill="#ff0000" {a_attrs}/>'
            f'<path id="runB" d="M {runb_x} 30 L 300 30" fill="none" stroke="#ff0000" stroke-width="1" {b_attrs}/>'
            '<path id="runC" d="M 305 30 L 340 30" fill="none" stroke="#ff0000" stroke-width="1"/>'
            '<path id="sqD" d="M 200 200 L 260 200 L 260 260 L 200 260 Z" fill="#0000ff"/>'
            f'{extra}</g></svg>')


BOXES_PX = {"sqA": (20, 20, 80, 80), "runB": (200, 30, 300, 30),
            "runC": (305, 30, 340, 30), "sqD": (200, 200, 260, 260)}


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, svg_text, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(svg_text)
    proj = str(tmp_path / f"{name}.json")
    r = _cli("document", "open", "--project", proj, "--svg", str(svg))
    assert r.exit_code == 0, r.output
    return proj, svg


def _trims(proj):
    r = _cli("preview", "trims", "--project", proj)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


def _between(report, before, after):
    return [e for e in report["events"] if e["before"] == before and e["after"] == after]


# ---------------------------------------------------------------- pure logic

def _row(i, x, y, cmd="STITCH", role="stitch", el=0, color="#FF0000"):
    return {"i": i, "x_mm": x, "y_mm": y, "cmd": cmd, "role": role, "element": el, "color": color}


def _el(i, eid, **kw):
    base = {"index": i, "id": eid, "trim_after": False, "trim_command": False, "stop_after": False,
            "stop_command": False, "min_jump_stitch_length_mm": None, "force_lock_stitches": False}
    base.update(kw)
    return base


class TestExplainPure:
    def _trace(self, el0, gap=10.0):
        plan = [_row(0, 0, 0, "JUMP", "jump", 0), _row(1, 0, 0), _row(2, 1, 0),
                _row(3, 1 + gap, 0, "JUMP", "jump", 1), _row(4, 1 + gap, 0, el=1), _row(5, 2 + gap, 0, el=1)]
        return {"collapse_len_mm": 3.0, "elements": [el0, _el(1, "b")], "plan": plan, "machine": []}

    def test_jump_reason_follows_engine_order(self):
        # stitch_groups_to_stitch_plan: force_lock_stitches, else min_jump_stitch_length, else collapse_len
        r = explain_trims(self._trace(_el(0, "a")))
        assert [x["reason"] for x in r["events"][0]["reasons"]] == ["collapse_len"]
        r = explain_trims(self._trace(_el(0, "a", min_jump_stitch_length_mm=5)))
        assert [x["reason"] for x in r["events"][0]["reasons"]] == ["min_jump_stitch_length"]
        r = explain_trims(self._trace(_el(0, "a", min_jump_stitch_length_mm=5, force_lock_stitches=True)))
        assert [x["reason"] for x in r["events"][0]["reasons"]] == ["force_lock_stitches"]
        assert r["untrimmed_jumps"] == 1 and r["trims"] == 0

    def test_trim_without_a_cause_is_unknown_not_guessed(self):
        t = self._trace(_el(0, "a"), gap=2.0)
        t["plan"].insert(3, _row(2.5, 1, 0, "TRIM", "trim", 0))
        for n, row in enumerate(t["plan"]):
            row["i"] = n
        r = explain_trims(t)
        assert r["events"][0]["reasons"][0]["reason"] == "unknown"
        assert r["events"][0]["trimmed"] is True

    def test_trim_within_collapse_len_says_removing_it_stitches_through(self):
        t = self._trace(_el(0, "a", trim_after=True), gap=2.0)
        t["plan"].insert(3, _row(0, 1, 0, "TRIM", "trim", 0))
        for n, row in enumerate(t["plan"]):
            row["i"] = n
        e = explain_trims(t)["events"][0]
        assert e["reasons"][0]["reason"] == "trim_after"
        assert "stitch through" in e["avoid"]

    def test_min_jump_filter_keeps_trims(self):
        r = explain_trims(self._trace(_el(0, "a")), long_jump_mm=50)
        assert r["events"] == []

    def test_align_folded_and_added_records(self):
        # encoder wrote JUMP(0-length)+STITCH; reader folded them, and added a leading JUMP
        machine = [{"x_mm": 0, "y_mm": 0, "cmd": "STITCH", "element": 0},
                   {"x_mm": 1, "y_mm": 0, "cmd": "STITCH", "element": 0},
                   {"x_mm": 1, "y_mm": 0, "cmd": "TRIM", "element": 0},
                   {"x_mm": 1, "y_mm": 0, "cmd": "JUMP", "element": 1},
                   {"x_mm": 1, "y_mm": 0, "cmd": "STITCH", "element": 1},
                   {"x_mm": 2, "y_mm": 0, "cmd": "STITCH", "element": 1}]
        # read back 5 mm to the right (re-centred), with a JUMP in front
        records = [(50, 0, "JUMP"), (50, 0, "STITCH"), (60, 0, "STITCH"), (60, 0, "TRIM"),
                   (60, 0, "STITCH"), (70, 0, "STITCH")]
        a = align_records({"machine": machine}, records)
        assert a["aligned"] and a["skipped_encoded_stitches"] == 0
        assert a["elements"] == [0, 0, 0, 0, 1, 1]

    def test_align_reports_a_dropped_stitch(self):
        machine = [{"x_mm": x, "y_mm": 0, "cmd": "STITCH", "element": 0} for x in range(5)]
        records = [(0, 0, "STITCH"), (10, 0, "STITCH"), (30, 0, "STITCH"), (40, 0, "STITCH")]
        a = align_records({"machine": machine}, records)
        assert not a["aligned"] and a["skipped_encoded_stitches"] == 1


# ---------------------------------------------------------------- engine-backed

@needs_trace
class TestTraceIsTheEngineExport:
    @needs_binary
    def test_traced_file_is_byte_identical_to_binary_export(self, tmp_path):
        from cli_anything_inkstitch.binary import run_extension_full, run_trace
        svg = tmp_path / "d.svg"
        svg.write_text(design())
        t = run_trace(str(svg), "dst")
        binary, _ = run_extension_full(discover(), "output", str(svg), args={"format": "dst"},
                                       capture_stdout=True)
        assert bytes.fromhex(t["file_hex"]) == binary

    def test_every_stitch_lies_in_its_own_element(self, tmp_path):
        """Control with a known answer: each element's needle-down stitches sit
        inside that element's own shape and no other."""
        from cli_anything_inkstitch.binary import run_trace
        svg = tmp_path / "d.svg"
        svg.write_text(design())
        t = run_trace(str(svg), "dst")
        assert not [r for r in t["plan"] if r["role"] == "unknown"]
        for s in element_summary(t):
            x0, y0, x1, y1 = (v / PX_MM for v in BOXES_PX[s["id"]])
            bx = s["bbox_mm"]
            assert bx[0] >= x0 - 0.3 and bx[1] >= y0 - 0.3 and bx[2] <= x1 + 0.3 and bx[3] <= y1 + 0.3, s
            assert s["plan_stitches"] > 0

    def test_map_matches_the_file_record_for_record(self, tmp_path):
        proj, _ = _project(tmp_path, design())
        out, dst = tmp_path / "d.objects.json", tmp_path / "d.dst"
        r = _cli("export", "stitch-map", "--project", proj, "--out", str(out), "--file", str(dst))
        assert r.exit_code == 0, r.output
        m = json.loads(out.read_text())
        assert m["aligned"] is True
        pat = pyembroidery.read(str(dst))
        assert len(m["machine"]) == len(pat.stitches)
        names = pyembroidery.get_common_name_dictionary()
        for row, (x, y, c) in zip(m["machine"], pat.stitches):
            assert row[2] == names[c & pyembroidery.COMMAND_MASK]
            assert abs(row[0] - x / 10) < 0.06 and abs(row[1] - y / 10) < 0.06
        ids = [m["elements"][row[3]]["id"] for row in m["machine"] if row[2] == "STITCH"]
        # stitch order is document order, each element one contiguous run
        runs = [k for n, k in enumerate(ids) if n == 0 or ids[n - 1] != k]
        assert runs == ["sqA", "runB", "runC", "sqD"]


@needs_trace
class TestTrimReasonsDriveThePlan:
    """Rule 3: each reason, driven two ways, changes the plan the way the engine says."""

    def test_trim_after_vs_none_vs_close_enough(self, tmp_path):
        with_trim = _trims(_project(tmp_path, design(), "a")[0])
        e = _between(with_trim, "sqA", "runB")
        assert len(e) == 1 and e[0]["trimmed"] and e[0]["reasons"][0]["reason"] == "trim_after"
        assert "TRIM" in e[0]["machine_commands"]

        no_trim = _trims(_project(tmp_path, design(a_attrs=""), "b")[0])
        e = _between(no_trim, "sqA", "runB")
        assert len(e) == 1 and not e[0]["trimmed"]
        assert e[0]["reasons"][0]["reason"] == "collapse_len" and e[0]["gap_mm"] > 3

        # runB -> runC is 1.3 mm: under collapse_len, stitched through, no event at all
        assert _between(no_trim, "runB", "runC") == []
        # the colour change is always there
        cc = _between(no_trim, "runC", "sqD")
        assert cc and cc[0]["reasons"][0]["reason"] == "color_change" and cc[0]["trimmed"]

    def test_min_jump_stitch_length_overrides_collapse_len(self, tmp_path):
        base = _trims(_project(tmp_path, design(a_attrs=""), "a")[0])
        assert _between(base, "sqA", "runB")
        wide = _trims(_project(tmp_path, design(a_attrs='inkstitch:min_jump_stitch_length_mm="60"'), "b")[0])
        # a 31.8 mm gap under the element's own 60 mm limit: stitched through, no jump
        assert _between(wide, "sqA", "runB") == []

    def test_force_lock_stitches_jumps_a_short_gap(self, tmp_path):
        plain = _trims(_project(tmp_path, design(), "a")[0])
        assert _between(plain, "runB", "runC") == []
        forced = _trims(_project(tmp_path, design(b_attrs='inkstitch:force_lock_stitches="true"'), "b")[0])
        e = _between(forced, "runB", "runC")
        assert len(e) == 1 and e[0]["reasons"][0]["reason"] == "force_lock_stitches"

    def test_trim_command_is_named_as_a_command(self, tmp_path):
        proj, _ = _project(tmp_path, design(a_attrs=""), "a")
        r = _cli("commands", "attach", "--project", proj, "--id", "sqA", "--command", "trim")
        assert r.exit_code == 0, r.output
        e = _between(_trims(proj), "sqA", "runB")
        assert len(e) == 1 and e[0]["trimmed"]
        assert [x["reason"] for x in e[0]["reasons"]] == ["trim_command"]

    def test_stop_after(self, tmp_path):
        rep = _trims(_project(tmp_path, design(a_attrs='inkstitch:stop_after="true"'), "a")[0])
        e = _between(rep, "sqA", "runB")
        assert len(e) == 1 and "stop_after" in [x["reason"] for x in e[0]["reasons"]]
        assert "STOP" in e[0]["plan_commands"]


def test_without_a_source_runtime_the_error_says_how_to_get_one(tmp_path, monkeypatch):
    for k in ("INKSTITCH_SRC_PYTHON", "INKSTITCH_WARM_SOCKET", "INKSTITCH_WARM_REMOTE"):
        monkeypatch.delenv(k, raising=False)
    proj, _ = _project(tmp_path, design())
    r = _cli("preview", "trims", "--project", proj)
    assert r.exit_code != 0
    assert "INKSTITCH_SRC_PYTHON" in r.output and "setup_engine_source.sh" in r.output
