"""Subpath splitting for SVG path data.

One place for the "split a `d` into its subpaths" step that used to be a
copy of ``re.split(r"(?=[Mm])", d)`` in a dozen modules. That naive split is
wrong for relative path data: a relative ``m`` that starts a later subpath is
relative to the previous subpath's end point (its start, after a ``z``), but
a chunk handed on alone reads its leading ``m`` as absolute (SVG: a path's
first moveto is absolute). Inkscape saves relative data by default, so a
satin's second rail or a fill's hole landed at the wrong place.

The engine reads subpaths the same way any SVG reader does
(lib/elements/element.py ``EmbroideryElement.path``: ``inkex.Path(d)
.to_superpath()``, which resolves relative commands against the running
current point; ``SatinColumn.rails`` picks from those subpaths); this module
gives every chunk that same absolute start.
"""

from __future__ import annotations

import re

_SPLIT = re.compile(r"(?=[Mm])")
_SPLIT_ABS = re.compile(r"(?=M)")


def _raw_chunks(d: str | None) -> list[str]:
    return [c.strip() for c in _SPLIT.split((d or "").strip()) if c.strip()]


def split_subpaths(d: str | None) -> list[str]:
    """`d` split into subpath strings, each one correct on its own.

    The text of each chunk is kept byte for byte when no later subpath starts
    with a relative ``m`` (so node counts, curve types and arcs survive). When
    one does, the whole path is first normalized to absolute M/L/C/Z form
    (``svg.geometry.transform_d`` with the identity), which resolves every
    relative moveto against the true current point.
    """
    chunks = _raw_chunks(d)
    if not any(c[0] == "m" for c in chunks[1:]):
        return chunks
    from cli_anything_inkstitch.svg.geometry import IDENTITY, transform_d
    return [c.strip() for c in _SPLIT_ABS.split(transform_d(d, IDENTITY)) if c.strip()]


def absolute_d(d: str | None) -> str:
    """`d` with no subpath depending on another (see `split_subpaths`)."""
    return " ".join(split_subpaths(d))
