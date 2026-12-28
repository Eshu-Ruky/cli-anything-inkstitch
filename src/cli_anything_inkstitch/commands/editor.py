"""`editor`: the shared browser editor. Logic: editor_install.py."""

from __future__ import annotations

from pathlib import Path

import click

from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import require_absolute


@click.group()
def editor():
    """The browser embroidery editor that ships with the CLI."""


@editor.command("install")
@click.option("--out", "out_dir", required=True, type=click.Path(file_okay=False),
              help="Folder the site serves the editor from.")
@click.option("--base", default="/studio/", show_default=True, help="Address of that folder on the site.")
@click.option("--site", "site_file", type=click.Path(exists=True, dir_okay=False), default=None,
              help="The site's own name, logo, colours and wording (JSON; keys in editor/README.md).")
@click.option("--force", is_flag=True, help="Write into a folder that already has other files.")
@click.pass_context
def install_cmd(ctx, out_dir, base, site_file, force):
    """Write the built editor into a site's folder, with that site's look.

    Run it again after updating the CLI: only files it wrote before are
    replaced or removed.
    """
    from cli_anything_inkstitch import editor_install as ei
    try:
        site = ei.read_site(Path(site_file)) if site_file else None
        done = ei.install(Path(require_absolute(out_dir, "out")), base, site, force)
    except ei.EditorError as exc:
        raise UserError(str(exc)) from exc
    emit(ctx, done, human=f"editor in {done['out']}: {done['files']} files, {done['changed']} changed")
