"""G-7: `photo sfumato`. The tone model is held to the plan it makes (controls
with a known answer first), the engine to our nodes."""

from __future__ import annotations

import json
import math

import numpy as np
import pytest
from click.testing import CliRunner
from lxml import etree
from PIL import Image
from shapely.geometry import LineString, box
from shapely.ops import unary_union

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery.coverage import THREAD_WIDTH_MM
from cli_anything_inkstitch.trace import sfumato as sf

INK = "{http://inkstitch.org/namespace}"
needs_engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")


def _covered(lines, x0, y0, x1, y1):
    win = box(x0, y0, x1, y1)
    return unary_union([LineString(ln).buffer(THREAD_WIDTH_MM / 2) for ln in lines]
                       ).intersection(win).area / win.area


def _lin(rgb):
    return sf._to_linear(np.array(rgb, dtype=np.uint8))


@pytest.mark.parametrize("share", [0.15, 0.35, 0.6, 0.85])
def test_flat_tones_cover_what_they_should(share):
    want = np.full((75, 75), float(sf.demand(np.array(share), np.array(0.0))))
    lines = sf.wander(want, 0.4, seed=1)
    assert _covered(lines, 3, 3, 27, 27) == pytest.approx(share, abs=0.07)
    seg = [math.dist(a, b) for ln in lines for a, b in zip(ln, ln[1:])]
    assert max(seg) <= sf.MAX_STEP_MM + 1e-6 and min(seg) >= 0.4


def test_bare_stays_bare_and_the_same_seed_repeats():
    want = np.zeros((75, 100))
    want[:, 50:] = float(sf.demand(np.array(0.6), np.array(0.0)))
    lines = sf.wander(want, 0.4, seed=3)
    assert _covered(lines, 0, 0, 18, 30) < 0.01 < 0.4 < _covered(lines, 22, 2, 38, 28)
    assert lines == sf.wander(want, 0.4, seed=3)
    assert sf.wander(np.zeros((20, 20)), 0.4) == []


def test_thread_shares_mix_to_the_colour():
    threads = [(200, 60, 40), (40, 60, 160), (0, 0, 0)]
    white = _lin((255, 255, 255))
    target = np.stack([white, white + 0.5 * (_lin(threads[0]) - white), _lin((0, 0, 0))])[None]
    c = sf.thread_shares(target, (255, 255, 255), threads)[0]
    assert c.min() >= 0 and c.sum(axis=1).max() <= sf.MAX_COVER + 1e-9
    assert c[0].sum() < 0.02                        # fabric's own colour: no thread
    assert c[1][0] == pytest.approx(0.5, abs=0.15) and c[1][1:].max() < 0.1
    assert c[2][2] > 0.85                           # black: the black thread


def test_an_earlier_thread_is_raised_for_what_hides_it():
    assert sf.demand(np.array(0.3), np.array(0.5)) > sf.demand(np.array(0.3), np.array(0.0))
    assert sf.demand(np.array(0.02), np.array(0.0)) == 0


def _photo(path):
    """Left pale, right dark, a red disc in the middle."""
    a = np.zeros((120, 160, 3), np.uint8)
    a[:, :80], a[:, 80:] = 225, 60
    yy, xx = np.mgrid[:120, :160]
    a[(yy - 60) ** 2 + (xx - 80) ** 2 < 30 ** 2] = (200, 40, 40)
    Image.fromarray(a).save(path)
    return str(path)


def _run(tmp_path, *a, ok=True):
    r = CliRunner().invoke(root, ["--json", "photo", "sfumato", "--project", str(tmp_path / "p.json"),
                                  "--image", _photo(tmp_path / "i.png"), "--width-mm", "40", *a])
    assert (r.exit_code == 0) == ok, r.output
    return json.loads(r.output) if ok else r.output


def test_refusals(tmp_path):
    assert "exactly one" in _run(tmp_path, "--height-mm", "30", ok=False)
    r = CliRunner().invoke(root, ["photo", "sfumato", "--project", str(tmp_path / "p.json"),
                                  "--image", "nope.png", "--width-mm", "40"])
    assert "image not found" in r.output


@needs_engine
def test_the_engine_sews_the_wander(tmp_path):
    r = _run(tmp_path, "--colors", "4", "--check", str(tmp_path / "c.png"),
             "--preview", str(tmp_path / "p.png"))
    assert 2 <= len(r["threads"]) <= 4 and r["check"]["color_blocks"] == len(r["threads"])
    # every node is a needle drop; the rest are tie-ins and tie-offs
    lines = sum(t["lines"] for t in r["threads"])
    assert r["stitches"] <= r["check"]["stitches"] <= r["stitches"] + 14 * lines + 10
    assert r["check"]["fidelity"]["render_vs_prediction"] < 9
    assert r["needle_holes_per_mm2"]["densest"] < 5
    img = np.asarray(Image.open(tmp_path / "c.png").convert("L"), dtype=float)
    h, w = img.shape
    assert img[:, :w // 5].mean() > img[:, -w // 5:].mean() + 60
    # differential: as plain running stitch the same lines are resampled
    svg = tmp_path / "p.svg"
    tree = etree.parse(str(svg))
    from cli_anything_inkstitch.trace import photo_stitch as ps
    for e in tree.getroot().iter():
        e.attrib.pop(INK + "stroke_method", None)
    other = tmp_path / "run.svg"
    tree.write(str(other))
    n = sum(len(p) for b in ps.plan_blocks(str(other), discover()) for p in b["paths"])
    assert abs(n - r["check"]["stitches"]) > 50
