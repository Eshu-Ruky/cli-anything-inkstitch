"""Multi-hoop splitting with alignment marks (P7-8).

Pure tests pin the plan (frames, seams, cuts, marks, origin). The engine
tests are the behavioural proof (CLAUDE.md rule 3): the per-hooping files
are exported by Ink/Stitch and decoded, and

* the alignment marks that hooping 1 sews last land, after moving the
  fabric by the frame-centre offset, exactly where hooping 2 sews them
  first; without the origin command (control) they miss by centimetres;
* a satin ring that the seam crosses twice is cut by the engine's
  cut_satin into pieces that meet across the seam, and every file stays
  inside the sewing field.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest
from lxml import etree

from cli_anything_inkstitch.embroidery import multihoop as mh

PX = 96 / 25.4          # px per mm (px-unit document: 1 user unit = 1 px)
NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
      'xmlns:inkstitch="http://inkstitch.org/namespace"')


def mm(v):
    return v * PX


def doc(body: str, w_mm=200, h_mm=120) -> etree._ElementTree:
    svg = (f'<svg {NS} width="{w_mm}mm" height="{h_mm}mm" '
           f'viewBox="0 0 {mm(w_mm):.4f} {mm(h_mm):.4f}">{body}</svg>')
    return etree.ElementTree(etree.fromstring(svg.encode()))


def rect_d(x0, y0, x1, y1):
    return (f"M {mm(x0):.4f},{mm(y0):.4f} L {mm(x1):.4f},{mm(y0):.4f} "
            f"L {mm(x1):.4f},{mm(y1):.4f} L {mm(x0):.4f},{mm(y1):.4f} Z")


def circle_d(cx, cy, r):
    cx, cy, r = mm(cx), mm(cy), mm(r)
    return (f"M {cx + r:.4f},{cy:.4f} A {r:.4f},{r:.4f} 0 1 1 {cx - r:.4f},{cy:.4f} "
            f"A {r:.4f},{r:.4f} 0 1 1 {cx + r:.4f},{cy:.4f} Z")


WIDE = (f'<path id="band" d="{rect_d(10, 40, 170, 80)}" style="fill:#2050a0;stroke:none"/>'
        f'<path id="dot" d="{rect_d(20, 90, 30, 100)}" style="fill:#a02020;stroke:none"/>')


def root_bb(tree, eid):
    return [v / PX for v in mh.root_bbox(tree.getroot().find(f".//*[@id='{eid}']"))]


class TestLayout:
    def test_tiles_cover_with_the_overlap(self):
        tiles = mh.axis_tiles(0, 160, 100, 20)
        assert len(tiles) == 2
        assert tiles[0][0] == 0 and tiles[-1][1] == pytest.approx(160)
        assert tiles[0][1] - tiles[1][0] >= 20

    def test_fewest_tiles(self):
        # 250 mm in a 100 mm field with 20 mm overlap: 3 (2 would leave 50 mm uncovered)
        assert len(mh.axis_tiles(0, 250, 100, 20)) == 3
        assert len(mh.axis_tiles(0, 90, 100, 20)) == 1
        assert len(mh.axis_tiles(0, 100.00001, 100, 20)) == 1   # flattening noise

    def test_seam_avoids_objects(self):
        tiles = [(0, 100), (60, 160)]
        # an object spans 60..80: the seam goes past it, inside 60..100
        s = mh.choose_seams(tiles, [(60, 80)], keep_clear=0.5)[0]
        assert 80 <= s <= 100


class TestSplit:
    def plan(self, tree, **kw):
        kw.setdefault("field_w_mm", 100)
        kw.setdefault("field_h_mm", 100)
        return mh.split(tree, **kw)

    def test_whole_object_is_not_cut(self):
        t = doc(WIDE)
        r = self.plan(t)
        assert len(r["frames"]) == 2
        assert "dot" in r["frames"][0].ids
        assert "dot" not in r["cut"]

    def test_fill_cut_into_overlapping_pieces(self):
        t = doc(WIDE)
        r = self.plan(t, seam_overlap_mm=1.0)
        pieces = r["cut"]["band"]
        assert len(pieces) == 2
        seam = r["seams"]["x"][0] / PX
        a, b = (root_bb(t, p) for p in pieces)
        left, right = sorted((a, b))
        assert left[2] == pytest.approx(seam + 0.5, abs=1e-3)
        assert right[0] == pytest.approx(seam - 0.5, abs=1e-3)
        assert left[0] == pytest.approx(10, abs=1e-3) and right[2] == pytest.approx(170, abs=1e-3)
        for f in r["frames"]:
            for i in f.ids:
                assert f.contains(mh.root_bbox(t.getroot().find(f".//*[@id='{i}']")), tol=1e-3)

    def test_dry_run_cuts_nothing(self):
        t = doc(WIDE)
        r = self.plan(t, cut=False)
        assert r["needs_cut"] == ["band"] and not r["cut"]
        assert t.getroot().find(".//*[@id='band']") is not None

    def test_grid_cut_terminates(self):
        # 2 x 2 hoopings: a piece cut on the x seam reaches 0.5 mm past it;
        # that must not count as crossing the seam again (it looped forever)
        t = doc(f'<path id="big" d="{rect_d(10, 10, 170, 170)}" style="fill:#000"/>',
                h_mm=200)
        r = self.plan(t)
        assert len(r["frames"]) == 4
        assert len(r["cut"]["big"]) == 4
        assert sorted(len(f.ids) for f in r["frames"]) == [1, 1, 1, 1]

    def test_object_in_a_transformed_group(self):
        t = doc(f'<g transform="translate({mm(5):.4f},0)">{WIDE}</g>')
        r = self.plan(t)
        left, right = sorted(root_bb(t, p) for p in r["cut"]["band"])
        assert left[0] == pytest.approx(15, abs=1e-3) and right[2] == pytest.approx(175, abs=1e-3)

    def test_marks_sit_in_both_frames_clear_of_stitching(self):
        t = doc(WIDE)
        r = self.plan(t)
        f1, f2 = r["frames"]
        assert len(r["marks"]) == 2
        for m in r["marks"]:
            box = (m["x"] - m["half"], m["y"] - m["half"], m["x"] + m["half"], m["y"] + m["half"])
            assert f1.contains(box) and f2.contains(box)
            assert m["clear_of_stitching"]
            assert not (40 <= m["y"] / PX <= 80)        # off the band
        ys = sorted(m["y"] for m in r["marks"])
        assert ys[1] - ys[0] > mm(30)                    # far enough apart to show rotation

    def test_overlap_too_small_for_marks(self):
        with pytest.raises(ValueError):
            self.plan(doc(WIDE), min_overlap_mm=5)


class TestHoopSvg:
    def test_one_origin_at_the_frame_centre(self):
        t = doc('<defs><symbol id="inkstitch_origin"/></defs>'
                '<use xlink:href="#inkstitch_origin" x="1" y="1"/>' + WIDE)
        r = mh.split(t, field_w_mm=100, field_h_mm=100)
        for f in r["frames"]:
            ht = mh.hoop_tree(t, f, r["marks"], mark_color="#ff00ff", mm_per_uu=1 / PX)
            uses = [u for u in ht.getroot().iter("{http://www.w3.org/2000/svg}use")
                    if u.get("{http://www.w3.org/1999/xlink}href") == "#inkstitch_origin"]
            assert len(uses) == 1
            assert (float(uses[0].get("x")), float(uses[0].get("y"))) == \
                pytest.approx(f.center, abs=1e-3)

    def test_marks_first_in_the_later_hoop_last_in_the_earlier(self):
        t = doc(WIDE)
        r = mh.split(t, field_w_mm=100, field_h_mm=100)
        trees = [mh.hoop_tree(t, f, r["marks"], mark_color="#ff00ff", mm_per_uu=1 / PX)
                 for f in r["frames"]]
        shapes = [[e.get("id") for e in mh.design_elements(ht)] +
                  [e.get("id") for e in ht.getroot().iter()
                   if (e.get("id") or "").startswith(mh.MARK_ID_PREFIX)]
                  for ht in trees]

        def order(ht):
            # top-level shapes only: defs holds the origin symbol's own artwork
            return [e.get("id") for e in ht.getroot()
                    if e.tag == "{http://www.w3.org/2000/svg}path"]
        o1, o2 = order(trees[0]), order(trees[1])
        assert all(i.startswith(mh.MARK_ID_PREFIX) for i in o1[-2:])
        assert all(i.startswith(mh.MARK_ID_PREFIX) for i in o2[:2])
        assert not any(i.startswith(mh.MARK_ID_PREFIX) for i in o1[:-2] + o2[2:])
        assert shapes

    def test_commands_follow_their_element(self):
        from cli_anything_inkstitch.svg.commands import attach_command, find_commands
        t = doc(WIDE)
        dot = t.getroot().find(".//*[@id='dot']")
        attach_command(t, dot, "starting_point", mm(20), mm(90))
        band = t.getroot().find(".//*[@id='band']")
        attach_command(t, band, "starting_point", mm(10), mm(40))
        r = mh.split(t, field_w_mm=100, field_h_mm=100)
        h1, h2 = (mh.hoop_tree(t, f, r["marks"], mark_color="#ff00ff", mm_per_uu=1 / PX)
                  for f in r["frames"])
        assert find_commands(h1, h1.getroot().find(".//*[@id='dot']"))
        # the cut band's command was detached (its id is gone); hoop 2 has no
        # connector pointing at an element it does not hold
        for h in (h1, h2):
            ids = {e.get("id") for e in h.getroot().iter() if isinstance(e.tag, str)}
            for e in h.getroot().iter():
                end = e.get("{http://www.inkscape.org/namespaces/inkscape}connection-end")
                if end:
                    assert end.lstrip("#") in ids


# -- engine-backed ------------------------------------------------------------------

def _engine():
    from cli_anything_inkstitch.binary import discover
    return discover()


needs_engine = pytest.mark.skipif(_engine() is None, reason="Ink/Stitch binary not installed")


def _blocks(path):
    """Needle drops per colour block, mm, as the machine file holds them."""
    import pyembroidery as pe
    pat = pe.read(str(path))
    blocks, cur = [], []
    for x, y, c in pat.stitches:
        cmd = c & pe.COMMAND_MASK
        if cmd == pe.STITCH:
            cur.append((x / 10, y / 10))
        elif cmd == pe.COLOR_CHANGE:
            blocks.append(cur)
            cur = []
    blocks.append(cur)
    return [b for b in blocks if b]


def _cli(*args):
    r = subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "--json", *args],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr + r.stdout
    return json.loads(r.stdout)


def _project(tmp_path, body, **kw):
    svg = tmp_path / "d.svg"
    svg.write_bytes(etree.tostring(doc(body, **kw)))
    proj = tmp_path / "d.json"
    _cli("document", "open", "--svg", str(svg), "--project", str(proj))
    return proj


@needs_engine
class TestThroughTheEngine:
    def test_marks_line_up_and_origin_is_why(self, tmp_path):
        proj = _project(tmp_path, WIDE)
        out = tmp_path / "hoops"
        res = _cli("multihoop", "split", "--project", str(proj), "--hoop", "100x100",
                   "--out-dir", str(out), "--format", "dst")
        _h1, h2 = res["hoops"]
        assert all(x["fits_field"] for h in res["hoops"] for x in h["files"])
        dx, dy = h2["move_mm"]
        last1 = _blocks(out / "hoop_1.dst")[-1]        # marks, sewn last in hoop 1
        first2 = _blocks(out / "hoop_2.dst")[0]        # the same marks, first in hoop 2
        assert len(last1) == len(first2) > 4
        # hoop 2's file, moved by the frame offset, sews the marks where hoop 1 did
        err = max(math.dist(a, (b[0] + dx, b[1] + dy)) for a, b in zip(last1, first2))
        assert err <= 0.15                              # DST resolution 0.1 mm

        # control: the same hooping without the origin command (the engine
        # falls back to the plan's bbox centre, lib/output.py get_origin)
        t = etree.parse(str(out / "hoop_2.svg"))
        for u in list(t.getroot().iter("{http://www.w3.org/2000/svg}use")):
            if (u.get("id") or "").startswith(mh.ORIGIN_ID_PREFIX):
                u.getparent().remove(u)
        t.write(str(tmp_path / "no_origin.svg"))
        from cli_anything_inkstitch.binary import run_extension_full
        data, _ = run_extension_full(_engine(), "output", str(tmp_path / "no_origin.svg"),
                                     args={"format": "dst"}, capture_stdout=True)
        (tmp_path / "no_origin.dst").write_bytes(data)
        moved = _blocks(tmp_path / "no_origin.dst")[0]
        miss = max(math.dist(a, (b[0] + dx, b[1] + dy)) for a, b in zip(last1, moved))
        assert miss > 5

    def test_satin_ring_crossed_twice_is_cut_by_the_engine(self, tmp_path):
        ring = (f'<path id="ring" d="{circle_d(90, 70, 60)} {circle_d(90, 70, 55)}" '
                'style="fill:none;stroke:#205020;stroke-width:1" '
                'inkstitch:satin_column="true"/>')
        proj = _project(tmp_path, ring, h_mm=150)
        out = tmp_path / "hoops"
        res = _cli("multihoop", "split", "--project", str(proj), "--hoop", "100x130",
                   "--out-dir", str(out), "--format", "dst")
        assert len(res["hoops"]) == 2
        pieces = res["cut"]["ring"]
        assert len(pieces) >= 3          # the ring opens: one arc left, arc(s) right
        assert all(x["fits_field"] for h in res["hoops"] for x in h["files"])
        seam = res["seams_mm"]["x"][0]
        xs = []
        for h, marks_at in zip(res["hoops"], (-1, 0)):
            c0 = (h["frame_mm"][0] + h["frame_mm"][2]) / 2
            blocks = _blocks(h["files"][0]["path"])
            # the alignment marks are one colour block: last in hoop 1, first in hoop 2
            centres = [m["in_hoop_mm"][str(h["hoop"])] for m in res["marks"]]
            assert _on_marks(blocks[marks_at], centres)
            assert not _on_marks(blocks[marks_at + 1 if marks_at == 0 else -2], centres)
            ring_pts = [p for k, b in enumerate(blocks) if k != marks_at % len(blocks) for p in b]
            xs.append((min(p[0] for p in ring_pts) + c0, max(p[0] for p in ring_pts) + c0))
        (l0, l1), (r0, r1) = xs
        # the pieces meet across the seam: no bare gap, overlap at most a few mm
        assert l1 >= seam - 0.5 and r0 <= seam + 0.5
        assert l1 - r0 < 4
        assert l0 == pytest.approx(30, abs=1.5) and r1 == pytest.approx(150, abs=1.5)


def _on_marks(block, centres, half=3.0):
    """Every needle drop of the block lies on one of the 6 mm crosses."""
    return bool(block) and all(
        any(abs(x - cx) <= half + 0.2 and abs(y - cy) <= half + 0.2 and
            min(abs(x - cx), abs(y - cy)) <= 0.2 for cx, cy in centres)
        for x, y in block)
