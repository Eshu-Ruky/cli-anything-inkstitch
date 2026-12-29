"""`document import-design`: the browser editor's design file -> Ink/Stitch elements.

Engine-backed tests read the sewn stitches back and compare them with the numbers in the
design (CLAUDE.md rule 3); the measuring helpers are pinned on known answers first (rule 4a).
"""
from __future__ import annotations

import json
import math
import pathlib
import random
from collections import Counter

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import design_import as di

needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
INK = "{http://inkstitch.org/namespace}"


def obj(oid, kind, geometry, *, params=None, advanced=None, thread="red", **more):
    return {"id": oid, "name": oid, "type": kind, "thread": thread, "visible": True, "locked": False,
            "geometry": geometry, "params": params or {}, "advanced": advanced or {}, **more}


def box(x, y, w, h):
    return {"kind": "polygon", "points": [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]}


def line(*pts):
    return {"kind": "polyline", "points": [list(p) for p in pts]}


def bar(x, y, length, width):
    return {"kind": "satin", "rungs": "auto", "railA": line((x, y), (x + length, y)),
            "railB": line((x, y + width), (x + length, y + width))}


def design(*objects, **more):
    return {"format": "tatami-project", "version": 1, "name": "t", "units": "mm",
            "hoop": {"id": "100x100", "width": 1000, "height": 1000}, "fabricPreset": "cotton-twill",
            "threads": [{"id": "red", "name": "Red", "hex": "#c02020", "chartCode": None},
                        {"id": "blue", "name": "Blue", "hex": "#2040c0", "chartCode": None}],
            "objects": list(objects), **more}


def built(*objects, **more):
    tree, report = di.build(design(*objects, **more))
    return {e.get("id"): e for e in tree.getroot().iter() if e.get("id")}, report


def run(tmp_path, d, *flags, ok=True):
    src = tmp_path / "d.tatami.json"
    src.write_text(json.dumps(d))
    res = CliRunner().invoke(root, ["--json", "document", "import-design", "--project", str(tmp_path / "p.json"),
                                    "--design", str(src), "--force", *flags])
    assert (res.exit_code == 0) is ok, res.output
    return json.loads(res.output) if ok else res.output


def sew(tmp_path, d, *flags, fmt="pes"):
    """[(x mm, y mm, command)] the engine makes for this design, and the thread colours."""
    from cli_anything_inkstitch.engine_output import read_machine_file
    run(tmp_path, d, *flags)
    out = tmp_path / f"d.{fmt}"
    res = CliRunner().invoke(root, ["--json", "--project", str(tmp_path / "p.json"), "export", "file",
                                    "--format", fmt, "--out", str(out)])
    assert res.exit_code == 0, res.output
    pattern = read_machine_file(str(out))
    return [(x / 10, y / 10, c & 0xFF) for x, y, c in pattern.stitches], [t.hex_color() for t in pattern.threadlist]


def stitches(sewn):
    return [(a, b) for a, b in zip(sewn, sewn[1:]) if a[2] == 0 and b[2] == 0]


def main_angle(sewn):
    """Direction of most of the thread, degrees counter-clockwise as seen (y runs down)."""
    share = Counter()
    for a, b in stitches(sewn):
        d = math.dist(a[:2], b[:2])
        if d > 1:
            share[round(math.degrees(math.atan2(a[1] - b[1], b[0] - a[0])) % 180) % 180] += d
    return share.most_common(1)[0][0]


def test_main_angle_on_known_lines():
    assert main_angle([(0, 0, 0), (10, 0, 0)]) == 0
    assert main_angle([(0, 0, 0), (0, 10, 0)]) == 90
    assert main_angle([(0, 0, 0), (10, -10, 0)]) == 45      # up and to the right


class TestReading:
    def test_wrong_files_are_named(self, tmp_path):
        assert "format" in run(tmp_path, {"objects": []}, ok=False)
        assert "version 2" in run(tmp_path, {**design(), "version": 2}, ok=False)
        assert "nothing to sew" in run(tmp_path, design(), ok=False)
        assert "damaged" in run(tmp_path, design(obj("a", "run", {"kind": "polygon"})), ok=False)

    def test_old_format_name_still_reads(self):
        d = {**design(obj("a", "run", line((0, 0), (100, 0)))), "format": "stitchbuddy-project"}
        assert di.read_design(json.dumps(d))["version"] == 1

    def test_place_and_size(self):
        els, _ = built(obj("a", "run", line((-500, -500), (0, 0))))
        x0, y0, x1, y1 = (float(v) for v in els["a"].get("d").replace("M", " ").replace("L", " ")
                          .replace(",", " ").split())
        assert (x0, y0) == (0, 0)                           # the hoop's corner
        assert x1 == pytest.approx(50 * 96 / 25.4, abs=0.01) and y1 == x1

    def test_hidden_objects_are_not_sewn(self):
        _, report = built({**obj("a", "run", line((0, 0), (100, 0))), "visible": False},
                          obj("b", "run", line((0, 0), (100, 0))))
        assert [o["id"] for o in report["objects"]] == ["b"]

    def test_same_or_odd_ids_stay_apart(self):
        els, _ = built(obj("it's", "run", line((0, 0), (100, 0))), obj("it s", "run", line((0, 9), (100, 9))),
                       obj("7", "run", line((0, 20), (100, 20))))
        assert {"it_s", "it_s_2", "o_7"} <= set(els)

    def test_trim_and_stop_land_on_the_element_before(self):
        els, _ = built(obj("a", "run", line((0, 0), (100, 0))),
                       obj("b", "run", line((0, 9), (100, 9)), advanced={"stopBefore": True}))
        assert els["a"].get(INK + "stop_after") == "true"
        assert els["b"].get(INK + "stop_after") is None

    def test_ties(self):
        for (a, b), want in di.TIES.items():
            els, _ = built(obj("a", "run", line((0, 0), (100, 0)), advanced={"tieIn": a, "tieOff": b}))
            assert (els["a"].get(INK + "ties") or "0") == want

    def test_remove_hidden_cuts_the_fill_below(self):
        els, _ = built(obj("low", "tatami", box(-200, -200, 400, 400)),
                       obj("top", "tatami", box(-100, -100, 200, 200), thread="blue"), removeHidden=True)
        assert els["low"].get("d").count("M") == 2 and els["top"].get("d").count("M") == 1

    def test_fabrics_name_ours(self):
        from cli_anything_inkstitch.commands.tools import FABRICS
        assert {v[0] for v in di.FABRICS.values()} <= set(FABRICS)


class TestNothingSilent:
    MOTIF = obj("m", "tatami", box(-100, -100, 200, 200), params={"fillPattern": "motif"})
    SEWN = [0, 0, 0, 20, 0, 0, 40, 10, 0, 0, 0, 2, 100, 100, 1, 120, 100, 0]

    def test_a_stitch_without_an_equal_stops_and_is_named(self, tmp_path):
        assert "motif fill" in run(tmp_path, design(self.MOTIF), ok=False)
        assert not (tmp_path / "p.json").exists()

    @pytest.mark.parametrize("params, why", [
        ({"fadeTo": 12}, "fade"), ({"texture": "diamond"}, "diamond texture"), ({"randomShift": True}, "random")])
    def test_fill_settings(self, params, why):
        _, report = built(obj("f", "tatami", box(0, 0, 200, 200), params=params))
        assert why in report["unsupported"][0]["why"]

    @pytest.mark.parametrize("params, why", [
        ({"satinStyle": "fur"}, "fur satin"), ({"autoSpacing": True}, "automatic"), ({"densityEnd": 9}, "changes")])
    def test_satin_settings(self, params, why):
        _, report = built(obj("s", "satin", bar(0, 0, 200, 40), params=params))
        assert why in report["unsupported"][0]["why"]

    def test_the_editors_own_stitches_stand_in(self):
        els, report = built({**self.MOTIF, "sewn": {"data": self.SEWN}})
        assert report["unsupported"] == [] and report["objects"][0]["why"] == "motif fill"
        assert els["m_s1"].get(INK + "trim_after") == "true"
        assert els["m_s1"].get("d").count("L") + els["m_s1"].get("d").count(" ") >= 2
        assert els["m_s2"].get("d").startswith("M")        # starts where the jump landed

    def test_what_shows_through_open_stitches_is_kept(self):
        def below(**params):
            els, _ = built(obj("low", "tatami", box(-300, -300, 600, 600)),
                           obj("top", "tatami", box(-150, -150, 300, 300), params=params,
                               sewn={"data": self.SEWN}), removeHidden=True)
            return els["low"].get("d").count("M")
        assert below() == 2                      # a hole under a dense fill
        assert below(trapunto=True) == below(fillPattern="ripple") == 1

    def test_trapunto_leaves_out_pull_compensation(self):
        def fill(**kw):
            els, report = built(obj("f", "tatami", box(0, 0, 200, 200), params={"angleDeg": 0, **kw.pop("params", {})}, **kw))
            assert els["f"].get(INK + "pull_compensation_mm") is None
            xs = [float(v.split(",")[0]) for v in els["f"].get("d").replace("Z", "").replace("L", "M").split("M") if v.strip()]
            return round((max(xs) - min(xs)) * 25.4 / 96, 2), report["adjusted"]
        assert fill() == (20.3, [])
        assert fill(params={"trapunto": True}) == (20, [])
        wide, told = fill(params={"trapunto": True}, advanced={"pullComp": 5})
        assert wide == 20 and "without pull compensation" in told[0]["what"]

    def test_pull_compensation_widens_the_shape_along_its_rows(self):
        def size(angle, by, holes=()):
            (outer, inner), = di.widened(box(0, 0, 200, 100)["points"], list(holes), angle, by)
            xs, ys = zip(*outer)
            return round(max(xs) - min(xs)), round(max(ys) - min(ys)), len(outer), inner
        assert size(0, 5)[:3] == (210, 100, 4)
        assert size(90, 5)[:3] == (200, 110, 4)
        assert size(0, 0)[:3] == (200, 100, 4)
        up = max(di.widened(box(0, 0, 200, 100)["points"], [], 45, 5)[0][0], key=lambda p: p[0] - p[1])
        assert up[0] > 200 and up[1] < 0             # counter-clockwise as seen: up and to the right
        (hole,) = size(0, 5, [[[50, 20], [50, 80], [150, 80], [150, 20]]])[3]
        assert round(max(p[0] for p in hole) - min(p[0] for p in hole)) == 90
        assert size(0, 5, [[[50, 20], [50, 80], [58, 80], [58, 20]]])[3] == []     # the rows meet over it

    def test_unedited_imported_part_keeps_its_stitches(self):
        o = obj("k", "tatami", box(0, 0, 200, 200))
        kept = {"data": self.SEWN, "type": "tatami", "geometry": o["geometry"], "params": {}}
        assert built({**o, "kept": kept})[1]["objects"][0]["as"] == "editor stitches"
        assert built({**o, "params": {"rowSpacing": 6}, "kept": kept})[1]["objects"][0]["as"] == "fill"


@needs_binary
class TestSewn:
    def test_fill_angle_turns_the_same_way(self, tmp_path):
        for deg in (30, 120):
            sewn, _ = sew(tmp_path, design(obj("f", "tatami", box(-150, -150, 300, 300), params={"angleDeg": deg},
                                               advanced={"underlay": "none"})), "--no-finish")
            assert abs(main_angle(sewn) - deg) <= 2

    def test_pull_compensation_reaches_as_far_as_the_engines_own(self, tmp_path):
        """The shape is widened instead of using the engine's setting, which is far slower."""
        def width(pull, own=None):
            d = design(obj("f", "tatami", box(-100, -50, 200, 100), params={"angleDeg": 0},
                           advanced={"underlay": "none", "pullComp": pull}))
            run(tmp_path, d, "--no-finish")
            if own:
                svg = tmp_path / "p.svg"
                tree = etree.parse(str(svg))
                next(e for e in tree.getroot().iter() if e.get("id") == "f").set(INK + "pull_compensation_mm", own)
                from cli_anything_inkstitch.binary import discover
                import subprocess
                tree.write(str(svg))
                out = subprocess.run([discover(), "--extension=output", "--format=csv", str(svg)], capture_output=True).stdout
                rows = [r.split('","') for r in out.decode().splitlines() if '"STITCH"' in r]
                xs = [float(r[3]) / 10 for r in rows]
            else:
                res = CliRunner().invoke(root, ["--json", "--project", str(tmp_path / "p.json"), "export", "file",
                                                "--format", "dst", "--out", str(tmp_path / "d.dst")])
                assert res.exit_code == 0, res.output
                from cli_anything_inkstitch.engine_output import read_machine_file
                xs = [x / 10 for x, _, c in read_machine_file(str(tmp_path / "d.dst")).stitches if c & 0xFF == 0]
            return max(xs) - min(xs)
        plain, wide, engine = width(0), width(10), width(0, own="0.5")
        assert wide - plain == pytest.approx(1, abs=0.25)
        # the engine's rounds each row's ends off by half the row spacing more, so it reaches 0.2 mm further
        assert 0 <= engine - wide <= 0.45

    def test_trapunto_goes_round_the_edge(self, tmp_path):
        """Two legs under a bar: plain rows travel across the shape, trapunto only along its edge."""
        shape = {"kind": "polygon", "points": [[-250, -250], [250, -250], [250, 250], [100, 250], [100, -50],
                                               [-100, -50], [-100, 250], [-250, 250]]}
        from shapely.geometry import LineString, Polygon
        middle = Polygon([(x / 10, y / 10) for x, y in shape["points"]]).buffer(-1.5)

        def inside(**params):
            """Thread (mm) well inside the shape that is not a level row."""
            sewn, _ = sew(tmp_path, design(obj("f", "tatami", shape, params={"angleDeg": 0, **params},
                                               advanced={"underlay": "none"})), "--no-finish")
            dx, dy = 25 - max(p[0] for p in sewn if p[2] == 0), 25 - max(p[1] for p in sewn if p[2] == 0)
            across = sum(LineString([(a[0] + dx, a[1] + dy), (b[0] + dx, b[1] + dy)]).intersection(middle).length
                         for a, b in stitches(sewn) if abs(a[1] - b[1]) > 0.3)
            rows = {round(a[1], 0) for a, b in stitches(sewn) if abs(a[1] - b[1]) < 0.15 and abs(a[0] - b[0]) > 1}
            return across, len(rows)
        plain, _ = inside(rowSpacing=20)
        open_rows, rows = inside(trapunto=True)
        assert plain > 10 and open_rows < 1
        assert 20 <= rows <= 27                  # 2 mm apart over 50 mm unless set

    def test_the_machine_stops_between_cutting_needles_and_bridges_stay(self, tmp_path):
        """Bridges are 1 mm here, under the engine's 3 mm collapse_len."""
        x0 = random.randrange(-300, 0)               # a place the engine's stitch cache does not know

        def cut(oid, needle, y, thread):
            data = [v for a, b in ((0, 100), (110, 200)) for v in
                    (x0 + a, y, 1, *(w for x in range(a, b + 1, 10) for w in (x0 + x, y, 0)))]
            return obj(oid, "run", line((x0, y), (x0 + 200, y)), thread=thread,
                       params={"runStyle": "cut", "cutNeedle": needle}, sewn={"data": data})
        d = design(cut("a", 1, 0, "red"), cut("b", 3, 50, "blue"))
        for _cache in ("cold", "warm"):
            sewn, _ = sew(tmp_path, d, "--no-finish", fmt="dst")
            assert sum(p[2] == 5 for p in sewn) == 1
            assert sum(math.dist(a[:2], b[:2]) for a, b in stitches(sewn)) == pytest.approx(38, abs=0.5)

    def test_a_turned_hoop_is_turned_back(self, tmp_path):
        def shape(**more):
            sewn, _ = sew(tmp_path, design(obj("r", "tatami", box(-200, -50, 400, 100), params={"angleDeg": 0},
                                               advanced={"underlay": "none", "pullComp": 0}), **more), "--no-finish")
            xs, ys = [p[0] for p in sewn if p[2] == 0], [p[1] for p in sewn if p[2] == 0]
            return max(xs) - min(xs), max(ys) - min(ys), main_angle(sewn)
        w, h, a = shape()
        tw, th, ta = shape(hoopTurned=True)
        assert w == pytest.approx(40, abs=0.7) and h == pytest.approx(10, abs=0.7) and a == 0
        assert (tw, th) == (pytest.approx(h, abs=0.7), pytest.approx(w, abs=0.7)) and ta == 90

    def test_satin_spacing_and_pull(self, tmp_path):
        def column(density, pull):
            sewn, _ = sew(tmp_path, design(obj("s", "satin", bar(-200, -20, 400, 40), params={"density": density},
                                               advanced={"underlay": "none", "pullComp": pull})), "--no-finish")
            across = [(a, b) for a, b in stitches(sewn) if abs(a[1] - b[1]) > 3]
            return 40 / (len(across) / 2), max(abs(a[1] - b[1]) for a, b in across)
        for density in (4, 8):
            assert column(density, 0)[0] == pytest.approx(density / 10, rel=0.08)
        # the editor's 1 mm pull compensation widens the column by 1 mm in all
        assert column(4, 10)[1] - column(4, 0)[1] == pytest.approx(1.0, abs=0.15)

    def test_line_satin_is_as_wide_as_asked(self, tmp_path):
        sewn, _ = sew(tmp_path, design(obj("s", "satin", line((-200, 0), (200, 0)), params={"width": 30},
                                           advanced={"underlay": "none", "pullComp": 0})), "--no-finish")
        assert max(abs(a[1] - b[1]) for a, b in stitches(sewn)) == pytest.approx(3, abs=0.15)

    def test_line_repeats(self, tmp_path):
        def thread(**params):
            sewn, _ = sew(tmp_path, design(obj("r", "run", line((-200, 0), (200, 0)), params=params,
                                               advanced={"tieIn": False, "tieOff": False})), "--no-finish")
            return sum(math.dist(a[:2], b[:2]) for a, b in stitches(sewn))
        once = thread()
        assert once == pytest.approx(40, rel=0.08)
        assert thread(pathRepeat="backtrack") == pytest.approx(2 * once, rel=0.08)
        assert thread(repeats=3) == pytest.approx(3 * once, rel=0.08)

    def test_order_colours_and_trims(self, tmp_path):
        objs = [obj("a", "run", line((-300, -300), (-200, -300))),
                obj("b", "run", line((200, 300), (300, 300)), thread="blue"),
                obj("c", "run", line((-300, 0), (-200, 0))), obj("d", "run", line((200, 0), (300, 0)))]
        sewn, colours = sew(tmp_path, design(*objs), fmt="vp3")     # PES keeps only chart colours
        assert colours == ["#c02020", "#2040c0", "#c02020"]
        trimmed = etree.parse(str(tmp_path / "p.svg")).getroot()
        c = next(e for e in trimmed.iter() if e.get("id") == "c")
        assert (c.get(INK + "trim_after") or "").lower() == "true"     # 40 mm to the next line

    def test_filled_satin_becomes_columns_and_puff_sews_last(self, tmp_path):
        out = run(tmp_path, design(
            obj("i", "satin", {"kind": "compound", "parts": [{"points": box(-200, -100, 40, 200)["points"]},
                                                             {"points": box(-100, -100, 40, 200)["points"]}]},
                text={"content": "ll"}),
            obj("up", "satin", bar(0, 0, 200, 45), params={"puff": True}, thread="blue")))
        assert [s["stitch"] for s in out["satin_shapes"].values()] == ["satin", "satin"]
        assert [c["id"] for c in out["puff"]["columns"]] == ["up"]


# Written by the editor's own tests (editor/src/export/engineDesign.test.ts): the designs its
# templates make, as it sends them on save. A change of the design format shows up here.
FROM_EDITOR = sorted((pathlib.Path(__file__).parent / "fixtures" / "editor").glob("*.tatami.json"))


class TestFromTheEditor:
    def test_there_are_some(self):
        assert len(FROM_EDITOR) >= 10

    @pytest.mark.parametrize("path", FROM_EDITOR, ids=lambda p: p.name.split(".")[0])
    def test_every_part_is_made(self, path):
        d = di.read_design(path.read_text(encoding="utf-8"))
        _, report = di.build(d)
        assert report["unsupported"] == []
        assert len(report["objects"]) == sum(o["visible"] for o in d["objects"])
        own = [o["why"] for o in report["objects"] if o["as"] == "editor stitches"]
        assert own == {"own-stitches": ["motif fill", "diamond texture", "appliqué", "chain line stitch"],
                       "patch-stitches": ["merrow satin", "hexagon fill", "rope2 line stitch", "rope3 line stitch"],
                       "open-stitches": ["ripple fill", "knots fill", "knot line stitch",
                                         "cut line stitch", "cut line stitch"],
                       }.get(path.name.split(".")[0], [])

    @needs_binary
    @pytest.mark.parametrize("name", ["heart", "own-stitches", "patch-stitches", "open-stitches"])
    def test_it_sews_the_same_size_as_in_the_editor(self, tmp_path, name):
        path = next(p for p in FROM_EDITOR if p.name.startswith(name))
        d = json.loads(path.read_text(encoding="utf-8"))
        sewn, _ = sew(tmp_path, d)
        drawn = [(o["sewn"]["data"][i] / 10, o["sewn"]["data"][i + 1] / 10) for o in d["objects"] if o["visible"]
                 for i in range(0, len(o["sewn"]["data"]), 3) if o["sewn"]["data"][i + 2] == 0]
        for axis in (0, 1):
            ours = [p[axis] for p in sewn if p[2] == 0]
            theirs = [p[axis] for p in drawn]
            assert max(ours) - min(ours) == pytest.approx(max(theirs) - min(theirs), abs=1.0)
