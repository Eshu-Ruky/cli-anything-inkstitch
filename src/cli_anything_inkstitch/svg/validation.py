"""Parse the SVG validation layer emitted by Ink/Stitch's troubleshoot extension."""

from __future__ import annotations

import re

from lxml import etree

from cli_anything_inkstitch.errors import ValidationError
from cli_anything_inkstitch.svg.attrs import INKSCAPE_NS, SVG_NS
from cli_anything_inkstitch.svg.geometry import PIXELS_PER_MM

CATEGORY_GROUP_IDS = {
    "__validation_errors__": "error",
    "__validation_warnings__": "warning",
    "__validation_ignored__": "type_warning",
}

_POINTER_RE = re.compile(r"[mM]\s*(-?[\d.]+)\s*[, ]\s*(-?[\d.]+)")


def parse_validation_layer(svg_bytes: bytes) -> dict:
    """Parse the SVG returned by the troubleshoot extension.

    Returns {"errors": [...], "warnings": [...], "type_warnings": [...], "issues": [...]}.
    Each issue dict has: category, name, label, x, y, x_mm, y_mm.
    """
    if not svg_bytes:
        return {"errors": [], "warnings": [], "type_warnings": [], "issues": []}
    try:
        root = etree.fromstring(svg_bytes)
    except etree.XMLSyntaxError as e:
        raise ValidationError(f"troubleshoot output not parseable as SVG: {e}") from e

    layer = root.find(f".//{{{SVG_NS}}}*[@id='__validation_layer__']")
    if layer is None:
        return {"errors": [], "warnings": [], "type_warnings": [], "issues": []}

    issues: list[dict] = []
    for cat_id, cat_name in CATEGORY_GROUP_IDS.items():
        cat_group = layer.find(f"./{{{SVG_NS}}}*[@id='{cat_id}']")
        if cat_group is None:
            continue
        for problem_group in cat_group.findall(f"./{{{SVG_NS}}}g"):
            problem_name = problem_group.get(f"{{{INKSCAPE_NS}}}label") or "Unknown"
            issues.extend(_extract_problem_group(problem_group, cat_name, problem_name))

    grouped = {"errors": [], "warnings": [], "type_warnings": []}
    for issue in issues:
        if issue["category"] == "error":
            grouped["errors"].append(issue)
        elif issue["category"] == "warning":
            grouped["warnings"].append(issue)
        else:
            grouped["type_warnings"].append(issue)
    grouped["issues"] = issues
    return grouped


def _extract_problem_group(group, category: str, problem_name: str) -> list[dict]:
    pointers = []
    texts = []
    for child in group:
        local = etree.QName(child.tag).localname
        if local == "path" and (child.get("id") or "").startswith("inkstitch__invalid_pointer__"):
            d = child.get("d") or ""
            m = _POINTER_RE.search(d)
            if m:
                pointers.append((float(m.group(1)), float(m.group(2))))
        elif local == "text":
            texts.append(_first_tspan_text(child))
    pointers.reverse()

    issues: list[dict] = []
    for i, (x, y) in enumerate(pointers):
        text = texts[i] if i < len(texts) else ""
        label = _extract_label_from_text(text, problem_name)
        issues.append({
            "category": category,
            "name": problem_name,
            "label": label,
            "x": x,
            "y": y,
            "x_mm": round(x / PIXELS_PER_MM, 3),
            "y_mm": round(y / PIXELS_PER_MM, 3),
        })
    return issues


def _first_tspan_text(text_elem) -> str:
    for child in text_elem.iter(f"{{{SVG_NS}}}tspan"):
        if child.text:
            return child.text
    return text_elem.text or ""


def _extract_label_from_text(tspan_text: str, problem_name: str) -> str:
    if not tspan_text:
        return ""
    stripped = tspan_text.strip()
    if stripped.startswith(problem_name):
        rest = stripped[len(problem_name):].strip()
        if rest.startswith("(") and rest.endswith(")"):
            return rest[1:-1]
    m = re.search(r"\(([^)]+)\)\s*$", stripped)
    return m.group(1) if m else ""


# lib/elements/satin_column.py validation_warnings: a satin of two rails alone
# always gets the first, and the second when the flattened rails differ in
# points, though the engine pairs their drawn nodes.
RUNG_WARNINGS = frozenset({"Satin has no rungs", "Unequal number of points"})

# How much longer than the column is wide a pair may be. Lettering columns
# read 1.0, at most 1.44 at a corner; a stitch lying 48 degrees over reads 1.5.
PAIR_SLANT_MAX = 1.5


def mark_harmless(root, issues: list[dict]) -> int:
    """Set ``harmless: True`` on the missing-rung warnings that change nothing.

    The lettering commands write satins as two rails with matching nodes, so
    one line of text brought 27-43 of these and could bury a real one (AU-7).
    Drawing the rungs in gives the same stitches (docs/evidence/P1-22), as
    long as the pairs the engine makes are the obvious ones: see
    _pairs_square. A satin it would sew slanted or twisted keeps its warning.  Issues need their ``id``
    (engine_output.attribute_issue_ids).  Returns how many were marked.
    """
    by_id = {el.get("id"): el for el in root.iter() if isinstance(el.tag, str) and el.get("id")}
    verdict: dict[str, bool] = {}
    n = 0
    for issue in issues:
        eid = issue.get("id")
        if issue["name"] not in RUNG_WARNINGS or eid not in by_id:
            continue
        if eid not in verdict:
            verdict[eid] = _pairs_square(by_id[eid])
        if verdict[eid]:
            issue["harmless"] = True
            n += 1
    return n


def _pairs_square(elem) -> bool:
    """Whether the rungs the engine draws into a two-rail satin sit square
    across it, one after the other.

    lib/elements/satin_column.py _synthesize_rungs joins node i of one rail
    to node i of the other, ends left out, 1.1x as long; flattened_sections
    skips one that meets the rails more than twice. So: as many nodes on both
    rails, no rung crossing another, none skipped, none far off square.
    """
    try:
        from shapely import affinity
        from shapely.geometry import LineString, MultiLineString, Point
    except ImportError:         # the [satin] extra: without it nothing is waved through
        return False
    from cli_anything_inkstitch.svg.curvefit import parse_segments
    from cli_anything_inkstitch.svg.path import flatten_path, split_subpaths
    from cli_anything_inkstitch.svg.route_repair import _rails_opposite
    subs = [s for s in split_subpaths(elem.get("d")) if len(flatten_path(s)) > 1]
    if len(subs) != 2:
        return False
    nodes = []
    for s in subs:
        start, segs, _closed = parse_segments(s)
        nodes.append([start] + [seg[-1] for seg in segs])
    if len(nodes[0]) != len(nodes[1]):
        return False
    rails = [LineString(flatten_path(s)) for s in subs]
    if _rails_opposite(elem, *rails):
        nodes[1].reverse()
    both = MultiLineString(rails)
    rungs = []
    for a, b in list(zip(*nodes))[1:-1]:
        pair = LineString((a, b))
        if pair.length == 0:
            continue
        across = max(rails[1].distance(Point(a)), rails[0].distance(Point(b)))
        if pair.length > PAIR_SLANT_MAX * across:
            return False
        rung = affinity.scale(pair, 1.1, 1.1)
        met = rung.intersection(both)
        if len(getattr(met, "geoms", [met])) > 2 or any(rung.crosses(r) for r in rungs):
            return False
        rungs.append(rung)
    return True
