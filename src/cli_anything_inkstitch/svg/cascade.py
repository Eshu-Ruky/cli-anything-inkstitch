"""The paint an element is drawn (and sewn) with, wherever it is declared.

The engine reads paint with `node.specified_style()` (lib/elements/element.py
EmbroideryElement._get_specified_style / get_style): the element's own style,
then stylesheet rules, then the presentation attribute, and with none of them
the parent's value. Reading only the element's own attributes reported a shape
coloured by its layer as uncoloured, while the engine sewed the layer's colour
(AU-3).
"""

from __future__ import annotations

import functools
import re

from lxml import etree

from cli_anything_inkstitch.svg.attrs import SVG_NS

_STYLE_SHEETS = etree.XPath("//svg:style | //style", namespaces={"svg": SVG_NS})
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_COMPOUND = re.compile(r"(\*|[A-Za-z][\w-]*)?((?:[.#][\w-]+)*)")
_COMBINATOR = re.compile(r"\s*(>)\s*|\s+")


def _declarations(text: str | None) -> dict[str, tuple[str, bool]]:
    """`fill:#f00 !important; stroke:none` ->
    {"fill": ("#f00", True), "stroke": ("none", False)} (value, important)."""
    out = {}
    for part in (text or "").split(";"):
        name, colon, value = part.partition(":")
        value, bang, _rest = value.partition("!important")
        if colon and value.strip():
            out[name.strip()] = value.strip(), bool(bang)
    return out


def _parse_selector(selector: str):
    """[(combinator before it, tag, ids, classes), ...], or None for selectors
    beyond tags, ids, classes, descendants and children (pseudo-classes,
    attribute tests, siblings), which are not applied."""
    pieces, combinators, pos = [], [""], 0
    for m in _COMBINATOR.finditer(selector):
        pieces.append(selector[pos:m.start()])
        combinators.append(m.group(1) or " ")
        pos = m.end()
    pieces.append(selector[pos:])
    out = []
    for combinator, piece in zip(combinators, pieces):
        m = _COMPOUND.fullmatch(piece)
        if not piece or not m:
            return None
        names = re.findall(r"([.#])([\w-]+)", m.group(2))
        out.append((combinator, m.group(1) if m.group(1) != "*" else None,
                    [n for kind, n in names if kind == "#"],
                    [n for kind, n in names if kind == "."]))
    return out


@functools.lru_cache(maxsize=32)
def _rules(sheets: tuple[str, ...]):
    """Stylesheet rules, weakest first: [(selector, {prop: (value, important)})]."""
    found = []
    for text in sheets:
        text = re.sub(r"/\*.*?\*/|<!--|-->", "", text, flags=re.S)
        for selectors, body in _RULE.findall(text):
            props = _declarations(body)
            for s in selectors.split(","):
                parsed = _parse_selector(s.strip())
                if parsed and props:
                    weight = (sum(len(p[2]) for p in parsed),
                              sum(len(p[3]) for p in parsed),
                              sum(p[1] is not None for p in parsed))
                    found.append((weight, parsed, props))
    found.sort(key=lambda r: r[0])       # stable: later rules win ties
    return [(parsed, props) for _w, parsed, props in found]


def _compound_matches(elem, part) -> bool:
    _combinator, tag, ids, classes = part
    if not isinstance(elem.tag, str):
        return False
    if tag is not None and etree.QName(elem).localname != tag:
        return False
    own = (elem.get("class") or "").split()
    return all(elem.get("id") == i for i in ids) and all(c in own for c in classes)


def _matches(elem, parts) -> bool:
    if not _compound_matches(elem, parts[-1]):
        return False
    if len(parts) == 1:
        return True
    parent = elem.getparent()
    if parts[-1][0] == ">":
        return parent is not None and _matches(parent, parts[:-1])
    while parent is not None:
        if _matches(parent, parts[:-1]):
            return True
        parent = parent.getparent()
    return False


def _declared(node, prop: str, rules) -> str | None:
    """What `node` itself is given: an !important rule, its style attribute,
    the strongest rule, or the presentation attribute, in that order."""
    ruled = important = None
    for parts, props in rules:
        if prop in props and _matches(node, parts):
            ruled = props[prop][0]
            if props[prop][1]:
                important = ruled
    own, own_important = _declarations(node.get("style")).get(prop, (None, False))
    if own_important:
        return own
    return important or own or ruled or (node.get(prop) or "").strip() or None


def own_style(node, prop: str) -> str | None:
    """The property in the node's style attribute alone (inkex `node.style`)."""
    return _declarations(node.get("style")).get(prop, (None, False))[0]


def specified(elem, prop: str, default: str | None = None, within=None) -> str | None:
    """The value of an inherited property (`fill`, `stroke`, ...) for `elem`;
    `default` when nothing up to the root (or up to the ancestor `within`)
    declares it."""
    sheets = _STYLE_SHEETS(elem)
    rules = _rules(tuple(s.text or "" for s in sheets)) if sheets else ()
    node = elem
    while node is not None and isinstance(node.tag, str):
        value = _declared(node, prop, rules)
        if value is not None and value != "inherit":
            return value
        if node is within:
            break
        node = node.getparent()
    return default
