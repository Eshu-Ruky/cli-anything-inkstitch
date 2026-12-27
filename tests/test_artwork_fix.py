"""`artwork fix`: real faults in a real design, sewn by the engine, scored,
fixed and scored again."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from lxml import etree

pytest.importorskip("resvg_py")

from cli_anything_inkstitch.binary import discover  # noqa: E402
from cli_anything_inkstitch.cli import root  # noqa: E402
from cli_anything_inkstitch.embroidery import artwork_fix as af  # noqa: E402

pytestmark = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not found")

INK = "{http://inkstitch.org/namespace}"
NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
SHAPES = {"a": ("M5,5 H17 V20 H5 Z", "#c81e1e"), "b": ("M25,5 H37 V20 H25 Z", "#c81e1e"),
          "c": ("M45,5 H55 V20 H45 Z", "#1e46c8")}


def doc(shapes, attrs=None, extra=""):
    attrs = attrs or {}
    base = 'inkstitch:trim_after="True" inkstitch:fill_underlay="False"'
    return (f'<svg {NS} width="60mm" height="25mm" viewBox="0 0 60 25">'
            + "".join(f'<path id="{i}" d="{d}" style="fill:{c}" {attrs.get(i, base)}/>'
                      for i, (d, c) in shapes.items()) + extra + "</svg>")


@pytest.fixture()
def make(tmp_path):
    art = tmp_path / "art.svg"
    art.write_text(doc(SHAPES).replace("inkstitch:", "data-"))

    def build(svg_text):
        svg, proj = tmp_path / "d.svg", tmp_path / "d.json"
        svg.write_text(svg_text)
        run("document", "open", "--svg", svg, "--project", proj)
        return svg, proj, art
    return build


def run(*args, ok=True):
    r = CliRunner().invoke(root, ["--json", *map(str, args)])
    assert (r.exit_code == 0) == ok, r.output
    return json.loads(r.output) if ok else r.output


def fix(proj, art, *more):
    return run("--project", proj, "artwork", "fix", "--art", art, *more)


def canon(svg):
    return etree.tostring(etree.parse(str(svg)), method="c14n")


def test_a_good_design_is_left_alone(make):
    svg, proj, art = make(doc(SHAPES))
    before = svg.read_bytes()
    got = fix(proj, art)
    assert got["status"] == "passed" and got["rounds"] == [] and not got["written"]
    assert svg.read_bytes() == before


def test_missing_shape_wrong_colour_and_loose_thread(make, tmp_path):
    wrong = {k: v for k, v in SHAPES.items() if k != "c"} | {"b": (SHAPES["b"][0], "#14a03c")}
    svg, proj, art = make(doc(wrong, {"a": 'inkstitch:fill_underlay="False"'}))
    before = canon(svg)
    log = tmp_path / "log.jsonl"
    dry = fix(proj, art, "--dry-run", "--log", log)
    assert dry["score"] >= 8 and canon(svg) == before and not log.exists()
    got = fix(proj, art, "--log", log)
    assert got["score_before"] < 8 <= got["score"] and got["written"]
    assert got["score"] == dry["score"]
    # the real project really sews that: score it afresh
    assert run("--project", proj, "artwork", "check", "--art", art)["score"] == got["score"]
    sewn = {e.get("id"): af._paint_of(e, "fill") for e in etree.parse(str(svg)).getroot()}
    assert sewn["b"] == "#c81e1e" and sewn["art_fix_1"] == "#1e46c8"
    entry = json.loads(log.read_text())
    assert {m["mistake"] for m in entry["mistakes"]} >= {"missing", "color"}
    run("--project", proj, "session", "undo")
    assert canon(svg) == before


def test_loose_thread_gets_a_trim(make):
    svg, proj, art = make(doc(SHAPES, {"a": 'inkstitch:fill_underlay="False"'}))
    got = fix(proj, art)
    assert got["score_before"] < 8 <= got["score"]
    a = next(e for e in etree.parse(str(svg)).getroot() if e.get("id") == "a")
    assert a.get(INK + "trim_after") == "True"


def test_fabric_and_fixes_are_one_undo(make):
    svg, proj, art = make(doc(SHAPES, {"a": 'inkstitch:fill_underlay="False"'}))
    before = canon(svg)
    got = fix(proj, art, "--fabric", "twill")
    assert got["written"] and got["fabric"] == "twill" and got["set_fabric"]["elements_changed"]
    run("--project", proj, "session", "undo")
    assert canon(svg) == before


def test_rows_too_far_apart(make):
    gap = 'inkstitch:trim_after="True" inkstitch:fill_underlay="False" inkstitch:row_spacing_mm="1.6"'
    svg, proj, art = make(doc(SHAPES, {"c": gap}))
    got = fix(proj, art)
    assert got["score_before"] < 8 <= got["score"], got["spots"]
    c = next(e for e in etree.parse(str(svg)).getroot() if e.get("id") == "c")
    assert float(c.get(INK + "row_spacing_mm")) < 0.5


def test_an_extra_shape_goes_to_a_person(make):
    """Nothing the loop may do: it never deletes a shape."""
    svg, proj, art = make(doc(SHAPES | {"x": ("M20,9 H23 V16 H20 Z", "#c81e1e")}))
    before = svg.read_bytes()
    got = fix(proj, art)
    assert got["status"] == "needs_review" and got["review"] and svg.read_bytes() == before
    assert got["spots"][0]["elements"] == ["x"]
    assert len(got["rounds"]) <= 4
    run("--project", proj, "artwork", "fix", "--art", art, "--strict", ok=False)


def test_outside_check_can_stop_a_pass_and_fix_last(make, monkeypatch):
    svg, proj, art = make(doc(SHAPES))
    seen = []

    def check(project_file):
        text = open(json.load(open(project_file))["svg_path"]).read()
        bad = 'max_stitch_length_mm="3"' not in text
        seen.append(bad)
        return {"applies": True, "ok": not bad, "columns": [{"id": "a"}], "findings": [
            {"severity": "error", "object": "a", "check": "demo", "message": "too long", "source": "puff",
             "fix": {"command": "params set --id a --stitch-type auto_fill --max_stitch_length_mm 3",
                     "auto": auto, "note": ""}}] if bad else []}
    import types
    mod = types.ModuleType("fake_puff")
    mod.check = check
    monkeypatch.setitem(__import__("sys").modules, "fake_puff", mod)
    mod.__spec__ = __import__("importlib.machinery", fromlist=["x"]).ModuleSpec("fake_puff", None)
    monkeypatch.setattr(af, "OUTSIDE_CHECKS", {"puff": ("fake_puff", "check")})
    auto = False
    got = fix(proj, art)
    assert got["score"] >= 8 and got["status"] == "needs_review" and "puff: too long" in got["review"]
    auto = True
    assert fix(proj, art, "--tries", "0")["status"] == "needs_review"      # only scores
    got = fix(proj, art)
    assert "a" not in {f["object"] for f in got["pull_risk"]["findings"]}      # still protected
    assert got["status"] == "passed" and got["written"] and 'max_stitch_length_mm="3"' in svg.read_text()


def test_real_puff_passes_and_is_repaired(make, tmp_path):
    """With the real puff check: dense stitches over foam are no fault, and a
    column that lost its puff settings gets them back."""
    pytest.importorskip("cli_anything_inkstitch.embroidery.puff_check")
    bar = '<path id="{}" d="M{},5 L{},45 M{},5 L{},45 M{},25 L{},25" inkstitch:satin_column="True" ' \
          'style="fill:none;stroke:#1e46c8;stroke-width:0.1"/>'
    size = 'width="60mm" height="50mm" viewBox="0 0 60 50"'
    svg, proj, art = make(f'<svg {NS} {size}>' + "".join(
        bar.format(i, x, x, x + 5, x + 5, x, x + 5) for i, x in (("p", 10), ("q", 30))) + "</svg>")
    art.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" {size}>' + "".join(
        f'<rect x="{x}" y="5" width="5" height="40" fill="#1e46c8"/>' for x in (10, 30)) + "</svg>")
    run("--project", proj, "tools", "puff", "--ids", "p,q")
    assert fix(proj, art)["status"] == "passed"
    run("--project", proj, "params", "set", "--id", "p", "--zigzag_spacing_mm", "0.4")
    got = fix(proj, art)
    assert got["status"] == "passed" and got["written"] and got["rounds"][-1]["fixes"] == ["puff"]


def test_batch_reports_every_design(make, tmp_path):
    folder, out = tmp_path / "in", tmp_path / "out"
    folder.mkdir()
    (folder / "good one.svg").write_text(doc(SHAPES).replace("inkstitch:", "data-"))
    (folder / "broken.png").write_text("not a picture")
    (folder / "designs.csv").write_text("file,width_mm,fabric\ngood one.svg,60,twill\n")
    log = tmp_path / "log.jsonl"
    got = run("artwork", "batch", folder, "--out", out, "--log", log)
    assert (got["designs"], got["failed"]) == (2, 1)
    good = next(r for r in got["results"] if r["file"] == "good one.svg")
    assert good["fabric"] == "twill" and good["score"] >= 8 and (out / good["machine_file"]).exists()
    page = (out / "report.html").read_text()
    assert "good one.svg" in page and "broken.png" in page
    assert json.loads(log.read_text())["design"] == "good_one"


def test_batch_rejects_a_bad_list(tmp_path):
    (tmp_path / "designs.csv").write_text("file\nnope.svg\n")
    out = run("artwork", "batch", tmp_path, "--out", tmp_path / "o", ok=False)
    assert "nope.svg is not in the folder" in out
