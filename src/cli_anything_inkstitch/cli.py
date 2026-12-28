"""Click root + global flags + error handling shim."""

from __future__ import annotations

import sys
import traceback

import click

from cli_anything_inkstitch import __version__
from cli_anything_inkstitch.errors import CLIError
from cli_anything_inkstitch.output import print_error


def _json_requested(group: click.Group, args: list[str]) -> bool:
    """`--json` among the root options, i.e. before the first command name.
    Read from argv because a usage error can happen before any context holds
    the parsed flag."""
    for a in args:
        if a == "--json":
            return True
        if a in group.commands:
            return False
    return False


class GroupedCLI(click.Group):
    """Group that catches CLIError and translates to the documented exit codes."""

    def main(self, args=None, prog_name=None, complete_var=None,
             standalone_mode=True, **extra):
        """Click's own usage errors (missing required option, a click.Path
        that doesn't exist, unknown option or command) are raised while it
        parses, before invoke() below. Under --json they ignored the flag:
        plain usage text and exit 2, which SPEC §1 reserves for project/SVG
        errors (AUDIT M4). With --json they now use the documented error
        shape and exit 1 (user error). Without --json Click's text and exit
        code are unchanged."""
        argv = list(sys.argv[1:] if args is None else args)
        if not standalone_mode or not _json_requested(self, argv):
            return super().main(args=args, prog_name=prog_name, complete_var=complete_var,
                                standalone_mode=standalone_mode, **extra)
        try:
            return super().main(args=argv, prog_name=prog_name, complete_var=complete_var,
                                standalone_mode=False, **extra)
        except click.UsageError as e:
            import json as _json
            msg = e.format_message()
            click.echo(f"error: {msg}", err=True)
            body = {"type": "UsageError", "message": msg}
            if e.ctx is not None:
                body["usage"] = e.ctx.get_usage()
            click.echo(_json.dumps({"error": body}))
            sys.exit(1)
        except click.ClickException as e:       # standalone behaviour, unchanged
            e.show()
            sys.exit(e.exit_code)
        except click.Abort:
            click.echo("Aborted!", err=True)
            sys.exit(1)
        except click.exceptions.Exit as e:
            sys.exit(e.exit_code)

    def invoke(self, ctx: click.Context):
        from cli_anything_inkstitch.history import one_command
        try:
            with one_command():
                return super().invoke(ctx)
        except CLIError as e:
            print_error(ctx, e.error_type, str(e))
            sys.exit(e.exit_code)
        except (click.ClickException, click.Abort, click.exceptions.Exit, BrokenPipeError):
            raise
        except Exception as e:
            # a bug or an input nobody foresaw: a --json caller still gets the
            # documented error shape, and the traceback stays on stderr
            if not (ctx.obj or {}).get("json"):
                raise
            traceback.print_exc()
            print_error(ctx, "InternalError", f"{type(e).__name__}: {e}")
            sys.exit(1)


@click.group(cls=GroupedCLI, invoke_without_command=True)
@click.option("--json", "as_json", is_flag=True, help="Emit machine-readable JSON.")
@click.option("--project", "-p", "project_path", type=click.Path(), default=None,
              help="Absolute path to .inkstitch-cli.json project file.")
@click.option("--inkstitch-binary", "binary_override", type=click.Path(), default=None,
              help="Path to the Ink/Stitch binary (overrides discovery).")
@click.option("--verbose", "-v", is_flag=True)
@click.option("--debug", is_flag=True)
@click.version_option(__version__)
@click.pass_context
def root(ctx, as_json, project_path, binary_override, verbose, debug):
    ctx.ensure_object(dict)
    ctx.obj["json"] = as_json
    ctx.obj["project_path"] = project_path
    ctx.obj["binary_override"] = binary_override
    ctx.obj["verbose"] = verbose
    ctx.obj["debug"] = debug

    if ctx.invoked_subcommand is None:
        if project_path is None:
            click.echo(ctx.get_help())
            ctx.exit(0)
        # REPL stub for v0.1
        from cli_anything_inkstitch.repl import run_repl
        run_repl(ctx)


# ---- subcommand registration ----

from cli_anything_inkstitch.commands import (  # noqa: E402
    document as _document,
    element as _element,
    params as _params,
    commands_group as _commands_group,
    tools as _tools,
    validate as _validate,
    preview as _preview,
    export as _export,
    schema_group as _schema_group,
    session as _session,
    font as _font,
    artifact as _artifact,
    brand as _brand,
    colorway as _colorway,
    regress as _regress,
)

root.add_command(_document.document, "document")
root.add_command(_element.element, "element")
root.add_command(_params.params, "params")
root.add_command(_commands_group.commands_group, "commands")
root.add_command(_tools.tools, "tools")
root.add_command(_validate.validate, "validate")
root.add_command(_preview.preview, "preview")
root.add_command(_export.export, "export")
root.add_command(_schema_group.schema_group, "schema")
root.add_command(_session.session, "session")
root.add_command(_font.font, "font")
root.add_command(_artifact.artifact, "artifact")
root.add_command(_brand.brand, "brand")
root.add_command(_colorway.colorway, "colorway")
root.add_command(_regress.regress, "regress")
from cli_anything_inkstitch.commands import multihoop as _multihoop  # noqa: E402
root.add_command(_multihoop.multihoop, "multihoop")
from cli_anything_inkstitch.commands import puff as _puff  # noqa: E402
_tools.tools.add_command(_puff.puff_cmd, "puff")
_tools.tools.add_command(_puff.puff_check_cmd, "puff-check")
from cli_anything_inkstitch.commands import raised as _raised  # noqa: E402
_tools.tools.add_command(_raised.raise_lettering, "raise-lettering")
from cli_anything_inkstitch.commands import texture as _texture  # noqa: E402
_tools.tools.add_command(_texture.carve, "carve")
_tools.tools.add_command(_texture.hand_stitch, "hand-stitch")
from cli_anything_inkstitch.commands import open_fills as _open_fills  # noqa: E402
_tools.tools.add_command(_open_fills.trapunto, "trapunto")
_tools.tools.add_command(_open_fills.ripple_fill, "ripple-fill")
from cli_anything_inkstitch.commands import cutwork as _cutwork  # noqa: E402
_tools.tools.add_command(_cutwork.cutwork, "cutwork")
from cli_anything_inkstitch.commands import applique as _applique  # noqa: E402
root.add_command(_applique.applique, "applique")
from cli_anything_inkstitch.commands import gradient as _gradient  # noqa: E402
root.add_command(_gradient.gradient, "gradient")
from cli_anything_inkstitch.commands import machine_import as _machine_import  # noqa: E402
_document.document.add_command(_machine_import.import_machine, "import-machine")
from cli_anything_inkstitch.commands import design_import as _design_import  # noqa: E402
_document.document.add_command(_design_import.import_design, "import-design")
from cli_anything_inkstitch.commands import editor as _editor  # noqa: E402
root.add_command(_editor.editor, "editor")
from cli_anything_inkstitch.commands import motif as _motif  # noqa: E402
root.add_command(_motif.motif, "motif")
root.add_command(_motif.fishbone, "fishbone")
from cli_anything_inkstitch.commands import knots as _knots  # noqa: E402
root.add_command(_knots.knots, "knots")
from cli_anything_inkstitch.commands import photo as _photo  # noqa: E402
root.add_command(_photo.photo, "photo")
from cli_anything_inkstitch.commands import artwork as _artwork  # noqa: E402
root.add_command(_artwork.artwork, "artwork")
from cli_anything_inkstitch.commands import learn as _learn  # noqa: E402
root.add_command(_learn.learn, "learn")
from cli_anything_inkstitch.commands import mcp_group as _mcp_group  # noqa: E402
root.add_command(_mcp_group.mcp_group, "mcp")
from cli_anything_inkstitch.commands import doctor as _doctor  # noqa: E402
root.add_command(_doctor.doctor, "doctor")
from cli_anything_inkstitch.commands import machine as _machine  # noqa: E402
_document.document.add_command(_machine.set_machine, "set-machine")
_document.document.add_command(_machine.list_machines, "list-machines")
from cli_anything_inkstitch.commands import name_tokens as _name_tokens  # noqa: E402
_document.document.add_command(_name_tokens.apply_name_tokens, "apply-name-tokens")
from cli_anything_inkstitch.commands import simplify as _simplify  # noqa: E402
_tools.tools.add_command(_simplify.simplify, "simplify")
