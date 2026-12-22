"""svg/units.py `_polylines_intersect` (numpy, box-filtered) must give exactly the answer of
`_polylines_intersect_py` (the plain double loop it replaced), and `satin_rail_indices` the same
rails, including the touching cases the engine's shapely `intersects` counts: a rung ending on a
rail, a rung through a rail's vertex, collinear overlaps and zero-length segments."""
import random

import pytest

np = pytest.importorskip("numpy")

from cli_anything_inkstitch.svg import units  # noqa: E402


def _old_rail_indices(lines):
    """satin_rail_indices as it was before the speed-up (ordered pairs, plain loop)."""
    import math
    lines = [list(pl) for pl in lines]
    n = len(lines)
    if n <= 2:
        return list(range(n))
    counts = [sum(units._polylines_intersect_py(lines[i], lines[j]) for j in range(n) if j != i)
              for i in range(n)]
    length = [sum(math.dist(p, q) for p, q in zip(pl, pl[1:])) for pl in lines]
    if n == 3:
        rails = [i for i in range(n) if counts[i] == 1 and length[i] > 0.1]
    else:
        rails = [i for i in range(n) if counts[i] > 2 and length[i] > 0.1]
    if len(rails) != 2:
        rails = sorted(range(n), key=lambda i: -length[i])[:2]
    return sorted(rails)


CASES = [
    ([(0, 0), (10, 0)], [(5, -1), (5, 1)]),            # plain crossing
    ([(0, 0), (10, 0)], [(5, 0), (5, 3)]),             # rung ends on the rail
    ([(0, 0), (5, 0), (10, 0)], [(5, -2), (5, 2)]),    # rung through the rail's vertex
    ([(0, 0), (10, 0)], [(4, 0), (12, 0)]),            # collinear overlap
    ([(0, 0), (10, 0)], [(11, 0), (12, 0)]),           # collinear, apart
    ([(0, 0), (10, 0)], [(10, 0), (12, 5)]),           # shared end point
    ([(0, 0), (10, 0)], [(10.0005, 0), (12, 5)]),      # 0.0005 px apart (inside the box margin)
    ([(0, 0), (10, 0)], [(10.01, 0), (12, 5)]),        # 0.01 px apart
    ([(3, 3), (3, 3)], [(3, 3), (3, 3)]),              # zero-length segments on each other
    ([(0, 0), (0, 0), (10, 0)], [(0, 0), (1, 1)]),     # repeated point
    ([(0, 0)], [(0, 0), (1, 1)]),                      # a single point is no line
    ([(0, 0), (10, 10)], [(0, 10), (10, 0)]),          # X
    ([(0, 0), (10, 10)], [(0, 1), (10, 11)]),          # parallel
]


@pytest.mark.parametrize("a,b", CASES)
def test_fast_matches_loop_on_edge_cases(a, b):
    assert units._polylines_intersect(a, b) == units._polylines_intersect_py(a, b)
    assert units._polylines_intersect(b, a) == units._polylines_intersect_py(b, a)


def test_fast_matches_loop_on_random_polylines():
    rng = random.Random(7)
    for _ in range(3000):
        def line():
            k = rng.randint(1, 8)
            # a coarse grid makes touching, collinear and shared-vertex cases common
            if rng.random() < 0.5:
                return [(rng.randint(0, 6), rng.randint(0, 6)) for _ in range(k)]
            return [(rng.uniform(0, 600), rng.uniform(0, 600)) for _ in range(k)]
        a, b = line(), line()
        assert units._polylines_intersect(a, b) == units._polylines_intersect_py(a, b), (a, b)


def _satin(rng, n_rungs, wiggle):
    """Two flattened rails of a curved column plus straight rungs across them."""
    import math
    pts = 120
    left = [(i * 2.0, 50 + 20 * math.sin(i / 9) + rng.uniform(-wiggle, wiggle)) for i in range(pts)]
    right = [(x, y + 8 + rng.uniform(-wiggle, wiggle)) for x, y in left]
    rungs = []
    for _ in range(n_rungs):
        k = rng.randrange(pts)
        x, y = left[k]
        rungs.append([(x + rng.uniform(-1, 1), y - 2), (x + rng.uniform(-1, 1), y + 10)])
    lines = [left, right] + rungs
    rng.shuffle(lines)
    return lines


def test_rail_choice_unchanged_on_satins():
    rng = random.Random(11)
    for _ in range(60):
        lines = _satin(rng, rng.randint(0, 6), rng.choice([0, 0.5, 3]))
        assert units.satin_rail_indices(lines) == _old_rail_indices(lines)


def test_rail_choice_is_fast_on_a_long_column():
    """A 1200-point pair of rails with 12 rungs: the double loop took seconds."""
    import time
    rng = random.Random(3)
    lines = _satin(rng, 12, 0.5)
    lines = [pl * 1 for pl in lines]
    big = [[(x + k * 240.0, y) for k in range(10) for x, y in lines[i]] if len(lines[i]) > 2 else lines[i]
           for i in range(len(lines))]
    started = time.perf_counter()
    units.satin_rail_indices(big)
    assert time.perf_counter() - started < 2.0
