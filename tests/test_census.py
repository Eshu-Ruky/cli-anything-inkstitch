"""P9-2j: letter census with a per-letter ratchet (regress/census.py, `regress census`).

Pinned here:
* the fault measures on known-answer controls (a bar that covers its outline exactly, one that spills
  over, two stacked bars, a fill fallback);
* the ratchet: a letter that gets worse fails and is named; one that gets better moves the baseline;
  --update never takes a worse letter unless --accept-worse;
* the census of the repo's own fixture fonts (always present) matches the committed baseline: no
  letter is worse than it was recorded.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.cli import root

try:
    import fontTools  # noqa: F401
    import scipy  # noqa: F401
    import svgelements  # noqa: F401
    HAVE = True
except ImportError:
    HAVE = False
needs_planner = pytest.mark.skipif(not HAVE, reason="planner deps missing")


def _letter(columns, outline, ok=True):
    from cli_anything_inkstitch.trace.glyph_columns import PlannedColumn, PlannedLetter
    return PlannedLetter("x", [PlannedColumn(L, R) for L, R in columns], outline, ok)


class TestFaultControls:
    BAR = [[(0.0, 0.0), (2.0, 0.0), (2.0, 10.0), (0.0, 10.0)]]

    def test_a_bar_that_covers_its_outline(self):
        from cli_anything_inkstitch.regress.census import letter_faults
        f = letter_faults(_letter([([(0, 0), (0, 5), (0, 10)], [(2, 0), (2, 5), (2, 10)])], self.BAR))
        assert f == {"filled": 0, "folds": 0, "pinch_clusters": 0, "bare_pct": 0.0, "off_pct": 0.0, "piled": 0.0, "seams": 0,
                     "fans": 0, "travel_mm": 0.0, "micro": 0, "columns": 1}

    def test_half_bare_and_spilling(self):
        from cli_anything_inkstitch.regress.census import letter_faults
        # covers x 1..3 over a 0..2 outline: half the glyph bare, 10 mm2 of 20 off the letter
        f = letter_faults(_letter([([(1, 0), (1, 10)], [(3, 0), (3, 10)])], self.BAR))
        assert f["bare_pct"] == pytest.approx(50.0) and f["off_pct"] == pytest.approx(50.0)

    def test_stacked_bars_pile(self):
        from cli_anything_inkstitch.regress.census import letter_faults
        a = ([(0, 0), (0, 10)], [(2, 0), (2, 10)])
        f = letter_faults(_letter([a, a], self.BAR))
        assert f["piled"] == pytest.approx(5.0)      # 20 mm2 over 2 x 2 mm squares

    def test_a_fill_fallback(self):
        from cli_anything_inkstitch.regress.census import letter_faults
        f = letter_faults(_letter([], self.BAR, ok=False))
        assert f["filled"] == 1 and f["folds"] is None and f["fill_reason"] == "error"


def _doc(**faults):
    base = {"filled": 0, "folds": 0, "bare_pct": 1.0, "off_pct": 0.5, "piled": 0.0, "seams": 0, "fans": 0,
            "travel_mm": 0.0, "columns": 2}
    return {"fonts": {"F.ttf": {"8": {"A": {**base, **faults}}}}, "missing": []}


class TestRatchet:
    def test_worse_is_named(self):
        from cli_anything_inkstitch.regress.census import compare
        res = compare(_doc(), _doc(folds=3))
        assert not res["ok"]
        assert res["worse"] == [{"font": "F.ttf", "size": "8", "char": "A", "faults": ["folds"],
                                 "was": {"folds": 0}, "now": {"folds": 3}}]

    def test_noise_within_slack_is_not_worse(self):
        from cli_anything_inkstitch.regress.census import compare
        assert compare(_doc(), _doc(bare_pct=1.3))["ok"]
        assert not compare(_doc(), _doc(bare_pct=1.6))["ok"]

    def test_falling_back_to_fill_is_worse(self):
        from cli_anything_inkstitch.regress.census import compare
        filled = {"filled": 1, "folds": None, "bare_pct": None, "off_pct": None, "piled": None, "seams": None,
                  "fans": None, "travel_mm": None, "columns": 0}
        new = {"fonts": {"F.ttf": {"8": {"A": filled}}}}
        assert compare(_doc(), new)["worse"][0]["faults"] == ["filled"]
        assert compare(new, _doc())["better"][0]["faults"] == ["filled"]

    def test_update_takes_better_and_keeps_worse(self):
        from cli_anything_inkstitch.regress.census import ratchet
        base = _doc(folds=2)
        assert ratchet(base, _doc(folds=0))["fonts"]["F.ttf"]["8"]["A"]["folds"] == 0
        assert ratchet(base, _doc(folds=5))["fonts"]["F.ttf"]["8"]["A"]["folds"] == 2
        assert ratchet(base, _doc(folds=5), accept_worse=True)["fonts"]["F.ttf"]["8"]["A"]["folds"] == 5

    def test_one_letter_per_line(self, tmp_path):
        from cli_anything_inkstitch.regress.census import load, save
        p = tmp_path / "b.json"
        save(_doc(), p)
        assert load(p)["fonts"] == _doc()["fonts"]
        assert any(line.strip().startswith('"A": {') for line in p.read_text().splitlines())


class TestMicro:
    def test_a_short_stub_counts(self):
        from cli_anything_inkstitch.regress.census import letter_faults
        bar = ([(0, 0), (0, 10)], [(2, 0), (2, 10)])
        stub = ([(3, 0), (3, 0.3)], [(3.3, 0), (3.3, 0.3)])
        outline = [[(0, 0), (2, 0), (2, 10), (0, 10)], [(3, 0), (3.3, 0), (3.3, 0.3), (3, 0.3)]]
        assert letter_faults(_letter([bar, stub], outline))["micro"] == 1
        assert letter_faults(_letter([bar], outline[:1]))["micro"] == 0


class TestJoinedFoldGate:
    def test_a_joined_letter_that_folds_fails_whatever_the_baseline(self):
        from cli_anything_inkstitch.regress.census import compare
        base = _doc(folds=3)
        assert compare(base, _doc(folds=3))["ok"]
        res = compare(base, _doc(folds=3, joined=1))
        assert not res["ok"] and res["worse"][0]["faults"] == ["joined_folds"]
        assert compare(base, _doc(folds=0, joined=1))["ok"]


class TestEnvelope:
    def test_worst_of_each_and_what_moved(self):
        from cli_anything_inkstitch.regress.census import envelope
        a = _doc(folds=1)["fonts"]["F.ttf"]["8"]["A"]
        b = _doc(folds=9, travel_mm=2.0)["fonts"]["F.ttf"]["8"]["A"]
        e = envelope([a, b, a])
        assert e["folds"] == 9 and e["travel_mm"] == 2.0 and e["bare_pct"] == 1.0
        assert e["unstable"] == ["folds", "travel_mm"]
        assert "unstable" not in envelope([a, a])

    def test_a_run_inside_the_envelope_is_not_worse(self):
        """CI planned Lora "X" 15 mm with 1 fold where this machine plans 9; both are in its envelope."""
        from cli_anything_inkstitch.regress.census import compare
        base = _doc(folds=9)
        base["fonts"]["F.ttf"]["8"]["A"]["unstable"] = ["folds"]
        assert compare(base, _doc(folds=1))["ok"] and compare(base, _doc(folds=9))["ok"]
        assert not compare(base, _doc(folds=10))["ok"]

    def test_one_jittered_plan_fills_the_envelope_keeps_satin_measures(self):
        from cli_anything_inkstitch.regress.census import compare, envelope
        filled = {"filled": 1, "folds": None, "bare_pct": None, "off_pct": None, "piled": None, "seams": None,
                  "fans": None, "travel_mm": None, "columns": 0}
        sat = _doc(folds=2)["fonts"]["F.ttf"]["8"]["A"]
        e = envelope([sat, filled])
        assert e["filled"] == 1 and e["folds"] == 2
        base = {"fonts": {"F.ttf": {"8": {"A": e}}}}
        assert compare(base, _doc(folds=2))["ok"]
        assert not compare(base, _doc(folds=3))["ok"]

    @needs_planner
    def test_the_nudge_scales_the_outline_and_is_undone(self):
        from cli_anything_inkstitch.planner import columns as col
        from cli_anything_inkstitch.regress.census import _nudged, find_font
        font = find_font("Lato-Regular.ttf")
        before = col.glyph_outline(font, "H", 8.0)[0]
        with _nudged(1e-3):
            during = col.glyph_outline(font, "H", 8.0)[0]
        after = col.glyph_outline(font, "H", 8.0)[0]
        assert (during[0] == before[0] * (1 + 1e-3)).all()
        assert (after[0] == before[0]).all()


@needs_planner
class TestCommand:
    def test_update_then_check(self, tmp_path):
        base = tmp_path / "base.json"
        args = ["regress", "census", "--fonts", "Lato-Regular.ttf", "--sizes", "8", "--chars", "AB",
                "--baseline", str(base)]
        r = CliRunner().invoke(root, args + ["--update"], catch_exceptions=False)
        assert r.exit_code == 0, r.output
        doc = json.loads(base.read_text())
        assert set(doc["fonts"]["Lato-Regular.ttf"]["8"]) == {"A", "B"}
        assert CliRunner().invoke(root, args, catch_exceptions=False).exit_code == 0
        # a baseline that recorded "A" better than it plans now: the run fails and names it
        doc["fonts"]["Lato-Regular.ttf"]["8"]["A"]["bare_pct"] = -5.0
        base.write_text(json.dumps(doc))
        r = CliRunner().invoke(root, ["--json"] + args, catch_exceptions=False)
        assert r.exit_code == 1
        res = json.loads(r.output)
        assert [(w["char"], w["faults"]) for w in res["worse"]] == [("A", ["bare_pct"])]


@needs_planner
class TestCensusOfOwnFonts:
    """The fixture fonts ship with the repo, so this runs everywhere: every letter of them, at both
    census sizes, is no worse than the committed ratchet file."""

    @pytest.mark.slow
    def test_no_letter_got_worse(self):
        from cli_anything_inkstitch.regress import census as K
        own = tuple(f for f in K.FONTS if (K._REPO_FONTS / f).exists())
        assert own, "fixture fonts missing"
        base = K.load()
        assert all(f in base["fonts"] for f in own), "baseline lacks a fixture font: run regress census --update"
        res = K.compare(base, K.run_census(fonts=own))
        assert res["ok"], K.format_report(res)
        assert not res["new"]


@needs_planner
def test_worker_processes_give_the_same_census_as_planning_in_turn():
    """run_census(jobs=N) plans each font and size in its own process; the result must be the one
    planning in turn gives, plans included, in the same order."""
    import numpy as np
    from cli_anything_inkstitch.regress import census as K
    kw = dict(fonts=("Lato-Regular.ttf", "Lato-Black.ttf"), sizes=(8.0, 15.0), chars="Bo6", keep_plans=True)
    one, two = K.run_census(jobs=1, **kw), K.run_census(jobs=2, **kw)
    assert list(one["fonts"]) == list(two["fonts"])

    def same(a, b):
        if isinstance(a, dict):
            return list(a) == list(b) and all(same(a[k], b[k]) for k in a)
        if isinstance(a, (list, tuple)):
            return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
        if isinstance(a, np.ndarray):
            return np.array_equal(a, b)
        return a == b
    assert same(one, two)
