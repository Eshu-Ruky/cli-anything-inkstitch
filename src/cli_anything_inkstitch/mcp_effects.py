"""What a CLI command does to its world, mined from its code (P9-1a).

MCP tools carry `readOnlyHint` / `destructiveHint` annotations. A client uses
them to decide what may run without asking, so a wrong "read-only" is the
dangerous error. They are derived here from what each command's callback
*does*, never from its name (``element list`` writes when given
``--refresh``, ``params get`` and ``schema get-stitch-type`` only fill a cache,
``session undo`` writes and records no history at all):

* **writes the project** — the callback, or any function of this package it
  reaches, records history (``history.make_entry`` / ``history.push`` /
  ``_helpers.record``), opens the project with ``open_project(...,
  mutate=True)``, or calls ``proj.save()``. Undo, redo and checkpoint restore
  are in this class through ``mutate=True`` and ``proj.save()``.
* **writes files** — none of the above, but a file write (``open(.., "w")``,
  ``write_text``, ``os.replace``, ``unlink``, ``json.dump``, ``Popen``, an
  HTTP POST...) is reached, or the command takes an output-path option
  (``--output``, ``--out``, ``--out-dir``, ``-o`` ...). With an output option
  it is additive (exports, previews, worksheets); without one it writes
  somewhere the caller did not name (font directories, the brand and style
  libraries, the artifact server) and counts as destructive.
* **read-only** — neither. Scratch files in a function's own ``tempfile``
  directory, directory creation, and the schema cache fill do not count.

The walk is a static call graph over the AST: from the Click callback, every
call whose target resolves (module globals, function-local imports, attribute
access on a module of this package) to a function defined in this package is
followed, depth-first, each function once. A call through an object the walk
cannot resolve (a method on an instance) is not followed; the markers above
are all module-level functions or keyword arguments, so the walk sees them.
`tests/test_mcp_effects.py` runs commands and checks the hints against what
actually changed on disk.
"""

from __future__ import annotations

import ast
import importlib
import inspect
import textwrap
import types as pytypes
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable

import click

PACKAGE = "cli_anything_inkstitch"

# Fully qualified functions whose call means "this records history / saves".
_WRITE_FUNCS = {
    f"{PACKAGE}.history.make_entry",
    f"{PACKAGE}.history.push",
    f"{PACKAGE}.commands._helpers.record",
}
# Memoizing caches: they write a cache file on a miss and the answer is the
# same either way. Not walked.
_CACHE_FILLS = {f"{PACKAGE}.schema.cache.load_schema"}
# Writing the design SVG itself.
_SVG_WRITE_FUNCS = {f"{PACKAGE}.svg.document.save_svg"}
# Attribute calls `<name>.save()` on a ProjectFile. The receiver is matched by
# name because the walk does not infer types; every ProjectFile in this
# package is bound to `proj` (a non-ProjectFile `.save()` — reportlab's
# `c.save()`, PIL's `img.save()` — uses another name and is not a project
# write).
_PROJECT_NAMES = {"proj"}

# Output-path options (long form). A command with one writes files.
_OUTPUT_OPTS = {"--output", "--out", "--out-dir", "--output-dir", "--outdir",
                "--zip", "--png", "--svg-out", "--save"}


@dataclass(frozen=True)
class Effects:
    writes_project: bool
    writes_files: bool
    destructive: bool     # changes something in place (vs. only adds output)
    reason: str

    @property
    def read_only(self) -> bool:
        return not (self.writes_project or self.writes_files)


def _unwrap(fn: Callable) -> Callable:
    while hasattr(fn, "__wrapped__"):
        fn = fn.__wrapped__
    return fn


def _qualname(obj: Any) -> str | None:
    mod = getattr(obj, "__module__", None)
    name = getattr(obj, "__qualname__", None) or getattr(obj, "__name__", None)
    if mod and name:
        return f"{mod}.{name}"
    return None


def _local_imports(tree: ast.AST) -> dict[str, Any]:
    """`from X import y [as z]` / `import X as y` inside a function body."""
    out: dict[str, Any] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            if not node.module.startswith(PACKAGE):
                continue
            try:
                mod = importlib.import_module(node.module)
            except Exception:
                continue
            for a in node.names:
                obj = getattr(mod, a.name, None)
                if obj is None:
                    try:
                        obj = importlib.import_module(f"{node.module}.{a.name}")
                    except Exception:
                        continue
                out[a.asname or a.name] = obj
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name.startswith(PACKAGE):
                    try:
                        mod = importlib.import_module(a.name)
                    except Exception:
                        continue
                    out[a.asname or a.name.split(".")[0]] = (
                        mod if a.asname else importlib.import_module(PACKAGE))
    return out


def _resolve(expr: ast.expr, scope: dict[str, Any]) -> Any:
    if isinstance(expr, ast.Name):
        return scope.get(expr.id)
    if isinstance(expr, ast.Attribute):
        base = _resolve(expr.value, scope)
        if isinstance(base, pytypes.ModuleType) and base.__name__.startswith(PACKAGE):
            obj = getattr(base, expr.attr, None)
            if obj is None:
                try:
                    obj = importlib.import_module(f"{base.__name__}.{expr.attr}")
                except Exception:
                    obj = None
            return obj
        if isinstance(base, type) and base.__module__.startswith(PACKAGE):
            return inspect.getattr_static(base, expr.attr, None)
    return None


@lru_cache(maxsize=None)
def _parse(fn: Callable) -> ast.AST | None:
    try:
        src = textwrap.dedent(inspect.getsource(fn))
    except (OSError, TypeError):
        return None
    try:
        return ast.parse(src)
    except SyntaxError:
        return None


# Directory creation alone (mkdir/makedirs, usually exist_ok) is not a write:
# every cache lookup does it. The write that follows is what counts.
_FS_ATTR_CALLS = {"write_text", "write_bytes", "unlink", "rmdir", "touch",
                  "rename", "symlink_to", "hardlink_to"}
_FS_FUNCS = {
    "shutil.copy", "shutil.copy2", "shutil.copyfile", "shutil.copytree", "shutil.move",
    "shutil.rmtree", "shutil.make_archive", "os.remove", "os.unlink", "os.rename",
    "os.replace", "os.rmdir", "json.dump",
    "subprocess.Popen",
}


def _open_mode(call: ast.Call) -> str | None:
    mode = None
    if len(call.args) >= 2 and isinstance(call.args[1], ast.Constant):
        mode = call.args[1].value
    for kw in call.keywords:
        if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
            mode = kw.value.value
    return mode if isinstance(mode, str) else None


@dataclass
class _Found:
    kind: str           # "project" | "fs"
    reason: str
    inherited: bool = False   # came from a callee


class _Scan:
    """Write markers reachable from one function.

    A marker under ``if <param>:`` (``open_project``'s ``if mutate:``) is
    conditional: it counts at a call site only when that argument is passed
    true there (a constant True, or any non-constant expression, which the
    walk cannot evaluate and so assumes may be true). Not passing it uses the
    signature default.
    """

    def __init__(self) -> None:
        self.memo: dict[str, tuple[list[_Found], dict[str, list[_Found]]]] = {}

    def scan(self, fn: Callable) -> tuple[list[_Found], dict[str, list[_Found]]]:
        fn = _unwrap(fn)
        if isinstance(fn, (staticmethod, classmethod)):
            fn = fn.__func__
        qn = _qualname(fn)
        if qn is None or not qn.startswith(PACKAGE):
            return [], {}
        if qn in self.memo:
            return self.memo[qn]
        self.memo[qn] = ([], {})          # cycle guard
        tree = _parse(fn)
        if tree is None:
            return [], {}
        try:
            params = set(inspect.signature(fn).parameters)
        except (TypeError, ValueError):
            params = set()
        scope = dict(getattr(fn, "__globals__", {}))
        scope.update(_local_imports(tree))
        # A function that makes its own temp directory writes and removes
        # inside it; its own file calls are scratch work, not effects (its
        # callees are still walked).
        scratch = any(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                      and n.value.id == "tempfile" for n in ast.walk(tree))
        found: list[_Found] = []
        cond: dict[str, list[_Found]] = {}

        def emit(f: _Found, guards: list[str]) -> None:
            if scratch and f.kind == "fs" and not f.inherited:
                return
            g = next((x for x in guards if x in params), None)
            (cond.setdefault(g, []) if g else found).append(f)

        def visit(node: ast.AST, guards: list[str]) -> None:
            if isinstance(node, ast.If):
                t = node.test
                name = t.id if isinstance(t, ast.Name) else None
                visit(t, guards)
                for b in node.body:
                    visit(b, guards + ([name] if name else []))
                for b in node.orelse:
                    visit(b, guards)
                return
            if isinstance(node, ast.Call):
                self._call(node, scope, qn, guards, emit)
            for child in ast.iter_child_nodes(node):
                visit(child, guards)

        visit(tree, [])
        self.memo[qn] = (found, cond)
        return found, cond

    def _call(self, call: ast.Call, scope: dict, qn: str, guards: list[str], emit) -> None:
        short = qn.split(".", 2)[-1]
        for kw in call.keywords:
            if (kw.arg == "method" and isinstance(kw.value, ast.Constant)
                    and str(kw.value.value).upper() in {"POST", "PUT", "PATCH", "DELETE"}):
                emit(_Found("fs", f"{short}: HTTP {kw.value.value}"), guards)
            if (kw.arg == "mutate" and isinstance(kw.value, ast.Constant)
                    and kw.value.value is True):
                emit(_Found("project", f"{short}: open_project(mutate=True)"), guards)
        f = call.func
        if isinstance(f, ast.Attribute):
            if f.attr == "save" and isinstance(f.value, ast.Name) and f.value.id in _PROJECT_NAMES:
                emit(_Found("project", f"{short}: proj.save()"), guards)
                return
            if f.attr in _FS_ATTR_CALLS:
                emit(_Found("fs", f"{short}: .{f.attr}()"), guards)
            if isinstance(f.value, ast.Name):
                mod = scope.get(f.value.id)
                if isinstance(mod, pytypes.ModuleType) and f"{mod.__name__}.{f.attr}" in _FS_FUNCS:
                    emit(_Found("fs", f"{short}: {mod.__name__}.{f.attr}()"), guards)
        if isinstance(f, ast.Name) and f.id == "open":
            mode = _open_mode(call)
            if mode and any(c in mode for c in "wax+"):
                emit(_Found("fs", f"{short}: open(mode={mode!r})"), guards)
        target = _resolve(f, scope)
        tq = _qualname(target)
        if tq in _WRITE_FUNCS:
            emit(_Found("project", f"{short}: {tq.rsplit('.', 1)[-1]}()"), guards)
            return
        if tq in _SVG_WRITE_FUNCS:
            emit(_Found("project", f"{short}: {tq.rsplit('.', 1)[-1]}()"), guards)
            return
        if callable(target) and tq in _FS_FUNCS:
            emit(_Found("fs", f"{short}: {tq}()"), guards)
            return
        if tq in _CACHE_FILLS:
            return
        if isinstance(target, type) and target.__module__.startswith(PACKAGE):
            target = target.__dict__.get("__init__")
        if not isinstance(target, (pytypes.FunctionType, staticmethod, classmethod)):
            return
        sub_found, sub_cond = self.scan(target)
        for x in sub_found:
            emit(_Found(x.kind, x.reason, True), guards)
        if not sub_cond:
            return
        fn = _unwrap(target.__func__ if isinstance(target, (staticmethod, classmethod)) else target)
        try:
            sig = inspect.signature(fn)
        except (TypeError, ValueError):
            return
        names = list(sig.parameters)
        passed: dict[str, ast.expr] = {}
        for i, a in enumerate(call.args):
            if isinstance(a, ast.Starred):
                break
            if i < len(names):
                passed[names[i]] = a
        for kw in call.keywords:
            if kw.arg:
                passed[kw.arg] = kw.value
        for p, fs in sub_cond.items():
            if p in passed:
                v = passed[p]
                on = not (isinstance(v, ast.Constant) and not v.value)
            else:
                d = sig.parameters[p].default if p in sig.parameters else None
                on = bool(d) and d is not inspect.Parameter.empty
            if on:
                for x in fs:
                    emit(_Found(x.kind, x.reason, True), guards)


def _output_option(cmd: click.Command) -> str | None:
    for p in cmd.params:
        if isinstance(p, click.Option):
            for o in p.opts + p.secondary_opts:
                if o in _OUTPUT_OPTS:
                    return o
            if "-o" in p.opts:
                return "-o"
    return None


_SCANNER = _Scan()


def command_effects(cmd: click.Command) -> Effects:
    found, _cond = _SCANNER.scan(cmd.callback) if cmd.callback else ([], {})
    proj = next((f for f in found if f.kind == "project"), None)
    fs = next((f for f in found if f.kind == "fs"), None)
    out = _output_option(cmd)
    if proj:
        return Effects(True, True, True, proj.reason)
    if fs:
        # A file write with no declared output path writes somewhere the
        # caller did not name (font directories, the brand/colorway library,
        # a detached server): treat it as in-place.
        return Effects(False, True, out is None,
                       f"{fs.reason}" + (f" (output option {out})" if out else ""))
    if out:
        return Effects(False, True, False, f"output option {out}")
    return Effects(False, False, False, "no write reached")
