"""`mcp` command group (P9-1): run the CLI as an MCP server.

    cli-anything-inkstitch mcp serve [--project P] [--groups document,params] [--exclude X]
    cli-anything-inkstitch mcp tools [--groups ...]      # the tool list, for inspection

Tools are mined from the Click tree (mcp_server.build_tool_specs); each call
runs the real CLI with --json in a child process.
"""

from __future__ import annotations

import click

from cli_anything_inkstitch.errors import CLIError
from cli_anything_inkstitch.output import emit


def _split(values: tuple[str, ...]) -> list[str] | None:
    out = [v.strip() for raw in values for v in raw.split(",") if v.strip()]
    return out or None


@click.group("mcp")
def mcp_group():
    """Serve every CLI command as an MCP tool (Model Context Protocol)."""


_groups_opt = click.option(
    "--groups", multiple=True,
    help="Only expose these top-level groups (comma-separated or repeated), "
         "e.g. document,element,params,tools,validate,preview,export. "
         "Default: all.")
_exclude_opt = click.option(
    "--exclude", multiple=True,
    help="Drop commands by tool name (tools_puff) or path ('tools puff').")


@mcp_group.command("serve")
@_groups_opt
@_exclude_opt
@click.option("--timeout", "timeout_s", type=float, default=600.0, show_default=True,
              help="Seconds before a tool call's CLI process is killed.")
@click.option("--no-images", is_flag=True,
              help="Do not attach preview images named in a result's payload.")
@click.option("--cwd", type=click.Path(file_okay=False), default=None,
              help="Working directory for tool calls (relative paths resolve here).")
@click.option("--transport", type=click.Choice(["stdio", "http"]), default="stdio",
              show_default=True,
              help="stdio for a local client; http (Streamable HTTP) for remote agents.")
@click.option("--host", default="127.0.0.1", show_default=True,
              help="http: address to bind. Anything but loopback needs --token.")
@click.option("--port", type=click.IntRange(1, 65535), default=8765, show_default=True,
              help="http: port.")
@click.option("--path", "http_path", default="/mcp", show_default=True,
              help="http: endpoint path.")
@click.option("--token", envvar="INKSTITCH_MCP_TOKEN", default=None,
              help="http: require `Authorization: Bearer TOKEN` on every request "
                   "(env INKSTITCH_MCP_TOKEN).")
@click.pass_context
def serve_cmd(ctx, groups, exclude, timeout_s, no_images, cwd, transport, host, port,
              http_path, token):
    """Run the MCP server on stdio (default) or Streamable HTTP. The global
    --project and --inkstitch-binary become the default for every tool call;
    a call may pass its own `project`.

    Claude Desktop / Claude Code config:

    \b
      {"mcpServers": {"inkstitch": {"command": "cli-anything-inkstitch",
                                    "args": ["mcp", "serve"]}}}

    Remote: `mcp serve --transport http --host 0.0.0.0 --token SECRET`
    serves http://HOST:8765/mcp; clients send `Authorization: Bearer SECRET`.
    """
    try:
        from cli_anything_inkstitch.mcp_server import make_server, serve_stdio
        server = make_server(project=ctx.obj.get("project_path"),
                             binary=ctx.obj.get("binary_override"),
                             groups=_split(groups), exclude=_split(exclude),
                             timeout=timeout_s, attach_images=not no_images, cwd=cwd)
    except ImportError as e:
        raise CLIError(
            f"the MCP server needs the 'mcp' package ({e}); "
            "install with: pip install 'cli-anything-inkstitch[mcp]'") from e
    if transport == "http":
        from cli_anything_inkstitch.mcp_server import HTTPSetupError, serve_http
        try:
            import uvicorn  # noqa: F401
        except ImportError as e:
            raise CLIError(f"--transport http needs uvicorn ({e}); "
                           "install with: pip install 'cli-anything-inkstitch[mcp]'") from e
        try:
            serve_http(server, host=host, port=port, path=http_path, token=token)
        except HTTPSetupError as e:
            raise CLIError(str(e)) from e
        return
    serve_stdio(server)


@mcp_group.command("tools")
@_groups_opt
@_exclude_opt
@click.option("--names-only", is_flag=True, help="Only the tool names.")
@click.pass_context
def tools_cmd(ctx, groups, exclude, names_only):
    """List the MCP tools `mcp serve` would expose, with their input schemas."""
    from cli_anything_inkstitch.mcp_server import EXCLUDED, build_tool_specs
    specs = build_tool_specs(groups=_split(groups), exclude=_split(exclude))
    if names_only:
        payload = {"count": len(specs), "tools": [s.name for s in specs]}
    else:
        payload = {"count": len(specs),
                   "excluded": EXCLUDED,
                   "tools": [{"name": s.name, "command": " ".join(s.path),
                              "description": s.description,
                              "annotations": s.annotations(),
                              "effect": s.effect_reason,
                              "inputSchema": s.input_schema()} for s in specs]}

    def human(console):
        for s in specs:
            console.print(f"{s.name:36s} {' '.join(s.path)}")
        console.print(f"{len(specs)} tools")

    emit(ctx, payload, human=human)
