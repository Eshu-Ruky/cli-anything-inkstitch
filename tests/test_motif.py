"""P8-6 motif runs / fills and P8-7 fishbone satin.

Geometry tests run everywhere. The engine tests (CLAUDE.md rule 3) prove the
read contract: the manual stitch path these commands write is sewn node for
node, and only because of the attributes written (a control with them
removed sews something else).
"""

from __future__ import annotations

import csv
import io
import json
import math
import pathlib
import subprocess
import sys

import pytest
from lxml import etree

from cli_anything_inkstitch.embroidery import fishbone as FB
from cli_anything_inkstitch.embroidery import motif as M

PX = 96 / 25.4
ENGINE_SRC = pathlib.Path(__file__).parent.parent / "inkstitch"
INK = "{http://inkstitch.org/namespace}"


def _engine():
    from cli_anything_inkstitch.binary import discover
    return discover()


needs_engine = pytest.mark.skipif(_engine() is None, reason="Ink/Stitch binary not installed")
needs_source = pytest.mark.skipif(not (ENGINE_SRC / "lib" / "elements").exists(),
                                  reason="inkstitch source checkout not present")


def _cli(*args):
    r = subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "--json", *args],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr + r.stdout
    return json.loads(r.stdout)


def P(pts):
    return " ".join(("M" if i == 0 else "L") + f"{x * PX:.4f},{y * PX:.4f}"
                    for i, (x, y) in enumerate(pts))


def _svg(body: str, w=180, h=130) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'xmlns:inkstitch="http://inkstitch.org/namespace" width="{w}mm" height="{h}mm" '
            f'viewBox="0 0 {w * PX:.4f} {h * PX:.4f}"><metadata>'
            '<inkstitch:inkstitch_svg_version>4</inkstitch:inkstitch_svg_version></metadata>'
            f'<g id="layer1">{body}</g></svg>')


def _project(tmp_path, body):
    svg = tmp_path / "d.svg"
    svg.write_text(_svg(body))
    proj = tmp_path / "d.json"
    _cli("document", "open", "--svg", str(svg), "--project", str(proj))
    return proj, svg


def _leaf(x0=20, y0=40, length=50, half=6):
    a = [(x0 + length * i / 40, y0 - half * math.sin(math.pi * i / 40)) for i in range(41)]
    b = [(x0 + length * i / 40, y0 + half * math.sin(math.pi * i / 40)) for i in range(41)]
    return a, b


WAVE = [(20 + 60 * i / 40, 30 + 8 * math.sin(i / 5)) for i in range(41)]
CIRCLE = [(60 + 20 * math.cos(2 * math.pi * i / 96), 60 + 20 * math.sin(2 * math.pi * i / 96))
          for i in range(97)]


# ---------------------------------------------------------------- geometry

class TestMotifAlong:
    def test_whole_repeats_end_on_the_line_end(self):
        line = M.Line([(0, 0), (31, 0)])
        pts, st = M.motif_along(line, M.MOTIFS["wave"], 5, 2, max_stitch=3, min_stitch=0.5)
        assert st["copies"] == 6 and st["repeat"] == pytest.approx(31 / 6)
        assert list(pts[0]) == pytest.approx([0, 0]) and list(pts[-1]) == pytest.approx([31, 0], abs=1e-6)
        # the band is the asked width
        assert max(y for _, y in pts) - min(y for _, y in pts) == pytest.approx(2, abs=0.05)

    def test_two_pass_motif_returns_to_its_start(self):
        line = M.Line([(0, 0), (30, 0)])
        pts, _ = M.motif_along(line, M.MOTIFS["diamond"], 5, 3, max_stitch=10, min_stitch=0.5)
        assert list(pts[-1]) == pytest.approx(list(pts[0]), abs=1e-6)
        # no stitch runs along the middle of the chain: every stitch changes v
        assert all(abs(a[1] - b[1]) > 1e-6 for a, b in zip(pts, pts[1:]))

    def test_motif_bends_with_a_circle(self):
        """Every needle point stays in the band around the circle: the
        motif is bent along the line, not laid on as rigid copies (the
        engine's guided ripple tilts each copy by a whole repeat's turn)."""
        line = M.Line(CIRCLE, closed=True)
        pts, st = M.motif_along(line, M.MOTIFS["diamond"], 6, 4, max_stitch=2, min_stitch=0.3)
        r = [math.dist(p, (60, 60)) for p in pts]
        assert min(r) == pytest.approx(18, abs=0.15) and max(r) == pytest.approx(22, abs=0.15)
        # the diamonds' tips land on the circle
        assert st["copies"] == round(line.length / 6)

    def test_stitch_lengths_are_bounded(self):
        line = M.Line(WAVE)
        pts, _ = M.motif_along(line, M.MOTIFS["square"], 8, 6, max_stitch=3, min_stitch=0.5)
        seg = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
        assert max(seg) <= 3.0 + 1e-6 and min(seg) >= 0.5 - 1e-6

    def test_drawn_motif(self):
        m, length, width = M.motif_from_points([(10, 10), (12, 13), (14, 10)])
        assert length == pytest.approx(4) and width == pytest.approx(3)
        assert m.forward[0] == (0.0, 0.0) and list(m.forward[-1]) == pytest.approx([1.0, 0.0])


class TestMotifFill:
    def poly(self):
        from shapely.geometry import Point
        return Point(50, 50).buffer(30).difference(Point(50, 50).buffer(8))

    def test_stays_inside_and_covers_rows(self):
        poly = self.poly()
        chains, st = M.motif_fill(poly, M.MOTIFS["diamond"], 6, 4, row_spacing=4, angle_deg=20,
                                  stagger=0.0, max_stitch=3, min_stitch=0.5, travel_stitch=2.5,
                                  max_travel=30, edge=True)
        # travel along a curved edge is a chord of it: off by the sagitta,
        # 2.5 mm stitches on an 8 mm hole ~ 0.03 mm (the engine's own travel too)
        grown = poly.buffer(0.05)
        from shapely.geometry import LineString
        for ch in chains:
            assert grown.contains(LineString(ch)), "a stitch leaves the shape"
        assert st["pieces"] > 20
        # the edge run goes round both rings
        from shapely.geometry import Point
        on_hole = [p for ch in chains for p in ch if abs(Point(p).distance(Point(50, 50)) - 8) < 0.01]
        assert len(on_hole) > 10

    def test_long_travel_becomes_a_new_chain(self):
        from shapely.geometry import box
        poly = box(0, 0, 60, 40).difference(box(10, 5, 50, 40))   # a U
        few, _ = M.motif_fill(poly, M.MOTIFS["wave"], 5, 3, row_spacing=3, angle_deg=0,
                              stagger=0, max_stitch=3, min_stitch=0.5, travel_stitch=2.5,
                              max_travel=200, edge=False)
        many, _ = M.motif_fill(poly, M.MOTIFS["wave"], 5, 3, row_spacing=3, angle_deg=0,
                               stagger=0, max_stitch=3, min_stitch=0.5, travel_stitch=2.5,
                               max_travel=2, edge=False)
        assert len(few) < len(many)


class TestFishboneGeometry:
    def test_returns_lie_on_the_next_stitch(self):
        """The construction's point: each move back to the edge lies on the
        next stitch, so it is hidden under it (a straight, even band)."""
        a = [(0, 0), (60, 0)]
        b = [(0, 10), (60, 10)]
        pts, st = FB.fishbone(FB.Column(a, b), spacing=0.5, angle_deg=40)
        assert st["angle_deg"] == pytest.approx(40)
        # stitches E_k -> P_k -> E_k+1 -> P_k+1: P_k on segment E_k+1 -> P_k+1
        mids = list(range(40, len(pts) - 40, 2))    # away from the ramped square ends
        for i in mids:
            p1, e2, p2 = pts[i + 1], pts[i + 2], pts[i + 3]
            d = _seg_dist(p1, e2, p2)
            assert d < 1e-6, f"return stitch {i} is off the next stitch by {d}"
        # the overlap past the centre matches tan(angle) = spacing / (2 overlap)
        assert st["overlap"] == pytest.approx(0.5 / (2 * math.tan(math.radians(40))))

    def test_stitches_alternate_sides_and_cross_the_centre(self):
        a, b = _leaf()
        pts, _ = FB.fishbone(FB.Column(a, b), spacing=0.4, angle_deg=35)
        ys = [y for _, y in pts]
        assert min(ys) < 34.5 and max(ys) > 45.5
        moves = list(zip(pts, pts[1:]))
        cross = [(p[1] - 40) * (q[1] - 40) < 0 for p, q in moves]
        # edge -> past the centre crosses it; the hidden return never does
        assert sum(cross[0::2]) > 0.9 * len(cross[0::2])
        assert sum(cross[1::2]) < 0.05 * len(cross[1::2])

    def test_reversed_rail_is_turned_round(self):
        a, b = _leaf()
        p1, _ = FB.fishbone(FB.Column(a, b), spacing=0.5, angle_deg=40)
        p2, _ = FB.fishbone(FB.Column(a, b[::-1]), spacing=0.5, angle_deg=40)
        assert [c for p in p1 for c in p] == pytest.approx([c for p in p2 for c in p])

    def test_rails_and_rungs_the_engine_way(self):
        rail_a = {"nodes": [(0, 0), (50, 0)], "pts": [(0, 0), (50, 0)]}
        rail_b = {"nodes": [(0, 10), (50, 10)], "pts": [(0, 10), (50, 10)]}
        rung = {"nodes": [(20, -1), (30, 11)], "pts": [(20, -1), (30, 11)]}
        ra, rb, rungs = FB.rails_and_rungs([rail_a, rung, rail_b])
        assert ra == rail_a["pts"] and rb == rail_b["pts"] and rungs == [rung["pts"]]
        col = FB.Column(ra, rb, rungs)
        # the rung moves the pairing: at the rung, rail A ~20 pairs with rail B ~30
        a_pt, b_pt = col.pair(1.0)
        assert a_pt[0] == pytest.approx(20.8, abs=0.3) and b_pt[0] == pytest.approx(29.2, abs=0.3)


def _seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.dist(p, (a[0] + dx * t, a[1] + dy * t))


# ------------------------------------------------------------ the CLI layer

class TestCommands:
    def test_run_keeps_its_source_and_reruns_from_it(self, tmp_path):
        proj, svg = _project(tmp_path, f'<path id="w" style="fill:none;stroke:#a00" d="{P(WAVE)}"/>')
        r1 = _cli("motif", "run", "--project", str(proj), "--ids", "w", "--motif", "zigzag")
        el = etree.parse(str(svg)).getroot().find(".//*[@id='w']")
        assert el.get(f"{INK}stroke_method") == "manual_stitch"
        assert el.get(f"{INK}force_lock_stitches") == "true"
        assert json.loads(el.get("data-cli-source"))["d"].startswith("M")
        r2 = _cli("motif", "run", "--project", str(proj), "--ids", "w", "--motif", "zigzag")
        assert r1["elements"][0]["copies"] == r2["elements"][0]["copies"]
        _cli("session", "undo", "--project", str(proj))
        _cli("session", "undo", "--project", str(proj))
        el = etree.parse(str(svg)).getroot().find(".//*[@id='w']")
        assert el.get(f"{INK}stroke_method") is None and el.get("data-cli-source") is None

    def test_fill_group_and_trims(self, tmp_path):
        outer = [(60 + 30 * math.cos(2 * math.pi * i / 96), 60 + 20 * math.sin(2 * math.pi * i / 96))
                 for i in range(96)]
        proj, svg = _project(tmp_path, f'<path id="f" style="fill:#0a0" d="{P(outer)} Z"/>')
        r = _cli("motif", "fill", "--project", str(proj), "--ids", "f", "--motif", "lens")
        g = etree.parse(str(svg)).getroot().find(".//*[@id='f_motif']")
        paths = list(g)
        assert r["elements"][0]["paths"] == len(paths) >= 1
        assert etree.parse(str(svg)).getroot().find(".//*[@id='f']") is None
        trims = [p.get(f"{INK}trim_after") for p in paths]
        assert trims == ["true"] * (len(paths) - 1) + [None]
        # redo from the group
        _cli("motif", "fill", "--project", str(proj), "--ids", "f_motif", "--motif", "wave")

    def test_fishbone_needs_a_satin(self, tmp_path):
        proj, _ = _project(tmp_path, f'<path id="w" style="fill:none;stroke:#a00" d="{P(WAVE)}"/>')
        r = _cli("fishbone", "apply", "--project", str(proj), "--ids", "w")
        assert r["skipped"][0]["reason"] == "not a satin column"


@needs_source
def test_written_params_are_the_engines():
    """Every attribute written is in the mined read contract (rule 2)."""
    from cli_anything_inkstitch.commands.motif import MANUAL
    from cli_anything_inkstitch.schema.extract import extract_schema
    st = extract_schema(ENGINE_SRC)["stitch_types"]["manual_stitch"]["params"]
    assert "manual_stitch" in st["stroke_method"]["options"]
    for k in [*MANUAL, "bean_stitch_repeats", "trim_after"]:
        assert k in st, k


# ---------------------------------------------------------------- the engine

def _stitches(svg_path) -> list[tuple[str, float, float]]:
    from cli_anything_inkstitch.binary import run_extension_full
    data, _ = run_extension_full(_engine(), "output", str(svg_path), args={"format": "csv"},
                                 capture_stdout=True)
    rows = []
    for r in csv.reader(io.StringIO(data.decode("utf-8"))):
        if r and r[0] == "*":
            rows.append((r[2], float(r[3]) / 10, float(r[4]) / 10))
    return rows


def _node_steps(svg_path, elem_id):
    """mm steps between the nodes of each subpath of a manual stitch path."""
    from cli_anything_inkstitch.commands.motif import subpaths
    el = etree.parse(str(svg_path)).getroot().find(f".//*[@id='{elem_id}']")
    out = []
    for sp in subpaths(el.get("d")):
        n = sp["nodes"]
        out.append([((b[0] - a[0]) / PX, (b[1] - a[1]) / PX) for a, b in zip(n, n[1:])])
    return out


def _contains_run(steps, sewn, tol=0.02) -> bool:
    """Is the step sequence a contiguous run of the sewn stitches' steps?"""
    st = [(b[1] - a[1], b[2] - a[2]) for a, b in zip(sewn, sewn[1:])]
    n = len(steps)
    for i in range(len(st) - n + 1):
        if all(abs(st[i + j][0] - steps[j][0]) < tol and abs(st[i + j][1] - steps[j][1]) < tol
               for j in range(n)):
            return True
    return False


@needs_engine
class TestThroughTheEngine:
    def test_motif_run_is_sewn_node_for_node(self, tmp_path):
        proj, svg = _project(tmp_path, f'<path id="w" style="fill:none;stroke:#a00" d="{P(WAVE)}"/>')
        _cli("motif", "run", "--project", str(proj), "--ids", "w", "--motif", "loop",
             "--length-mm", "6", "--width-mm", "5")
        steps = _node_steps(svg, "w")[0]
        sewn = [s for s in _stitches(svg) if s[0] == "STITCH"]
        assert _contains_run(steps, sewn), "the engine did not sew the motif's nodes"
        # control: the same path without stroke_method is resampled as a running stitch
        root = etree.parse(str(svg)).getroot()
        el = root.find(".//*[@id='w']")
        del el.attrib[f"{INK}stroke_method"]
        ctrl = tmp_path / "ctrl.svg"
        ctrl.write_bytes(etree.tostring(root))
        sewn2 = [s for s in _stitches(ctrl) if s[0] == "STITCH"]
        assert not _contains_run(steps, sewn2)

    def test_force_lock_stitches_ties_the_motif(self, tmp_path):
        proj, svg = _project(tmp_path, f'<path id="w" style="fill:none;stroke:#a00" d="{P(WAVE)}"/>')
        _cli("motif", "run", "--project", str(proj), "--ids", "w", "--motif", "zigzag")
        nodes = sum(len(s) + 1 for s in _node_steps(svg, "w"))
        with_ties = len([s for s in _stitches(svg) if s[0] == "STITCH"])
        root = etree.parse(str(svg)).getroot()
        del root.find(".//*[@id='w']").attrib[f"{INK}force_lock_stitches"]
        ctrl = tmp_path / "ctrl.svg"
        ctrl.write_bytes(etree.tostring(root))
        without = len([s for s in _stitches(ctrl) if s[0] == "STITCH"])
        assert without <= nodes + 1 < with_ties

    def test_motif_fill_trims_between_chains(self, tmp_path):
        from shapely.geometry import box
        u = box(10, 10, 70, 50).difference(box(20, 15, 60, 50))
        ring = list(u.exterior.coords)
        proj, svg = _project(tmp_path, f'<path id="f" style="fill:#0a0" d="{P(ring)} Z"/>')
        r = _cli("motif", "fill", "--project", str(proj), "--ids", "f", "--motif", "wave",
                 "--max-travel-mm", "2", "--no-edge")
        chains = r["elements"][0]["paths"]
        assert chains >= 2
        rows = _stitches(svg)
        assert sum(1 for s in rows if s[0] == "TRIM") == chains - 1
        sewn = [s for s in rows if s[0] == "STITCH"]
        g = etree.parse(str(svg)).getroot().find(".//*[@id='f_motif']")
        for p in g:
            assert _contains_run(_node_steps(svg, p.get("id"))[0], sewn)

    def test_fishbone_replaces_the_satin_plan(self, tmp_path):
        a, b = _leaf(half=5)
        body = (f'<path id="s" style="fill:none;stroke:#070" inkstitch:satin_column="true" '
                f'd="{P(a)} {P(b)}"/>')
        proj, svg = _project(tmp_path, body)
        satin = [s for s in _stitches(svg) if s[0] == "STITCH"]
        r = _cli("fishbone", "apply", "--project", str(proj), "--ids", "s", "--no-underlay")
        fish = [s for s in _stitches(svg) if s[0] == "STITCH"]
        steps = _node_steps(svg, "s")[0]
        assert _contains_run(steps, fish)
        assert not _contains_run(steps[:40], satin)

        def longest(seq):
            return max(math.dist(p[1:], q[1:]) for p, q in zip(seq, seq[1:]))
        # a satin stitch spans the whole 10 mm; a fishbone stitch a bit over half
        assert longest(satin) > 9.5
        assert longest(fish) == pytest.approx(r["elements"][0]["longest_stitch_mm"], abs=0.05)
        assert longest(fish) < 0.85 * longest(satin)
