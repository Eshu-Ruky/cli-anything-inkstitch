"""Photo stitch (P8-8) and layered thread painting (P8-9).

Pure tests pin the tone model; binary-backed tests are the differential
proofs (CLAUDE.md rule 3): the engine's plan must change the way the model
says -- denser rows where the photo is darker, rows along the photo's
strokes when asked, coverage per level as calibrated, and no loose thread
once the engine's Jump to Trim has run.
"""

from __future__ import annotations

import itertools
import json
import math
from collections import Counter

import numpy as np
import pytest
from click.testing import CliRunner
from PIL import Image

from cli_anything_inkstitch.trace import photo_stitch as ps

INK = "{http://inkstitch.org/namespace}"
SVG = "{http://www.w3.org/2000/svg}"

needs_binary = pytest.mark.skipif(
    __import__("cli_anything_inkstitch.binary", fromlist=["discover"]).discover() is None,
    reason="Ink/Stitch binary not installed")


def gradient_png(path, w=240, h=120):
    """Left white -> right black, in four flat bands (clean regions)."""
    x = np.arange(w)
    band = np.minimum(x * 4 // w, 3)
    row = (255 - band * 80).astype(np.uint8)
    Image.fromarray(np.tile(row, (h, 1)), "L").save(path)
    return path


def stripes_png(path, deg=30.0, n=240):
    yy, xx = np.mgrid[0:n, 0:n]
    th = math.radians(deg)
    u = xx * math.sin(th) + yy * math.cos(th)
    Image.fromarray((128 + 100 * np.sin(u / 6)).astype(np.uint8), "L").save(path)
    return path


def paths(tree):
    return [e for e in tree.getroot().iter(f"{SVG}path") if (e.get("id") or "").startswith("photo_")]


# ---- tone model -----------------------------------------------------------------

class TestToneModel:
    def test_spacing_inverts_the_measured_coverage(self):
        for s_mm, c in ps.MEASURED_COVERAGE:
            assert ps.spacing_for(c) == pytest.approx(s_mm, abs=1e-3)
            assert ps._coverage_at(s_mm) == pytest.approx(c, abs=1e-6)
        assert ps.spacing_for(0.0) == ps.SPARSEST_SPACING_MM     # clamps
        assert ps.spacing_for(2.0) == ps.FULL_SPACING_MM

    def test_levels_run_sparse_to_solid_evenly_in_look(self):
        lv = ps.coverage_levels(4)
        assert len(lv) == 4
        assert lv[0] == ps.MIN_COVERAGE and lv[-1] == 1.0
        assert lv == sorted(lv)
        # evenly spaced in Delta-E from the fabric, not in coverage: the
        # dark end is crowded in coverage terms
        lab = [ps._lab_from_linear(np.ones(3) * (1 - c))[0] for c in lv]
        steps = np.diff(lab)
        assert np.ptp(steps) < 1.5
        assert lv[-1] - lv[-2] < lv[1] - lv[0]

    def test_levels_the_machine_cannot_tell_apart_are_merged(self):
        lv = ps.coverage_levels(12)
        sp = [ps.spacing_for(c) for c in lv]
        assert all(a - b >= ps.SPACING_STEP_MM - 1e-9 for a, b in itertools.pairwise(sp))
        assert len(lv) < 12

    def test_layered_mix_is_top_covers_bottom(self):
        fab, a, b = (255, 255, 255), (255, 0, 0), (0, 0, 255)
        lv = [[0.5], [0.5]]
        cands = ps._candidates_layered(fab, [a, b], lv)
        stacked = [c for c, mix in cands if len(mix) == 2]
        assert len(stacked) == 1
        lf, la, lb = (ps._to_linear(np.array(x)) for x in (fab, a, b))
        assert np.allclose(stacked[0], lf * .25 + la * .25 + lb * .5)


class TestMergeRegions:
    def test_speck_joins_the_most_similar_neighbour_not_the_majority(self):
        lbl = np.zeros((20, 20), dtype=int)
        lbl[:, 10:] = 2
        lbl[9:11, 9:11] = 1          # 4 px speck: 2 px border on 0, 2 on 2
        lbl[8:12, 8] = 0              # tilt the border majority to label 0
        dist = np.array([[0, 30, 40], [30, 0, 3], [40, 3, 0]], float)
        out, n = ps.merge_regions(lbl, dist, min_area_px=6, min_width_px=0)
        assert n >= 1
        assert (out[9:11, 9:11] == 2).all()     # nearest colour, label 2


class TestDocument:
    def test_every_fill_carries_the_tone_attributes(self, tmp_path):
        r = ps.photo_stitch(gradient_png(tmp_path / "g.png"), width_mm=40, gray=True,
                            levels=4, min_area_mm2=2)
        els = paths(ps.build_document(r))
        assert els
        for e in els:
            assert e.get(f"{INK}fill_method") == "tatami_fill"
            assert e.get(f"{INK}fill_underlay") == "false"
            sp = float(e.get(f"{INK}row_spacing_mm"))
            assert ps.FULL_SPACING_MM <= sp <= ps.SPARSEST_SPACING_MM
            sparse = ps._coverage_at(sp) < ps.UNDERPATH_MIN_COVERAGE
            assert (e.get(f"{INK}underpath") == "false") == sparse
            assert ps._valid_area(e.get("d"))

    def test_darker_photo_gets_denser_rows(self, tmp_path):
        r = ps.photo_stitch(gradient_png(tmp_path / "g.png"), width_mm=40, gray=True,
                            levels=4, min_area_mm2=2)
        by_x = sorted((reg.centroid[0], reg.spacing_mm) for reg in r.regions)
        spacings = [s for _x, s in by_x]
        assert spacings == sorted(spacings, reverse=True)
        assert len(set(spacings)) >= 3

    def test_white_fabric_gets_black_thread_dark_gets_white(self, tmp_path):
        g = gradient_png(tmp_path / "g.png")
        assert ps.photo_stitch(g, width_mm=40, gray=True).threads == [(0, 0, 0)]
        assert ps.photo_stitch(g, width_mm=40, gray=True,
                               fabric="#101010").threads == [(255, 255, 255)]

    def test_layered_threads_cross(self, tmp_path):
        img = np.zeros((120, 240, 3), np.uint8)
        img[:, :120] = (200, 40, 40)
        img[:, 120:] = (40, 40, 200)
        img[40:80] = (120, 40, 120)
        Image.fromarray(img).save(tmp_path / "c.png")
        r = ps.photo_stitch(tmp_path / "c.png", width_mm=40, layered=True,
                            threads=["#c82828", "#2828c8"], min_area_mm2=2)
        angles = {reg.thread: reg.angle for reg in r.regions}
        assert len(angles) == 2
        assert abs(angles[0] - angles[1]) % 180 == pytest.approx(90)

    def test_region_angle_follows_strokes(self, tmp_path):
        img = np.asarray(Image.open(stripes_png(tmp_path / "s.png", 30)), float) / 255
        a = ps.region_angle(img, np.ones(img.shape, bool), fallback=45)
        assert a == pytest.approx(30, abs=1.5)
        flat = np.full((50, 50), 0.5)
        assert ps.region_angle(flat, np.ones(flat.shape, bool), fallback=45) == 45


# ---- engine ----------------------------------------------------------------------

def _row_angles(blocks, min_px=5.0):
    out = Counter()
    for b in blocks:
        for p in b["paths"]:
            for (x0, y0), (x1, y1) in itertools.pairwise(p):
                if math.hypot(x1 - x0, y1 - y0) > min_px:
                    out[round(math.degrees(math.atan2(-(y1 - y0), x1 - x0)) % 180)] += 1
    return out


@needs_binary
class TestEngineContract:
    def test_measured_coverage_matches_each_level(self, tmp_path):
        from cli_anything_inkstitch.binary import discover
        r = ps.photo_stitch(gradient_png(tmp_path / "g.png", 480, 240), width_mm=80,
                            gray=True, levels=4, min_area_mm2=2)
        tree = ps.build_document(r)
        tree.write(str(tmp_path / "g.svg"))
        rows = ps.measure_levels(tree, ps.plan_blocks(str(tmp_path / "g.svg"), discover()))
        assert len(rows) >= 3
        for row in rows:
            assert row["measured"] == pytest.approx(row["target"], abs=0.04), row

    def test_rows_follow_the_photo_only_when_asked(self, tmp_path):
        """Differential: same photo, fixed 45 vs follow-direction -> the
        engine's rows move from 45 to the stripes' 30 degrees."""
        from cli_anything_inkstitch.binary import discover
        src = stripes_png(tmp_path / "s.png", 30)
        got = {}
        for follow in (False, True):
            r = ps.photo_stitch(src, width_mm=40, gray=True, levels=3,
                                min_area_mm2=2, follow_direction=follow)
            out = tmp_path / f"s{follow}.svg"
            ps.build_document(r).write(str(out))
            got[follow] = _row_angles(ps.plan_blocks(str(out), discover())).most_common(1)[0][0]
        assert got[False] == 45
        assert abs(got[True] - 30) <= 1

    def test_stacked_layers_render_as_the_model_only_when_crossing(self, tmp_path):
        """The layered mix assumes crossing rows: two 0.6 mm layers at 0/90
        render near the model; the same at 45/45 do not (why paint gives
        each thread its own angle)."""
        from cli_anything_inkstitch.binary import discover
        from cli_anything_inkstitch.trace.image_import import srgb_to_lab
        px = 96 / 25.4
        A, B = (220, 40, 0), (0, 40, 200)

        def sq(i, col, ang):
            return (f'<path id="{i}" d="M {5*px} {5*px} h {30*px} v {30*px} h {-30*px} z" '
                    f'style="fill:{ps.hex_of(col)}" inkstitch:row_spacing_mm="0.6" '
                    f'inkstitch:angle="{ang}" inkstitch:fill_underlay="false" '
                    f'inkstitch:underpath="false"/>')

        def de(aa, ab):
            svg = (f'<svg xmlns="http://www.w3.org/2000/svg" '
                   f'xmlns:inkstitch="http://inkstitch.org/namespace" width="40mm" '
                   f'height="40mm" viewBox="0 0 {40*px} {40*px}"><metadata>'
                   f'<inkstitch:inkstitch_svg_version>3</inkstitch:inkstitch_svg_version>'
                   f'</metadata><g id="ga">{sq("a", A, aa)}</g><g id="gb">{sq("b", B, ab)}</g></svg>')
            f = tmp_path / f"st{aa}_{ab}.svg"
            f.write_text(svg)
            ren = ps.render_plan(ps.plan_blocks(str(f), discover()), (40, 40),
                                 (255, 255, 255), px_per_mm=8)
            m = ps._to_linear(np.asarray(ren))[80:240, 80:240].reshape(-1, 3).mean(0)
            c = ps._coverage_at(0.6)
            pred = (np.ones(3) * (1 - c) ** 2 + ps._to_linear(np.array(A)) * c * (1 - c)
                    + ps._to_linear(np.array(B)) * c)
            return float(np.linalg.norm(srgb_to_lab(ps._to_srgb8(m))
                                        - srgb_to_lab(ps._to_srgb8(pred))))
        crossing, parallel = de(0, 90), de(45, 45)
        assert crossing < 6
        assert parallel > 3 * crossing


@needs_binary
class TestCommand:
    def test_photo_stitch_end_to_end_no_loose_thread(self, tmp_path):
        """Differential on trims: --no-trims leaves same-colour jumps as
        loose thread; the default runs the engine's Jump to Trim and the
        longest uncut thread drops to stitch length."""
        from cli_anything_inkstitch.cli import root
        from cli_anything_inkstitch.engine_output import decode_machine_file
        img = np.full((200, 200), 255, np.uint8)
        # squares ~10 mm apart: far jumps the machine file trims on its own
        # (70 px apart: 3 trims with or without the tool), nearer ones not
        for cx in (40, 160):
            for cy in (40, 160):
                img[cy - 20:cy + 20, cx - 20:cx + 20] = 40
        Image.fromarray(img, "L").save(tmp_path / "dots.png")
        longest = {}
        for flag in ("--trims", "--no-trims"):
            proj = tmp_path / f"p{flag}.json"
            res = CliRunner().invoke(root, [
                "--json", "photo", "stitch", "--project", str(proj),
                "--image", str(tmp_path / "dots.png"), "--width-mm", "50", "--gray",
                "--svg-out", str(tmp_path / f"p{flag}.svg"), flag])
            assert res.exit_code == 0, res.output
            payload = json.loads(res.output)
            assert payload["mode"] == "gray" and payload["regions"] == 4
            out = tmp_path / f"p{flag}.dst"
            res = CliRunner().invoke(root, ["--json", "--project", str(proj), "export",
                                            "file", "--format", "dst", "--out", str(out),
                                            "--no-engine-check"])
            assert res.exit_code == 0, res.output
            longest[flag] = decode_machine_file(str(out))["longest_thread_mm"]
        assert longest["--no-trims"] > 15
        assert longest["--trims"] < 4
