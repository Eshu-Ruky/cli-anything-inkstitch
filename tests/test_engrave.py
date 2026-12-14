"""Engraving-style photo stitch (P9-2m).

Pure tests pin the row model (satin -> zigzag -> running stitch by tone,
one unbroken line).  Binary-backed tests are the differential proofs
(CLAUDE.md rule 3): the engine must sew our nodes as given (manual stitch:
drop the attribute and the plan changes), lock stitches only because we
force them, darker photos must sew heavier rows, and each row's coverage
on the engine's own plan must be what the model says
(docs/evidence/P9-2m/calibrate.py is the full table).
"""

from __future__ import annotations

import json
import math
import statistics

import numpy as np
import pytest
from click.testing import CliRunner
from PIL import Image

from cli_anything_inkstitch.embroidery.coverage import THREAD_WIDTH_MM
from cli_anything_inkstitch.trace import engrave as eg

INK = "{http://inkstitch.org/namespace}"
SVG = "{http://www.w3.org/2000/svg}"
PX = 96 / 25.4

needs_binary = pytest.mark.skipif(
    __import__("cli_anything_inkstitch.binary", fromlist=["discover"]).discover() is None,
    reason="Ink/Stitch binary not installed")


def flat_png(path, value, w=120, h=120):
    Image.fromarray(np.full((h, w), value, np.uint8), "L").save(path)
    return path


def ramp_png(path, w=240, h=120, light=(255, 0)):
    """Left white -> right black (light=(255, 255): all white)."""
    row = np.linspace(light[0], light[1], w).astype(np.uint8)
    Image.fromarray(np.tile(row, (h, 1)), "L").save(path)
    return path


def seglens(pts):
    return [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]


# ---- the row model -----------------------------------------------------------------

class TestRowModel:
    def test_modes_by_tone(self):
        p = 1.6
        lo, hi = eg.row_coverage_bounds(p)
        assert lo == pytest.approx(THREAD_WIDTH_MM / p)
        assert eg.stitch_for(hi, p)[0] == "satin"
        assert eg.stitch_for(0.45, p)[0] == "zigzag"
        assert eg.stitch_for(lo, p)[0] == "run"
        # solid: a satin as wide as the pitch (at p - t its turns leave gaps)
        _m, swing, step = eg.stitch_for(1.0, p)
        assert swing == pytest.approx(p, abs=0.01)
        assert step == eg.SATIN_STEP_MM
        assert eg.band_coverage(p - THREAD_WIDTH_MM, step, p) < 0.95

    def test_band_coverage_controls(self):
        t = THREAD_WIDTH_MM
        # a straight line hides t / p; a solid satin all of it
        assert eg.band_coverage(0.0, 1.0, 1.6) == pytest.approx(t / 1.6, abs=1e-3)
        assert eg.band_coverage(1.6, 0.2, 1.6) == pytest.approx(1.0, abs=0.01)
        # a sparse zigzag: t * hypot(a, m) / (a * p) less the overlap at its
        # turns, which shrinks as the turns open up
        for a, tol in ((1.5, 0.01), (0.6, 0.03)):
            closed = t * math.hypot(a, 0.5) / (a * 1.6)
            got = eg.band_coverage(0.5, a, 1.6)
            assert got <= closed and got == pytest.approx(closed, abs=tol)

    def test_model_round_trips(self):
        """coverage_of inverts stitch_for wherever the row is not cut over
        to a running stitch (the zigzag whose stitch would pass run_mm)."""
        p = 1.6
        for c in np.linspace(0.3, 1.0, 29):
            mode, swing, step = eg.stitch_for(c, p)
            assert mode != "run"
            assert eg.coverage_of(mode, swing, step, p) == pytest.approx(c, abs=0.005)

    def test_satin_narrows_then_zigzag_opens(self):
        p = 1.6
        prev = None
        for c in np.linspace(1.0, 0.3, 30):
            mode, swing, step = eg.stitch_for(c, p)
            if prev:
                assert swing <= prev[0] + 1e-9 and step >= prev[1] - 1e-9
            prev = (swing, step)

    def test_dark_fabric_inverts(self):
        lum = np.array([[0.0, 1.0]])           # black px, white px (linear)
        c_light = eg.tone_to_coverage(lum, (255, 255, 255), (0, 0, 0), 1.6, stretch=(0, 100))
        c_dark = eg.tone_to_coverage(lum, (0, 0, 0), (255, 255, 255), 1.6, stretch=(0, 100))
        lo, hi = eg.row_coverage_bounds(1.6)
        assert c_light[0, 0] == pytest.approx(hi) and c_light[0, 1] == pytest.approx(lo)
        assert c_dark[0, 0] == pytest.approx(lo) and c_dark[0, 1] == pytest.approx(hi)

    def test_flat_picture_keeps_its_tone(self):
        """Nothing to stretch: white stays light, black dark (it read
        solid black for any flat picture)."""
        lo, hi = eg.row_coverage_bounds(1.6)
        for v, want in ((1.0, lo), (0.0, hi)):
            c = eg.tone_to_coverage(np.full((4, 4), v), (255, 255, 255), (0, 0, 0), 1.6)
            assert c.max() == pytest.approx(want)

    def test_same_tone_refused(self):
        with pytest.raises(ValueError):
            eg.tone_to_coverage(np.zeros((2, 2)), (0, 0, 0), (1, 1, 1), 1.6)


class TestSew:
    @pytest.mark.parametrize("angle", [0, 30, 90, -45, 135])
    def test_one_unbroken_line_inside_the_frame(self, angle):
        cov = np.tile(np.linspace(1.0, 0.25, 120), (100, 1))
        pts, rows, lengths = eg.sew(cov, 0.25, 30, 25, 1.6, angle)
        assert rows >= 15
        assert all(-1e-9 <= x <= 30 + 1e-9 and -1e-9 <= y <= 25 + 1e-9 for x, y in pts)
        L = seglens(pts)
        # no jump anywhere: rows are joined by running stitches along the edge
        assert max(L) <= eg.RUN_MM + eg.MIN_STITCH_MM + 1e-6
        assert min(L) >= eg.MIN_STITCH_MM - 1e-9
        assert lengths["satin"] > 0 and lengths["zigzag"] > 0

    def test_rows_cover_the_picture(self):
        """Control for the angled-row geometry: the row lines' needle points
        reach every part of the frame (a wrong across/along vector put all
        rows in one band)."""
        cov = np.full((100, 100), 1.0)
        for angle in (0, 30, 60):
            pts, _r, _l = eg.sew(cov, 0.25, 25, 25, 1.6, angle)
            grid = np.zeros((5, 5), bool)
            for x, y in pts:
                grid[min(int(y / 5), 4), min(int(x / 5), 4)] = True
            assert grid.all(), angle

    def test_darker_sews_more_thread(self):
        out = []
        for c in (0.3, 0.6, 1.0):
            pts, _r, _l = eg.sew(np.full((80, 80), c), 0.25, 20, 20, 1.6, 0)
            out.append(sum(seglens(pts)))
        assert out[0] < out[1] < out[2]

    def test_pull_comp_widens_satins_only(self):
        a, _r, la = eg.sew(np.full((80, 80), 0.9), 0.25, 20, 20, 1.6, 0, pull_comp_mm=0.0)
        b, _r, lb = eg.sew(np.full((80, 80), 0.9), 0.25, 20, 20, 1.6, 0, pull_comp_mm=0.2)
        assert la == lb and len(a) == len(b)
        assert statistics.median(seglens(b)) == pytest.approx(
            statistics.median(seglens(a)) + 0.2, abs=0.02)
        c, _r, _l = eg.sew(np.full((80, 80), 0.25), 0.25, 20, 20, 1.6, 0, pull_comp_mm=0.0)
        d, _r, _l = eg.sew(np.full((80, 80), 0.25), 0.25, 20, 20, 1.6, 0, pull_comp_mm=0.2)
        assert c == d


class TestDocument:
    def test_one_manual_stitch_stroke(self, tmp_path):
        r = eg.engrave(str(ramp_png(tmp_path / "r.png")), 40)
        root = eg.build_document(r).getroot()
        paths = list(root.iter(f"{SVG}path"))
        assert len(paths) == 1
        el = paths[0]
        assert el.get(f"{INK}stroke_method") == "manual_stitch"
        assert el.get(f"{INK}force_lock_stitches") == "true"
        assert "fill:none" in el.get("style") and "stroke:#000000" in el.get("style")
        assert el.get("d").count("L") + 1 == len(r.points_mm)
        assert root.get("viewBox").split()[2] == f"{40 * PX:.3f}"

    def test_names_and_values_are_mined(self):
        """stroke_method's stored value is the engine's option id, and both
        attribute names are params the engine reads for a stroke
        (CLAUDE.md rule 2: checked against the AST-mined schema)."""
        from cli_anything_inkstitch.schema.extract import extract_schema, find_inkstitch_source
        if find_inkstitch_source() is None:
            pytest.skip("no engine source checkout")
        params = extract_schema()["stitch_types"]["running_stitch"]["params"]
        assert "manual_stitch" in params["stroke_method"]["options"]
        assert "force_lock_stitches" in params

    def test_white_thread_on_dark_fabric(self, tmp_path):
        r = eg.engrave(str(ramp_png(tmp_path / "r.png")), 40, fabric="#000000")
        assert r.thread == (255, 255, 255)
        # the light (left) end is now the heavy one
        cov = r.coverage
        assert cov[:, :10].mean() > cov[:, -10:].mean()


# ---- against the engine ---------------------------------------------------------------

def _plan(tree, tmp_path, name="e.svg"):
    from cli_anything_inkstitch.binary import discover
    from cli_anything_inkstitch.trace import photo_stitch as ps
    f = tmp_path / name
    tree.write(str(f))
    return ps.plan_blocks(str(f), discover())


@needs_binary
class TestEngineReadContract:
    def test_engine_sews_our_nodes(self, tmp_path):
        """Manual stitch: the plan is our needle points (plus forced locks).
        Drop stroke_method and the engine re-stitches the path as a running
        stitch -- a different plan (the silent failure this guards).  The
        running stitch keeps a zigzag's corners, so the rows are sewn with
        3 mm runs, which its 2.5 mm default splits and manual stitch keeps."""
        r = eg.engrave(str(ramp_png(tmp_path / "r.png", light=(255, 255))), 30, run_mm=3.0)
        tree = eg.build_document(r)
        blocks = _plan(tree, tmp_path)
        assert len(blocks) == 1 and len(blocks[0]["paths"]) == 1
        plan = blocks[0]["paths"][0]
        ours = [(x * PX, y * PX) for x, y in r.points_mm]
        extra = len(plan) - len(ours)
        assert 0 < extra <= 12                   # tie-in + tie-off only
        # every needle point of ours is in the plan, in order
        it = iter(plan)
        for p in ours[::50]:
            assert any(math.hypot(p[0] - q[0], p[1] - q[1]) < 0.05 for q in it)

        el = next(tree.getroot().iter(f"{SVG}path"))
        del el.attrib[f"{INK}stroke_method"]
        run = _plan(tree, tmp_path, "run.svg")[0]["paths"][0]
        long = sum(1 for d in seglens(plan) if d > 2.6 * PX)
        assert long > 50
        assert not any(d > 2.6 * PX for d in seglens(run))

    def test_locks_only_because_forced(self, tmp_path):
        r = eg.engrave(str(flat_png(tmp_path / "f.png", 60)), 20)
        tree = eg.build_document(r)
        forced = len(_plan(tree, tmp_path)[0]["paths"][0])
        el = next(tree.getroot().iter(f"{SVG}path"))
        el.set(f"{INK}force_lock_stitches", "false")
        plain = len(_plan(tree, tmp_path, "nolock.svg")[0]["paths"][0])
        assert plain == len(r.points_mm)
        assert forced > plain

    def test_coverage_on_the_engine_plan(self, tmp_path):
        """Coverage of flat patches on the engine's own plan, as exact
        geometry (each stitch a 0.37 mm line), matches the row model
        (pull 0: the plan is the needle's swing).  Table, raster comparison
        and controls: docs/evidence/P9-2m/calibrate.py."""
        from shapely.geometry import LineString, box
        from shapely.ops import unary_union
        targets = [0.3, 0.45, 0.7, 1.0]
        body = []
        for i, c in enumerate(targets):
            pts, _r, _l = eg.sew(np.full((80, 80), c), 0.25, 20, 20, 1.6, 0, pull_comp_mm=0)
            d = "M " + " L ".join(f"{(x + 25 * i) * PX:.3f} {y * PX:.3f}" for x, y in pts)
            body.append(f'<path id="c{i}" d="{d}" style="fill:none;stroke:#000000" '
                        'inkstitch:stroke_method="manual_stitch"/>')
        W = 25 * len(targets)
        f = tmp_path / "cal.svg"
        f.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
            f'width="{W}mm" height="20mm" viewBox="0 0 {W * PX} {20 * PX}"><metadata>'
            '<inkstitch:inkstitch_svg_version>3</inkstitch:inkstitch_svg_version></metadata>'
            + "".join(body) + "</svg>")
        from cli_anything_inkstitch.binary import discover
        from cli_anything_inkstitch.trace import photo_stitch as ps
        paths = [p for b in ps.plan_blocks(str(f), discover()) for p in b["paths"]]
        thread = unary_union([LineString(p).buffer(THREAD_WIDTH_MM * PX / 2, quad_segs=8)
                              for p in paths if len(p) > 1])
        span = int(20 / 1.6) * 1.6            # the rows' own bands
        y0 = (20 - span) / 2
        got = []
        for i, c in enumerate(targets):
            win = box((25 * i + 3) * PX, y0 * PX, (25 * i + 17) * PX, (y0 + span) * PX)
            m = thread.intersection(win).area / win.area
            got.append(m)
            assert m == pytest.approx(c, abs=0.01), (c, m)
        assert got == sorted(got)


@needs_binary
class TestCommand:
    def test_engrave_check_and_dst(self, tmp_path):
        from cli_anything_inkstitch.cli import root as main
        from cli_anything_inkstitch.engine_output import decode_machine_file
        img = ramp_png(tmp_path / "r.png")
        proj = tmp_path / "e.json"
        res = CliRunner().invoke(main, [
            "--json", "photo", "engrave", "--project", str(proj), "--image", str(img),
            "--width-mm", "40", "--angle", "20", "--pull-comp-mm", "0",
            "--check", str(tmp_path / "c.png"), "--preview", str(tmp_path / "p.png")])
        assert res.exit_code == 0, res.output
        out = json.loads(res.output)
        assert out["mode"] == "engrave" and out["rows"] > 10
        assert out["check"]["color_blocks"] == 1
        assert out["check"]["stitches"] > out["needle_points"]
        # the engine sews what the model predicts (seen from a pitch away)
        assert out["check"]["fidelity"]["render_vs_prediction"] < 5
        dst = tmp_path / "e.dst"
        res = CliRunner().invoke(main, ["--json", "--project", str(proj), "export", "file",
                                        "--format", "dst", "--out", str(dst),
                                        "--no-engine-check"])
        assert res.exit_code == 0, res.output
        m = decode_machine_file(str(dst))
        assert m["trims"] == 0 and m["color_changes"] == 0
        # no loose thread inside the design: every stitch is a sewn one
        assert m["longest_thread_mm"] <= eg.RUN_MM + 0.3


def test_size_required(tmp_path):
    from cli_anything_inkstitch.cli import root as main
    res = CliRunner().invoke(main, ["photo", "engrave", "--project", str(tmp_path / "x.json"),
                                    "--image", str(ramp_png(tmp_path / "r.png"))])
    assert res.exit_code != 0


# ---- P9-2m-a: bare background, trimmed rows ------------------------------------------------

def blobs_png(path, w=240, h=160, rgba=False):
    """Two dark discs on a plain light surround (or transparent)."""
    yy, xx = np.mgrid[0:h, 0:w]
    a = (xx - 60) ** 2 + (yy - 80) ** 2 < 45 ** 2
    b = (xx - 180) ** 2 + (yy - 80) ** 2 < 40 ** 2
    subj = a | b
    g = np.where(subj, 40 + (xx % 60).astype(np.uint8), 235).astype(np.uint8)
    if rgba:
        rgba_arr = np.dstack([g, g, g, np.where(subj, 255, 0).astype(np.uint8)])
        Image.fromarray(rgba_arr.astype(np.uint8), "RGBA").save(path)
    else:
        Image.fromarray(g, "L").save(path)
    return path, subj


class TestSubjectMask:
    @pytest.mark.parametrize("rgba", [False, True])
    def test_finds_the_subject(self, tmp_path, rgba):
        path, subj = blobs_png(tmp_path / "b.png", rgba=rgba)
        mask, how = eg.subject_mask(str(path), (240, 160))
        assert how == ("alpha" if rgba else "surround")
        agree = (mask == subj).mean()
        assert agree > 0.97      # the 0.5 mm blur softens the outline

    def test_scenery_has_no_surround(self, tmp_path):
        """Control: a picture whose edges differ (ramp) keeps everything."""
        mask, how = eg.subject_mask(str(ramp_png(tmp_path / "r.png")), (240, 120))
        assert mask is None and how == "none"

    def test_light_hole_inside_stays_subject(self, tmp_path):
        g = np.full((160, 160), 235, np.uint8)
        yy, xx = np.mgrid[0:160, 0:160]
        ring = ((xx - 80) ** 2 + (yy - 80) ** 2 < 60 ** 2)
        g[ring] = 40
        g[(xx - 80) ** 2 + (yy - 80) ** 2 < 25 ** 2] = 235   # same as surround
        Image.fromarray(g, "L").save(tmp_path / "ring.png")
        mask, _how = eg.subject_mask(str(tmp_path / "ring.png"), (160, 160))
        assert mask[80, 80] and not mask[5, 5]


class TestPieces:
    def test_rows_stay_on_the_subject(self, tmp_path):
        path, subj = blobs_png(tmp_path / "b.png")
        r = eg.engrave(str(path), 60, remove_background=True, angle=20)
        assert r.background == "surround" and len(r.pieces_mm) >= 2
        mask = r.mask
        from scipy.ndimage import binary_dilation
        # a satin's half swing past the row line, plus a pixel
        grown = binary_dilation(mask, iterations=int(1.6 / 2 / r.mm_per_px) + 1)
        h, w = mask.shape
        for piece in r.pieces_mm:
            for a, b in zip(piece, piece[1:]):
                # every stitch, at its middle, is over the subject: no thread
                # crosses bare fabric inside a piece
                x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
                assert grown[min(int(y / r.mm_per_px), h - 1), min(int(x / r.mm_per_px), w - 1)]
        # and the prediction leaves the background bare
        pred = np.asarray(r.predicted.convert("L"))
        assert pred[~mask].min() == 255

    def test_without_the_flag_the_frame_is_sewn(self, tmp_path):
        path, _subj = blobs_png(tmp_path / "b.png")
        r = eg.engrave(str(path), 60)
        assert len(r.pieces_mm) == 1 and r.mask is None

    def test_trim_join_is_one_piece_per_row(self):
        cov = np.full((80, 80), 0.6)
        pieces, rows, _l = eg.sew_pieces(cov, 0.25, 20, 20, 1.6, 0, join="trim")
        assert len(pieces) == rows
        # no border: nothing runs along the frame's left/right edge between rows
        for p in pieces:
            assert max(y for _x, y in p) - min(y for _x, y in p) <= 1.6 + 1e-6


@needs_binary
class TestPiecesOnTheEngine:
    @pytest.mark.parametrize("args", [["--remove-background"], ["--join", "trim"]])
    def test_pieces_are_trimmed_apart(self, tmp_path, args):
        """Every jump between pieces gets the engine's trim; no loose
        thread over bare fabric (control: the default one-line engraving
        has 0 trims, test_engrave_check_and_dst)."""
        from cli_anything_inkstitch.cli import root as main
        from cli_anything_inkstitch.engine_output import decode_machine_file
        path, _subj = blobs_png(tmp_path / "b.png")
        proj = tmp_path / "e.json"
        res = CliRunner().invoke(main, ["--json", "photo", "engrave", "--project", str(proj),
                                        "--image", str(path), "--width-mm", "60", *args])
        assert res.exit_code == 0, res.output
        out = json.loads(res.output)
        assert out["pieces"] >= 2
        dst = tmp_path / "e.dst"
        res = CliRunner().invoke(main, ["--json", "--project", str(proj), "export", "file",
                                        "--format", "dst", "--out", str(dst),
                                        "--no-engine-check"])
        assert res.exit_code == 0, res.output
        m = decode_machine_file(str(dst))
        assert m["trims"] >= out["pieces"] - 1 >= 1
        assert m["longest_thread_mm"] <= eg.RUN_MM + 0.3
