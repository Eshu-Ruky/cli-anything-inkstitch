"""shapes_plan.plan_artwork: the plan behind `tools shapes-to-satin`, from outlines alone (M-5b)."""

import pytest

pytest.importorskip("cli_anything_inkstitch.planner.art_columns")
from cli_anything_inkstitch.embroidery.shapes_plan import PlanOptions, plan_artwork  # noqa: E402


def _bar(x, w, h=20.0, y=0.0):
    n = int(h)
    return [[(x, y + k * h / n) for k in range(n + 1)] + [(x + w, y + h - k * h / n) for k in range(n + 1)]]


RED, BLUE = "#c01020", "#1040a0"


def test_a_plan_needs_no_project():
    plan = plan_artwork([("a", RED, _bar(0, 3)), ("b", BLUE, _bar(10, 3)), ("c", RED, _bar(20, 3))])
    assert plan.ids == ["a", "b", "c"] and plan.fill_of == [False] * 3
    assert all(lt.ok and len(lt.columns) == 1 for lt in plan.planned)
    assert plan.order == [0, 2, 1]                      # one block per thread
    assert set(plan.one_pass) == {0, 1, 2}


def test_the_options_reach_the_plan():
    shapes = [("a", RED, _bar(0, 3)), ("b", BLUE, _bar(10, 3)), ("c", RED, _bar(20, 3))]
    assert plan_artwork(shapes, PlanOptions(keep_order=True)).order == [0, 1, 2]
    assert not plan_artwork(shapes, PlanOptions(one_pass=False)).one_pass
    assert plan_artwork(shapes, PlanOptions(max_colors=1)).thread_of == [plan_artwork(
        shapes, PlanOptions(max_colors=1)).thread_of[0]] * 3


def test_duplicates_overrides_and_runs():
    shapes = [("under", BLUE, _bar(0, 3)), ("top", RED, _bar(0, 3)), ("fill", RED, _bar(10, 3)),
              ("hair", RED, _bar(20, 0.3))]
    plan = plan_artwork(shapes, overrides={"fill": {"stitch": "fill"}})
    assert plan.ids == ["top", "fill", "hair"] and plan.dropped == [0] and plan.kept == [1, 2, 3]
    assert plan.fill_of == [False, True, True]
    assert plan.run_of[1] is None and len(plan.run_of[2]) >= 2
    by_hash = plan_artwork(shapes, overrides={f"sha:{plan.hashes[0]}": {"stitch": "fill"}})
    assert by_hash.fill_of[0]
