"""MCP server mode (P9-1): every CLI command as an MCP tool.

The tool list is *mined from the Click tree*, never hand-written: each leaf
command becomes one tool whose input schema is built from that command's own
Click parameters (type, choices, ranges, defaults, `multiple`, help text). A
command added to the CLI appears as a tool with no edit here; an option added
to a command appears in its schema. That is the CLAUDE.md rule-2 discipline
applied to our own CLI: a hand-kept list of commands would drift.

A call runs the real CLI in a child process:

    python -m cli_anything_inkstitch --json [--project P] [--inkstitch-binary B] <group> <cmd> <args>

so a tool call and the same command typed in a shell are the same code path,
with the same project lock, history, engine invocation and error model (SPEC
§1 exit codes). The child gets stdin=DEVNULL: on the stdio transport our own
stdin *is* the MCP stream, and a child that read it would eat protocol bytes.

The pieces that do not need the `mcp` package (spec building, argv building,
running, result shaping) are plain functions so they are testable without it;
`serve()` imports `mcp` lazily (extra `[mcp]`).
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import click

from cli_anything_inkstitch.mcp_effects import command_effects

# Commands that cannot work as a request/response tool. Each one names why;
# `tests/test_mcp_server.py` asserts every entry still exists, so a rename
# cannot silently re-expose it.
EXCLUDED: dict[str, str] = {
    # runs the artifact HTTP server in the foreground until idle-timeout; the
    # tool-facing `artifact open` starts it detached instead
    "artifact serve": "foreground server; use artifact_open, which starts it detached",
    # this server itself
    "mcp serve": "the MCP server itself",
    "mcp tools": "lists this server's own tools; use tools/list",
}

# Payload images attached to a result so an agent can *look* at previews
# (CLAUDE.md rule 4). Bounded so one call cannot flood the context.
MAX_IMAGES = 4
MAX_IMAGE_BYTES = 4 * 1024 * 1024
_IMAGE_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}

GLOBAL_PROJECT = "project"
EXTRA_OPTIONS = "extra_options"
MAX_DESCRIPTION = 1500


@dataclass
class ParamSpec:
    name: str                 # key in the tool's input object
    kind: str                 # "option" | "argument"
    opt: str | None           # the --long form used on the command line
    secondary: str | None     # --no-x for --x/--no-x flags
    is_flag: bool
    flag_value: Any
    multiple: bool
    nargs: int
    schema: dict
    required: bool


@dataclass
class ToolSpec:
    name: str                 # e.g. "tools_auto_satin"
    path: list[str]           # e.g. ["tools", "auto-satin"]
    description: str
    params: list[ParamSpec] = field(default_factory=list)
    extra_options: bool = False   # command takes free `--name=value` options
    project_option: str | None = None   # the command's own --project, if any
    project_required: bool = False
    read_only: bool = False             # P9-1a, mined by mcp_effects
    destructive: bool = True
    writes_project: bool = True
    effect_reason: str = ""

    def annotations(self) -> dict:
        """MCP tool annotations (camelCase, as on the wire)."""
        return {"readOnlyHint": self.read_only,
                "destructiveHint": self.destructive,
                "openWorldHint": False}

    def input_schema(self) -> dict:
        props: dict[str, dict] = {}
        required: list[str] = []
        for p in self.params:
            props[p.name] = p.schema
            if p.required:
                required.append(p.name)
        if self.extra_options:
            props[EXTRA_OPTIONS] = {
                "type": "object",
                "additionalProperties": {"type": ["string", "number", "boolean", "array"]},
                "description": "Further --name=value options this command accepts. "
                               "For params_set these are Ink/Stitch params, e.g. "
                               "{\"max_stitch_length_mm\": 3}; schema_get_stitch_type "
                               "lists them. An array value is joined with spaces.",
            }
        props[GLOBAL_PROJECT] = {
            "type": "string",
            "description": "Path to the .inkstitch-cli.json project file (the CLI's "
                           "global --project). Defaults to the server's --project. "
                           "Commands that take no project ignore it.",
        }
        schema: dict = {"type": "object", "properties": props,
                        "additionalProperties": False}
        if self.project_required:
            required.append(GLOBAL_PROJECT)
        if required:
            schema["required"] = required
        return schema


# ---------------------------------------------------------------- spec mining

def tool_name(path: list[str]) -> str:
    return "_".join(p.replace("-", "_") for p in path)


def _type_schema(ptype: click.ParamType) -> dict:
    """JSON schema for one value of a Click type."""
    if isinstance(ptype, click.Choice):
        return {"type": "string", "enum": [str(c) for c in ptype.choices]}
    if isinstance(ptype, (click.IntRange, click.FloatRange)):
        s: dict = {"type": "integer" if isinstance(ptype, click.IntRange) else "number"}
        if ptype.min is not None:
            s["exclusiveMinimum" if ptype.min_open else "minimum"] = ptype.min
        if ptype.max is not None:
            s["exclusiveMaximum" if ptype.max_open else "maximum"] = ptype.max
        return s
    if isinstance(ptype, click.types.IntParamType):
        return {"type": "integer"}
    if isinstance(ptype, click.types.FloatParamType):
        return {"type": "number"}
    if isinstance(ptype, click.types.BoolParamType):
        return {"type": "boolean"}
    if isinstance(ptype, click.Tuple):
        return {"type": "array", "prefixItems": [_type_schema(t) for t in ptype.types],
                "minItems": len(ptype.types), "maxItems": len(ptype.types)}
    if isinstance(ptype, click.Path):
        return {"type": "string", "format": "path"}
    return {"type": "string"}


def _jsonable_default(v: Any) -> Any:
    if callable(v) or v is None:
        return None
    if isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, (list, tuple)):
        out = [_jsonable_default(x) for x in v]
        return None if any(x is None for x in out) else out
    return None


def _real_flag_value(v: Any) -> bool:
    """A flag that stores a non-boolean value (`--mode-a` -> mode="a").
    Click 8.3 stores an UNSET sentinel on plain boolean flags."""
    return isinstance(v, (str, int, float)) and not isinstance(v, bool)


def _long_opt(opts: list[str]) -> str:
    longs = [o for o in opts if o.startswith("--")]
    return (longs or opts)[0]


def _param_spec(p: click.Parameter, taken: set[str]) -> ParamSpec | None:
    if isinstance(p, click.Option) and p.hidden:
        return None
    if getattr(p, "expose_value", True) is False and not isinstance(p, click.Argument):
        # --help / --version style eager options
        return None
    name = (p.name or "").replace("-", "_")
    if isinstance(p, click.Option):
        # keyed by the option as typed (`--width` -> width), the name the
        # SKILL docs and --help use, not Click's internal dest (img_width);
        # the dest only when the option name is taken
        by_opt = _long_opt(p.opts).lstrip("-").replace("-", "_")
        if by_opt and by_opt not in taken:
            name = by_opt
    if isinstance(p, click.Option) and "--project" in p.opts:
        # the tool's one `project` key covers it (build_tool_specs records
        # the option; build_argv passes the value to it, since some commands
        # declare it required and the global flag does not satisfy that)
        return None
    if isinstance(p, click.Option):
        opt = _long_opt(p.opts)
        is_flag = bool(p.is_flag)
        valued_flag = is_flag and (p.flag_value is False or _real_flag_value(p.flag_value))
        if name in taken or valued_flag:
            # two options writing one dest, or a flag that stores a value
            # (`--no-engine-check` -> engine_check_on=False): key it by the
            # option itself, so `true` always means "pass this flag"
            name = opt.lstrip("-").replace("-", "_")
        secondary = _long_opt(p.secondary_opts) if p.secondary_opts else None
        if is_flag:
            schema = {"type": "boolean"}
        else:
            schema = _type_schema(p.type)
            if p.nargs > 1 and not isinstance(p.type, click.Tuple):
                schema = {"type": "array", "items": schema,
                          "minItems": p.nargs, "maxItems": p.nargs}
            if p.multiple:
                schema = {"type": "array", "items": schema}
        desc = (p.help or "").strip()
        default = _jsonable_default(p.default)
        if valued_flag:
            desc = (desc + f" (true passes {opt}, which sets {p.name}={p.flag_value!r})").strip()
            default = None
            secondary = None
        if default is not None and not (p.multiple and default == []):
            schema["default"] = default
        schema["description"] = f"{opt}: {desc}" if desc else opt
        taken.add(name)
        return ParamSpec(name=name, kind="option", opt=opt, secondary=secondary,
                         is_flag=is_flag, flag_value=p.flag_value, multiple=p.multiple,
                         nargs=p.nargs, schema=schema, required=bool(p.required))
    if isinstance(p, click.Argument):
        schema = _type_schema(p.type)
        if p.nargs != 1:
            schema = {"type": "array", "items": schema}
            if p.nargs > 1:
                schema["minItems"] = schema["maxItems"] = p.nargs
        schema["description"] = f"Positional argument {p.human_readable_name}."
        taken.add(name)
        return ParamSpec(name=name, kind="argument", opt=None, secondary=None,
                         is_flag=False, flag_value=None, multiple=False, nargs=p.nargs,
                         schema=schema, required=bool(p.required))
    return None


def _description(cmd: click.Command, path: list[str]) -> str:
    text = (cmd.help or cmd.short_help or "").strip()
    text = text.split("\f")[0].strip()   # Click's "\f" truncation marker
    head = f"`cli-anything-inkstitch {' '.join(path)}`"
    body = f"{head}: {text}" if text else head
    if len(body) > MAX_DESCRIPTION:
        body = body[:MAX_DESCRIPTION - 1].rstrip() + "…"
    return body


def build_tool_specs(root: click.Group | None = None, *,
                     groups: list[str] | None = None,
                     exclude: list[str] | None = None) -> list[ToolSpec]:
    """One ToolSpec per leaf command of the CLI, minus EXCLUDED.

    `groups` keeps only those top-level groups (e.g. ["document", "params"]);
    `exclude` drops commands by tool name or by "group cmd" path.
    """
    if root is None:
        from cli_anything_inkstitch.cli import root as _root
        root = _root
    drop = set(exclude or [])
    specs: list[ToolSpec] = []

    def walk(cmd: click.Command, path: list[str]) -> None:
        if isinstance(cmd, click.Group):
            for name in sorted(cmd.commands):
                walk(cmd.commands[name], path + [name])
            return
        key = " ".join(path)
        if key in EXCLUDED or key in drop or tool_name(path) in drop:
            return
        if getattr(cmd, "hidden", False) or getattr(cmd, "deprecated", False):
            return
        taken: set[str] = {GLOBAL_PROJECT, EXTRA_OPTIONS}
        params = [s for p in cmd.params if (s := _param_spec(p, taken)) is not None]
        cs = cmd.context_settings or {}
        extra = bool(cs.get("allow_extra_args") and cs.get("ignore_unknown_options"))
        own = next((p for p in cmd.params
                    if isinstance(p, click.Option) and "--project" in p.opts), None)
        eff = command_effects(cmd)
        specs.append(ToolSpec(name=tool_name(path), path=path,
                              description=_description(cmd, path), params=params,
                              extra_options=extra,
                              project_option="--project" if own else None,
                              project_required=bool(own and own.required),
                              read_only=eff.read_only,
                              writes_project=eff.writes_project,
                              destructive=(not eff.read_only) and eff.destructive,
                              effect_reason=eff.reason))

    for name in sorted(root.commands):
        if groups and name not in groups:
            continue
        walk(root.commands[name], [name])
    return specs


# ---------------------------------------------------------------- invocation

class ToolArgumentError(ValueError):
    pass


def _scalar(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def build_argv(spec: ToolSpec, arguments: dict, *, project: str | None = None,
               binary: str | None = None) -> list[str]:
    """CLI argv (after the program name) for one tool call."""
    args = dict(arguments or {})
    project = args.pop(GLOBAL_PROJECT, None) or project
    extra = args.pop(EXTRA_OPTIONS, None) if spec.extra_options else None
    known = {p.name for p in spec.params}
    unknown = sorted(set(args) - known)
    if unknown:
        accepted = [p.name for p in spec.params] + [GLOBAL_PROJECT] + (
            [EXTRA_OPTIONS] if spec.extra_options else [])
        raise ToolArgumentError(f"unknown argument(s) for {spec.name}: {', '.join(unknown)}; "
                                f"accepted: {', '.join(accepted)}")
    if spec.project_required and not project:
        raise ToolArgumentError(f"{spec.name}: needs `{GLOBAL_PROJECT}` (the project file path; "
                                "or start the server with --project)")
    argv: list[str] = ["--json"]
    if project:
        argv += ["--project", str(project)]
    if binary:
        argv += ["--inkstitch-binary", str(binary)]
    argv += spec.path
    if project and spec.project_option:
        argv += [spec.project_option, str(project)]
    positional: list[str] = []
    for p in spec.params:
        if p.name not in args or args[p.name] is None:
            if p.required:
                raise ToolArgumentError(f"{spec.name}: missing required argument {p.name!r}")
            continue
        v = args[p.name]
        if p.kind == "argument":
            positional += [_scalar(x) for x in v] if isinstance(v, list) else [_scalar(v)]
            continue
        if p.is_flag:
            if v:
                argv.append(p.opt)
            elif p.secondary:
                argv.append(p.secondary)
            continue
        values = v if p.multiple else [v]
        for one in values:
            if isinstance(one, list):           # nargs > 1 / Tuple
                argv += [p.opt] + [_scalar(x) for x in one]
            else:
                argv += [p.opt, _scalar(one)]
    for k, v in (extra or {}).items():
        if not isinstance(k, str) or not k or k.startswith("-") or "=" in k:
            raise ToolArgumentError(f"{spec.name}: bad option name {k!r} in {EXTRA_OPTIONS}")
        val = " ".join(_scalar(x) for x in v) if isinstance(v, list) else _scalar(v)
        argv.append(f"--{k}={val}")
    if positional:
        argv += ["--"] + positional
    return argv


@dataclass
class RunResult:
    exit_code: int
    stdout: str
    stderr: str
    payload: Any            # parsed JSON body, or None
    timed_out: bool = False


def parse_payload(stdout: str) -> Any:
    """The command's --json body. Normally the whole stdout; if a command
    printed anything before it, the last top-level JSON value."""
    s = stdout.strip()
    if not s:
        return None
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    dec = json.JSONDecoder()
    last = None
    i = 0
    while i < len(s):
        j = min((k for k in (s.find("{", i), s.find("[", i)) if k >= 0), default=-1)
        if j < 0:
            break
        try:
            last, end = dec.raw_decode(s, j)
            i = end
        except json.JSONDecodeError:
            i = j + 1
    return last


def cli_command() -> list[str]:
    return [sys.executable, "-m", "cli_anything_inkstitch"]


async def run_cli(argv: list[str], *, timeout: float | None = None,
                  cwd: str | None = None) -> RunResult:
    proc = await asyncio.create_subprocess_exec(
        *cli_command(), *argv,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        cwd=cwd, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        out, err = await proc.communicate()
        return RunResult(-1, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"),
                         None, timed_out=True)
    stdout = out.decode("utf-8", "replace")
    return RunResult(proc.returncode, stdout, err.decode("utf-8", "replace"),
                     parse_payload(stdout))


# ---------------------------------------------------------------- batch (P9-1b)

BATCH_TOOL = "batch"
MAX_BATCH_CALLS = 50
# Tools a batch refuses even though they only write the project: they move
# the history cursor or the checkpoint index themselves (folding the batch
# into one entry would fight them), or they change which SVG the project
# points at (the rollback snapshot covers the files named when it started).
BATCH_REFUSED_GROUPS = ("session_",)
BATCH_REFUSED = {"document_new", "document_open", "document_import_image",
                 "document_import_machine", "artifact_gate"}


def batch_input_schema(tool_names: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "calls": {
                "type": "array", "minItems": 1, "maxItems": MAX_BATCH_CALLS,
                "description": "Tool calls to run in order on one project.",
                "items": {
                    "type": "object",
                    "properties": {
                        "tool": {"type": "string", "enum": sorted(tool_names)},
                        "arguments": {"type": "object"},
                    },
                    "required": ["tool"],
                    "additionalProperties": False,
                },
            },
            GLOBAL_PROJECT: {"type": "string",
                             "description": "The project every call runs on "
                                            "(default: the server's --project)."},
        },
        "required": ["calls"],
        "additionalProperties": False,
    }


BATCH_DESCRIPTION = (
    "Run several tool calls on one project, all or nothing, as ONE undo step. "
    "Every call is checked before any runs. If a call fails, the project file and "
    "its SVG are restored byte for byte and the error names the failing call. On "
    "success the history entries the calls recorded are folded into one, so a "
    "single session_undo reverts the whole batch. Only read-only tools and tools "
    "that write the project are allowed (not exports, font or library writes, "
    "session_* history tools, or document_open/new/import). The calls run one "
    "after another; another client writing the same project mid-batch is not "
    "locked out.")


def batch_tool_names(specs: dict[str, ToolSpec]) -> list[str]:
    return [n for n, s in specs.items() if _batch_refusal(s) is None]


def _batch_refusal(spec: ToolSpec) -> str | None:
    if spec.name in BATCH_REFUSED or spec.name.startswith(BATCH_REFUSED_GROUPS):
        return "manages history or which files the project is"
    if not spec.read_only and not spec.writes_project:
        return f"writes files a rollback cannot restore ({spec.effect_reason})"
    return None


def _project_files(project: str) -> list[Path]:
    from cli_anything_inkstitch.history_files import history_dir
    files = [Path(project)]
    try:
        data = json.loads(Path(project).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return files
    svg = data.get("svg_path")
    if svg:
        files.append(Path(svg))
    # undo content a call's save may drop (history_files.prune)
    folder = history_dir(project)
    if folder.is_dir():
        files += folder.glob("*.xml.gz")
    return files


def _restore(snapshot: dict[Path, bytes | None]) -> None:
    for path, data in snapshot.items():
        if data is None:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            continue
        tmp = path.with_name(path.name + ".batch-restore")
        tmp.write_bytes(data)
        os.replace(tmp, path)


def _history_ids(project: str) -> set:
    data = json.loads(Path(project).read_text(encoding="utf-8"))
    return {e.get("id") for e in (data.get("history") or {}).get("entries", [])}


def _fold(project: str, before_ids: set, label: str) -> dict | None:
    from cli_anything_inkstitch.history import fold_new_entries, one_command
    from cli_anything_inkstitch.project import ProjectFile, project_lock
    with one_command(), project_lock(project):      # not the `mcp serve` command's own step
        proj = ProjectFile.load(project)
        merged = fold_new_entries(proj.history, before_ids, label)
        if merged is not None:
            proj.save()
        return merged


async def run_batch(specs: dict[str, ToolSpec], arguments: dict, *,
                    project: str | None = None, binary: str | None = None,
                    timeout: float | None = None, cwd: str | None = None) -> dict:
    """The `batch` tool. Returns the plain-dict CallToolResult (see shape_result)."""
    def fail(msg: str, structured: dict | None = None) -> dict:
        out = {"content": [{"type": "text", "text": msg}], "isError": True}
        if structured is not None:
            out["structuredContent"] = structured
        return out

    args = dict(arguments or {})
    proj = args.pop(GLOBAL_PROJECT, None) or project
    calls = args.pop("calls", None)
    if args:
        return fail(f"batch: unknown argument(s) {', '.join(sorted(args))}; "
                    f"accepted: calls, {GLOBAL_PROJECT}")
    if not proj:
        return fail(f"batch: needs `{GLOBAL_PROJECT}` (or start the server with --project)")
    if not isinstance(calls, list) or not calls:
        return fail("batch: `calls` must be a non-empty list")
    if len(calls) > MAX_BATCH_CALLS:
        return fail(f"batch: at most {MAX_BATCH_CALLS} calls")
    if cwd and not Path(proj).is_absolute():
        proj = str(Path(cwd) / proj)
    if not Path(proj).is_file():
        return fail(f"batch: project file not found: {proj}")

    plan: list[tuple[str, list[str]]] = []
    for i, call in enumerate(calls):
        if not isinstance(call, dict) or not isinstance(call.get("tool"), str):
            return fail(f"batch: call {i} must be {{\"tool\": name, \"arguments\": {{...}}}}")
        name = call["tool"]
        spec = specs.get(name)
        if spec is None:
            return fail(f"batch: call {i}: unknown tool {name!r}")
        why = _batch_refusal(spec)
        if why:
            return fail(f"batch: call {i}: {name} cannot run in a batch: {why}")
        cargs = dict(call.get("arguments") or {})
        own = cargs.pop(GLOBAL_PROJECT, None)
        if own and Path(cwd or ".", own).resolve() != Path(proj).resolve():
            return fail(f"batch: call {i}: every call runs on the batch's project")
        try:
            plan.append((name, build_argv(spec, cargs, project=proj, binary=binary)))
        except ToolArgumentError as e:
            return fail(f"batch: call {i}: {e}")

    files = _project_files(proj)
    snapshot = {f: (f.read_bytes() if f.is_file() else None) for f in files}
    before_ids = _history_ids(proj)
    results: list[Any] = []
    for i, (name, argv) in enumerate(plan):
        res = await run_cli(argv, timeout=timeout, cwd=cwd)
        shaped = shape_result(res, attach_images=False, cwd=cwd)
        if shaped["isError"]:
            _restore(snapshot)
            text = shaped["content"][0]["text"]
            return fail(f"batch: call {i} ({name}) failed; all {i} earlier call(s) "
                        f"rolled back, nothing changed.\n\n{text}",
                        {"failed_call": i, "tool": name, "rolled_back": True,
                         "results": results, "error": res.payload})
        results.append(res.payload)

    names = [n for n, _ in plan]
    label = f"batch: {names[0]}" + (f" (+{len(names) - 1} more)" if len(names) > 1 else "")
    merged = _fold(proj, before_ids, label)
    after_ids = _history_ids(proj)
    body = {"calls": len(plan), "tools": names, "results": results,
            "history_entry": merged["id"] if merged else None,
            "undo_steps": 1 if merged else len(after_ids - before_ids)}
    return {"content": [{"type": "text", "text": json.dumps(body, indent=2, default=str)}],
            "structuredContent": body, "isError": False}


def find_images(payload: Any, *, base: Path | None = None) -> list[Path]:
    """Existing image files named anywhere in the payload, in order, deduped."""
    found: list[Path] = []

    def visit(v: Any) -> None:
        if isinstance(v, dict):
            for x in v.values():
                visit(x)
        elif isinstance(v, list):
            for x in v:
                visit(x)
        elif isinstance(v, str) and Path(v).suffix.lower() in _IMAGE_MIME:
            p = Path(v)
            if not p.is_absolute() and base is not None:
                p = base / p
            try:
                if p.is_file() and p not in found:
                    found.append(p)
            except OSError:
                pass

    visit(payload)
    return found


def shape_result(res: RunResult, *, attach_images: bool = True,
                 cwd: str | None = None) -> dict:
    """Plain-dict form of the MCP CallToolResult (content, structuredContent,
    isError), independent of the mcp package version."""
    is_error = res.timed_out or res.exit_code != 0 or (
        isinstance(res.payload, dict) and "error" in res.payload and len(res.payload) == 1)
    content: list[dict] = []
    if res.payload is not None:
        text = json.dumps(res.payload, indent=2, default=str)
    else:
        text = res.stdout.strip()
    if res.timed_out:
        text = (text + "\n" if text else "") + "error: the command timed out and was killed"
    if is_error or (res.payload is None and res.stderr.strip()):
        tail = "\n".join(res.stderr.strip().splitlines()[-30:])
        if tail:
            text = (text + "\n\n" if text else "") + f"stderr:\n{tail}"
        text = (text + "\n" if text else "") + f"exit code: {res.exit_code}"
    content.append({"type": "text", "text": text or "(no output)"})
    if attach_images and not is_error:
        for p in find_images(res.payload, base=Path(cwd) if cwd else None)[:MAX_IMAGES]:
            data = p.read_bytes()
            if len(data) > MAX_IMAGE_BYTES:
                continue
            content.append({"type": "image", "data": base64.b64encode(data).decode("ascii"),
                            "mimeType": _IMAGE_MIME[p.suffix.lower()]})
    out: dict = {"content": content, "isError": bool(is_error)}
    if isinstance(res.payload, dict):
        out["structuredContent"] = res.payload
    return out


# ---------------------------------------------------------------- resources

def skills_dir() -> Path | None:
    """The agent skills: packaged copy (wheel, `_skills`) or the repo checkout."""
    here = Path(__file__).resolve().parent
    for cand in (here / "_skills", here.parents[1] / "skills"):
        if cand.is_dir():
            return cand
    return None


def _front_matter_description(text: str) -> str:
    """`description:` of a SKILL.md front matter: inline, quoted, or a
    folded/literal block (`>-`, `|`) of indented lines."""
    if not text.startswith("---"):
        return ""
    lines = text.split("---", 2)[1].splitlines()
    for i, line in enumerate(lines):
        if not line.startswith("description:"):
            continue
        v = line.split(":", 1)[1].strip()
        if v[:1] in (">", "|"):
            block = []
            for nxt in lines[i + 1:]:
                if nxt and not nxt[0].isspace():
                    break
                block.append(nxt.strip())
            return " ".join(b for b in block if b)
        return v.strip('"').strip("'")
    return ""


def skill_resources(d: Path | None = None) -> list[dict]:
    """Each skill's SKILL.md as `skill://<name>` and its reference files
    (`references/*.md`, which the SKILL.md bodies point to) as
    `skill://<name>/references/<file>`. `evals/` (skill test cases) are not
    served."""
    d = d or skills_dir()
    if d is None:
        return []
    out = []
    for f in sorted(d.glob("*/SKILL.md")):
        name = f.parent.name
        desc = _front_matter_description(f.read_text(encoding="utf-8"))
        out.append({"uri": f"skill://{name}", "name": name, "path": f,
                    "description": desc, "mimeType": "text/markdown"})
        for ref in sorted((f.parent / "references").glob("*.md")):
            out.append({"uri": f"skill://{name}/references/{ref.name}",
                        "name": f"{name}/references/{ref.name}", "path": ref,
                        "description": f"Reference file of the {name} skill "
                                       f"(linked from its SKILL.md).",
                        "mimeType": "text/markdown"})
    return out


INSTRUCTIONS = """\
Machine-embroidery digitizing with Ink/Stitch. Every tool is one command of the
`cli-anything-inkstitch` CLI and returns its --json payload; a failing command
returns isError with the CLI's error body and stderr.

Typical flow: doctor (engine, schema, debug files; `smoke: true` exports a test
fill) -> document_open (creates the project file; pass its path as
`project` on later calls, unless the server was started with --project) ->
schema_extract once if a payload mentions the bootstrap schema -> element_list
-> params_set / tools_* -> document_set_fabric (underlay, pull compensation and
travel for the fabric; "standard" if unknown) -> validate_run -> export_file ->
preview_stitch_sim (returns the needle-path image).

`batch` runs several project edits all or nothing as one undo step. Tool
annotations say which tools only read (readOnlyHint) and which change the
design (destructiveHint); `session_undo` reverts one call or one batch.

Read the skill resources first (skill://cli-anything-inkstitch and its
references for every command, skill://embroidery-digitization for parameter
choices). Look at previews, not
stitch counts: a plausible count proves nothing about the geometry.
"""


# ---------------------------------------------------------------- server

def make_server(*, project: str | None = None, binary: str | None = None,
                groups: list[str] | None = None, exclude: list[str] | None = None,
                timeout: float | None = 600.0, attach_images: bool = True,
                cwd: str | None = None):
    """The low-level mcp Server with tools mined from the CLI."""
    import mcp_types as types
    from mcp.server.lowlevel import Server

    from cli_anything_inkstitch import __version__

    specs = {s.name: s for s in build_tool_specs(groups=groups, exclude=exclude)}
    tools = [types.Tool(name=s.name, description=s.description,
                        input_schema=s.input_schema(),
                        annotations=types.ToolAnnotations(
                            read_only_hint=s.read_only,
                            destructive_hint=s.destructive,
                            open_world_hint=False))
             for s in specs.values()]
    tools.append(types.Tool(
        name=BATCH_TOOL, description=BATCH_DESCRIPTION,
        input_schema=batch_input_schema(batch_tool_names(specs)),
        annotations=types.ToolAnnotations(read_only_hint=False, destructive_hint=True,
                                          open_world_hint=False)))

    async def on_list_tools(ctx, params):
        return types.ListToolsResult(tools=tools)

    async def on_call_tool(ctx, params):
        if params.name == BATCH_TOOL and BATCH_TOOL not in specs:
            shaped = await run_batch(specs, dict(params.arguments or {}), project=project,
                                     binary=binary, timeout=timeout, cwd=cwd)
            return types.CallToolResult(
                content=[types.TextContent(text=c["text"]) for c in shaped["content"]],
                is_error=shaped["isError"],
                structured_content=shaped.get("structuredContent"))
        spec = specs.get(params.name)
        if spec is None:
            return types.CallToolResult(
                content=[types.TextContent(text=f"unknown tool {params.name!r}")],
                is_error=True)
        try:
            argv = build_argv(spec, dict(params.arguments or {}),
                              project=project, binary=binary)
        except ToolArgumentError as e:
            return types.CallToolResult(content=[types.TextContent(text=str(e))],
                                        is_error=True)
        res = await run_cli(argv, timeout=timeout, cwd=cwd)
        shaped = shape_result(res, attach_images=attach_images, cwd=cwd)
        content = []
        for c in shaped["content"]:
            if c["type"] == "text":
                content.append(types.TextContent(text=c["text"]))
            else:
                content.append(types.ImageContent(data=c["data"], mime_type=c["mimeType"]))
        return types.CallToolResult(content=content, is_error=shaped["isError"],
                                    structured_content=shaped.get("structuredContent"))

    resources = skill_resources()

    async def on_list_resources(ctx, params):
        return types.ListResourcesResult(resources=[
            types.Resource(uri=r["uri"], name=r["name"], description=r["description"] or None,
                           mime_type=r["mimeType"]) for r in resources])

    async def on_read_resource(ctx, params):
        uri = str(params.uri)
        for r in resources:
            if r["uri"] == uri:
                return types.ReadResourceResult(contents=[types.TextResourceContents(
                    uri=uri, mime_type=r["mimeType"],
                    text=r["path"].read_text(encoding="utf-8"))])
        raise ValueError(f"unknown resource {uri!r}")

    return Server("cli-anything-inkstitch", version=__version__,
                  instructions=INSTRUCTIONS,
                  on_list_tools=on_list_tools, on_call_tool=on_call_tool,
                  on_list_resources=on_list_resources, on_read_resource=on_read_resource)


def serve_stdio(server) -> None:
    import anyio
    from mcp.server.stdio import stdio_server

    async def main() -> None:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    anyio.run(main)


# ---------------------------------------------------------------- HTTP (P9-1c)

LOOPBACK = ("127.0.0.1", "localhost", "::1")
TOKEN_ENV = "INKSTITCH_MCP_TOKEN"
REFUSED_BODY_MAX = 1_000_000  # bytes read from a request without the token


class HTTPSetupError(ValueError):
    pass


def _bearer_guard(app, token: str):
    """Pure-ASGI wrapper: every HTTP request needs `Authorization: Bearer
    <token>` (constant-time compare); lifespan and other scopes pass through
    so the session manager still starts."""
    import hmac
    want = f"Bearer {token}".encode()

    async def guarded(scope, receive, send):
        if scope["type"] == "http":
            got = dict(scope.get("headers") or []).get(b"authorization", b"")
            if not hmac.compare_digest(got, want):
                # Read the request before answering: closing with its body
                # unread resets the connection, and the client can lose the 401.
                seen = 0
                while seen <= REFUSED_BODY_MAX:
                    message = await receive()
                    seen += len(message.get("body", b""))
                    if not message.get("more_body"):
                        break
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"text/plain"),
                                        (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body",
                            "body": b"missing or wrong bearer token\n"})
                return
        await app(scope, receive, send)
    return guarded


def http_app(server, *, host: str = "127.0.0.1", path: str = "/mcp",
             token: str | None = None):
    """The Streamable HTTP ASGI app for `server`.

    A tool call runs CLI commands that read and write files on this machine,
    so the server is local-only unless a token guards it: a non-loopback
    host without a token is refused. On loopback the SDK's DNS-rebinding
    protection stays on (Host/Origin must be localhost); on another host the
    bearer token is the guard and Host checking is left to the token."""
    from mcp.server.transport_security import TransportSecuritySettings
    if host not in LOOPBACK and not token:
        raise HTTPSetupError(
            f"--host {host} exposes every tool (file reads and writes on this machine) "
            f"to the network; set a bearer token with --token or {TOKEN_ENV}")
    security = None
    if host not in LOOPBACK:
        security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    app = server.streamable_http_app(streamable_http_path=path, host=host,
                                     transport_security=security)
    return _bearer_guard(app, token) if token else app


def serve_http(server, *, host: str = "127.0.0.1", port: int = 8765,
               path: str = "/mcp", token: str | None = None) -> None:
    import uvicorn
    uvicorn.run(http_app(server, host=host, path=path, token=token),
                host=host, port=port, log_level="warning")
