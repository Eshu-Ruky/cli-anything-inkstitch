"""P9-2k: `document apply-name-tokens` — stitch settings from layer/object names.

Each token must reach the engine as the param the typed CLI would write
(rule 3: the token route and `params set` give the same stitches), and a
token the engine cannot honour is refused with nothing written.
"""

from __future__ import annotations

import hashlib
import json
import pathlib

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import name_tokens as N
from cli_anything_inkstitch.engine_output import decode_machine_file
from cli_anything_inkstitch.schema.cache import load_schema
from cli_anything_inkstitch.schema.validate import validate_param

needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _ok(*a):
    r = _cli(*a)
    assert r.exit_code == 0, r.output
    return json.loads(r.stdout)


def _project(tmp_path, body, name="d", w=100, h=60):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    _ok("document", "open", "--project", proj, "--svg", str(svg))
    return proj, svg


def _dst(tmp_path, proj, name):
    out = str(tmp_path / f"{name}.dst")
    _ok("export", "file", "--project", proj, "--format", "dst", "--out", out,
        "--no-engine-check")
    return out


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def square(eid, label=None, x=10, fill="#c00", stroke="none"):
    lab = f' inkscape:label="{label}"' if label else ""
    return (f'<path id="{eid}"{lab} d="M {x},10 H {x + 30} V 40 H {x} Z" '
            f'style="fill:{fill};stroke:{stroke};stroke-width:0.5"/>')


# ---- parsing (no engine) ----

def test_illustrator_escapes_and_underscores():
    t = N.parse_tokens("logo_fill_a_x3D_45_s_x3D_0_x2E_35")
    assert t["type"] == "fill"
    assert t["params"] == {"a": "45", "s": "0.35"}
    assert t["words"] == ["logo"]


def test_stroke_prefix():
    t = N.parse_tokens("outline stroke.satin stroke.w=1.5")
    assert t["type"] is None
    assert t["stroke"] == {"type": "satin", "params": {"w": "1.5"}}


@pytest.mark.parametrize("name,why", [
    ("logo q=1", "unknown setting"),
    ("logo satn", "did you mean 'satin'"),
    ("logo border", "geometry conversion"),
    ("logo o=2", "tools sequence"),
    ("logo stroke.fill", "a stroke can be"),
    ("logo a=", "no value"),
])
def test_refused_tokens(name, why):
    with pytest.raises(N.TokenError, match=why):
        N.parse_tokens(name)


def test_plain_names_are_not_tokens():
    t = N.parse_tokens("path123")
    assert not N._has_tokens(t) and t["words"] == ["path123"]


def test_group_tokens_apply_to_children_and_children_win():
    from lxml import etree
    svg = etree.fromstring(
        f'<svg {NS}><g id="g" inkscape:label="fill a=45 s=0.3">'
        f'{square("one")}{square("two", "a=90")}</g>{square("plain", x=50)}</svg>')
    found = {e.get("id"): t for e, t in N.collect(svg)[0]}
    assert set(found) == {"one", "two"}
    assert found["one"]["params"] == {"a": "45", "s": "0.3"}
    assert found["two"]["params"] == {"a": "90", "s": "0.3"}


@pytest.mark.parametrize("stype,raw", [
    ("auto_fill", {"a": "45", "s": "0.3", "l": "3", "pc": "0.2", "u": "0"}),
    ("auto_fill", {"fu": "rows"}),
    ("contour_fill", {"s": "0.3", "l": "3"}),
    ("satin_column", {"s": "0.4", "pc": "0.2", "ul": "center+zigzag", "ss": "0",
                      "split": "7"}),
    ("satin_column", {"u": "0"}),
    ("running_stitch", {"l": "2", "r": "3"}),
    ("running_stitch", {"r": "2"}),
])
def test_every_translation_is_a_schema_param(stype, raw):
    """Rule 2: the names come from the engine schema, not from us."""
    schema = load_schema()
    params, _style = N.to_params(stype, raw)
    for k, v in params.items():
        validate_param(schema["stitch_types"][stype], k, v)


@pytest.mark.parametrize("stype,raw,why", [
    ("satin_column", {"a": "45"}, "does not apply"),
    ("auto_fill", {"w": "3"}, "does not apply"),
    ("auto_fill", {"fu": "walk"}, "rows only"),
    ("running_stitch", {"r": "4"}, "odd number"),
    ("satin_column", {"u": "1"}, "ul="),
])
def test_inapplicable_tokens_are_refused(stype, raw, why):
    with pytest.raises(N.TokenError, match=why):
        N.to_params(stype, raw)


# ---- the command (no engine) ----

def test_a_refused_token_writes_nothing(tmp_path):
    proj, svg = _project(tmp_path, square("a", "fill a=45") + square("b", "satin a=45", x=50))
    before = _sha(svg)
    r = _cli("document", "apply-name-tokens", "--project", proj)
    assert r.exit_code != 0 and "does not apply" in r.output
    assert _sha(svg) == before          # the good element was not written either


def test_one_undo_step(tmp_path):
    proj, svg = _project(tmp_path, square("a", "fill a=45 t=00f"))
    before = svg.read_text()
    p = _ok("document", "apply-name-tokens", "--project", proj)
    assert p["applied"][0]["changed"]["angle"] == "45"
    assert 'inkstitch:angle="45"' in svg.read_text() and "fill:#0000ff" in svg.read_text()
    _ok("session", "undo", "--project", proj)
    assert 'inkstitch:angle' not in svg.read_text()
    assert svg.read_text().count("fill:#c00") == before.count("fill:#c00")


def test_dry_run_changes_nothing(tmp_path):
    proj, svg = _project(tmp_path, square("a", "fill a=45"))
    before = _sha(svg)
    p = _ok("document", "apply-name-tokens", "--project", proj, "--dry-run")
    assert p["count"] == 1 and _sha(svg) == before


# ---- against the engine ----

@needs_binary
def test_token_route_sews_like_params_set(tmp_path):
    body = square("a", "fill a=45 s=0.4 u=0")
    proj, _ = _project(tmp_path, body, name="tok")
    _ok("document", "apply-name-tokens", "--project", proj)
    by_token = pathlib.Path(_dst(tmp_path, proj, "tok")).read_bytes()

    proj2, _ = _project(tmp_path, square("a"), name="typed")
    _ok("params", "set", "--project", proj2, "--id", "a", "--stitch-type", "auto_fill",
        "--angle=45", "--row-spacing-mm=0.4", "--fill-underlay=False")
    typed = pathlib.Path(_dst(tmp_path, proj2, "typed")).read_bytes()
    assert by_token[512:] == typed[512:]      # same stitches (header holds the name)

    # control: the angle is not ignored
    proj3, _ = _project(tmp_path, square("a", "fill a=0 s=0.4 u=0"), name="flat")
    _ok("document", "apply-name-tokens", "--project", proj3)
    flat = pathlib.Path(_dst(tmp_path, proj3, "flat")).read_bytes()
    assert flat[512:] != typed[512:]


@needs_binary
def test_satin_width_token_sets_the_sewn_width(tmp_path):
    widths = {}
    for w in (3, 6):
        body = (f'<path id="t" inkscape:label="satin w={w} u=0" d="M 10,30 H 80" '
                'style="fill:none;stroke:#000;stroke-width:0.3"/>')
        proj, _ = _project(tmp_path, body, name=f"w{w}")
        _ok("document", "apply-name-tokens", "--project", proj)
        widths[w] = decode_machine_file(_dst(tmp_path, proj, f"w{w}"))["bounding_box"]["height_mm"]
    assert abs(widths[3] - 3.0) < 0.5, widths
    assert abs(widths[6] - 6.0) < 0.5, widths


@needs_binary
def test_skip_leaves_the_object_out(tmp_path):
    body = square("a") + square("b", "skip", x=50)
    proj, _ = _project(tmp_path, body, name="skip")
    _ok("document", "apply-name-tokens", "--project", proj)
    skipped = decode_machine_file(_dst(tmp_path, proj, "skip"))
    proj2, _ = _project(tmp_path, square("a"), name="alone")
    alone = decode_machine_file(_dst(tmp_path, proj2, "alone"))
    assert skipped["stitches"] == alone["stitches"]
    assert skipped["bounding_box"]["width_mm"] < 35


@needs_binary
def test_stroke_tokens_reach_the_stroke_of_a_filled_object(tmp_path):
    counts = {}
    for label in ("fill stroke.run", "fill stroke.run stroke.r=3"):
        proj, _ = _project(tmp_path, square("a", label, stroke="#000"), name=str(len(label)))
        _ok("document", "apply-name-tokens", "--project", proj)
        counts[label] = decode_machine_file(_dst(tmp_path, proj, str(len(label))))["stitches"]
    # a bean outline sews each stitch three times: ~2x more stitches on the 120 mm outline
    assert counts["fill stroke.run stroke.r=3"] - counts["fill stroke.run"] > 60, counts
