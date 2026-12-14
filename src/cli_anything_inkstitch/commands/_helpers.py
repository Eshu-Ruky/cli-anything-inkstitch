"""Shared helpers for command modules: context loading, save, history append."""

from __future__ import annotations

from contextlib import contextmanager

import click

from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.history import push as push_history
from cli_anything_inkstitch.project import require_absolute
from cli_anything_inkstitch.svg.document import (
    find_by_id,
)


def get_project_path(ctx: click.Context, override: str | None = None) -> str:
    p = override or ctx.obj.get("project_path")
    if not p:
        raise UserError("--project is required")
    return require_absolute(p, "project")


@contextmanager
def open_project(ctx: click.Context, override: str | None = None, *, mutate: bool = False,
                 force: bool = False, require_svg: bool = False):
    """Yield a (ProjectFile, tree-or-None) pair under the project lock
    (project.open_project, the one open). If `mutate` is True the project
    (and SVG) are saved on clean exit."""
    from cli_anything_inkstitch.project import open_project as _open
    path = get_project_path(ctx, override)
    # spelled as two calls so mcp_effects sees the write behind `if mutate:`
    if mutate:
        with _open(path, mutate=True, force=force, require_svg=require_svg) as pt:
            yield pt
    else:
        with _open(path, force=force, require_svg=require_svg) as pt:
            yield pt


def require_id(tree, svg_id: str):
    elem = find_by_id(tree, svg_id)
    if elem is None:
        raise UserError(f"no element with id={svg_id!r} in SVG")
    return elem


def require_ids(tree, ids) -> None:
    """Refuse ids that aren't in the SVG before they reach the engine (AUDIT H1).

    Ink/Stitch treats `--id=<missing>` as no selection and so works on the WHOLE
    document (lib/extensions/base.py get_nodes: `if self.svg.selection: ...
    else` every node): `export file --id typo` exported everything, and
    `tools auto-satin --ids typo` re-routed every satin. One missing id among
    good ones was dropped without a word. An empty list still means "all"."""
    missing = [i for i in dict.fromkeys(ids or []) if find_by_id(tree, i) is None]
    if missing:
        noun = "element" if len(missing) == 1 else "elements"
        raise UserError(f"no {noun} with id {', '.join(repr(m) for m in missing)} in SVG")


def xpath_for_id(svg_id: str) -> str:
    return f"//*[@id='{svg_id}']"


def record(history: dict, command: str, patch: dict, scope: str = "svg") -> None:
    from cli_anything_inkstitch.history import make_entry
    push_history(history, make_entry(command=command, patch=patch, scope=scope))


def serialize_command(ctx: click.Context, group: str, name: str) -> str:
    """Best-effort reconstruction of the command string for history."""
    parts = [group, name]
    parts += [a for a in (ctx.args or []) if a]
    # Click's Context.params already has parsed values; we can stringify them
    for k, v in (ctx.params or {}).items():
        if v is None or v is False:
            continue
        flag = "--" + k.replace("_", "-")
        if v is True:
            parts.append(flag)
        elif isinstance(v, (list, tuple)):
            for item in v:
                parts.extend([flag, str(item)])
        else:
            parts.extend([flag, str(v)])
    return " ".join(parts)
