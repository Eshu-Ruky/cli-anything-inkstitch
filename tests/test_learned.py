"""The mistakes log, proposals, approval, rollback, and what set-fabric does
with a learned default."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import learned

INK = "{http://inkstitch.org/namespace}"
SVG = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"
 width="60mm" height="40mm" viewBox="0 0 60 40">
<path id="f" d="M5,5 H25 V25 H5 Z" style="fill:#c00"/>
<path id="s" d="M30,5 L30,30 M33,5 L33,30 M30,17 L33,17" inkstitch:satin_column="True"
 style="fill:none;stroke:#00c;stroke-width:0.1"/></svg>"""


def entry(design, value="0.22", worked=True, param="row_spacing_mm", kind="fill", **m):
    return {"design": design, "fabric": "knit", "score_before": 5.0, "score_after": 9.0,
            "mistakes": [{"element_kind": kind, "mistake": "missing", "set": {param: value},
                          "worked": worked, **m}], "not_fixed": []}


@pytest.fixture()
def files(tmp_path, monkeypatch):
    monkeypatch.setenv(learned.DEFAULTS_ENV, str(tmp_path / "learned.json"))
    monkeypatch.setenv(learned.LOG_ENV, str(tmp_path / "log.jsonl"))
    return tmp_path


def run(*args):
    r = CliRunner().invoke(root, ["--json", *map(str, args)])
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


def test_the_shipped_file_is_empty_and_valid():
    path = learned.Path(learned.__file__).parent.parent / "data" / "learned_defaults.json"
    assert json.loads(path.read_text()) == {"changes": []}


def test_needs_several_designs_and_a_fix_that_works():
    assert learned.propose([entry("a"), entry("a"), entry("a")]) == []
    assert learned.propose([entry("a"), entry("b"), entry("c", worked=False)]) == []
    (p,) = learned.propose([entry(d) for d in "abc"])
    assert (p["fabric"], p["kind"], p["param"], p["value"]) == ("knit", "fill", "row_spacing_mm", "0.22")


def test_a_repair_to_the_fabrics_own_value_teaches_nothing():
    from cli_anything_inkstitch.embroidery.fabric import FILL_FABRICS
    own = f"{float(FILL_FABRICS['knit']['row_spacing_mm']):g}"
    assert learned.propose([entry(d, value=own) for d in "abc"]) == []


def test_trims_never_become_a_default():
    assert learned.propose([entry(d, value="True", param="trim_after") for d in "abc"]) == []


def test_satins_are_grouped_by_width():
    votes = [entry(d, "0.1", param="pull_compensation_mm", kind="satin", width_mm=w)
             for d, w in (("a", 1.2), ("b", 1.5), ("c", 3.0))]
    assert learned.propose(votes) == []
    (p,) = learned.propose([*votes, entry("d", "0.1", param="pull_compensation_mm", kind="satin",
                                          width_mm=1.0)])
    assert p["width_mm"] == [0.0, 2.0]


def test_a_cut_short_log_line_is_skipped(files):
    learned.log(entry("a"))
    with open(files / "log.jsonl", "a") as f:
        f.write('{"design": "b"')
    assert [e["design"] for e in learned.read_log()] == ["a"]


def test_approve_apply_and_roll_back_one(files):
    svg, proj = files / "d.svg", files / "d.json"
    svg.write_text(SVG)
    run("document", "open", "--svg", svg, "--project", proj)
    run("--project", proj, "document", "set-fabric", "knit")

    def value(i, name):
        return next(e for e in etree.parse(str(svg)).getroot().iter()
                    if e.get("id") == i).get(INK + name)
    before = etree.tostring(etree.parse(str(svg)))
    for d in "abc":
        learned.log(entry(d))
        learned.log(entry(d, "0.15", param="pull_compensation_mm", kind="satin", width_mm=3.0))
    assert run("learn", "mistakes")["designs"] == 6
    assert len(run("learn", "propose")["proposals"]) == 2
    assert not (files / "learned.json").exists()             # proposing changes nothing
    run("--project", proj, "document", "set-fabric", "knit")
    assert etree.tostring(etree.parse(str(svg))) == before

    first = run("learn", "approve", 1, "--by", "Ruky")["approved"]
    second = run("learn", "approve", 1)["approved"]          # the first is no longer proposed
    assert {first["param"], second["param"]} == {"row_spacing_mm", "pull_compensation_mm"}
    assert run("learn", "propose")["proposals"] == []
    run("--project", proj, "document", "set-fabric", "knit")
    assert value("f", "row_spacing_mm") == "0.22" and value("s", "pull_compensation_mm") == "0.15"

    fill = first if first["kind"] == "fill" else second
    run("learn", "rollback", fill["id"], "--reason", "sewed out stiff")
    listed = {c["id"]: c for c in run("learn", "list")["changes"]}
    assert len(listed) == 2 and listed[fill["id"]]["status"] == "rolled_back"
    run("--project", proj, "document", "set-fabric", "knit")
    old = next(e for e in etree.fromstring(before).iter() if e.get("id") == "f")
    assert value("f", "row_spacing_mm") == old.get(INK + "row_spacing_mm")
    assert value("s", "pull_compensation_mm") == "0.15"      # the other one stays


def test_a_hand_set_value_beats_a_learned_one(files):
    svg, proj = files / "d.svg", files / "d.json"
    svg.write_text(SVG.replace('id="f"', 'id="f" inkstitch:row_spacing_mm="0.31"'))
    run("document", "open", "--svg", svg, "--project", proj)
    learned.approve(learned.propose([entry(d) for d in "abc"])[0])
    run("--project", proj, "document", "set-fabric", "knit")
    assert 'row_spacing_mm="0.31"' in svg.read_text()


def test_unknown_change(files):
    r = CliRunner().invoke(root, ["--json", "learn", "rollback", "L-nope"])
    assert r.exit_code != 0 and "learn list" in r.output
