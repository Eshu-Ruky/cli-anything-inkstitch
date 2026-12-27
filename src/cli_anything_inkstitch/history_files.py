"""Where a history patch's XML lives once the project is saved.

The project JSON is parsed and rewritten on every command, so only small XML stays in it. A longer
string (a whole-document before/after, a big subtree) becomes a gzip file named by its content hash
in ``.undo/<project file name>/`` next to the project, and the patch holds ``{"file": name}`` in
its place. Undo therefore works on a design of any size; until M-5a a change of more than 256 KB was
recorded without its content and could not be undone.

The files are written before the JSON that names them, and dropped after it once no entry does.
"""

from __future__ import annotations

import gzip
import hashlib
import os
from pathlib import Path
from typing import Any, Callable

from cli_anything_inkstitch.errors import ProjectError

INLINE_XML_CHARS = 16 * 1024


def history_dir(project_path: str) -> Path:
    p = Path(project_path)
    return p.parent / ".undo" / p.name


def _map_xml(patch: dict, fn: Callable[[Any], Any]) -> dict:
    """`patch` with fn applied to every XML value, those inside a multi included."""
    out = {k: fn(v) if k.endswith("_xml") else v for k, v in patch.items()}
    if "patches" in patch:
        out["patches"] = [_map_xml(p, fn) for p in patch["patches"]]
    return out


def store(project_path: str, history: dict) -> tuple[dict, set[str]]:
    """`history` as it goes into the project JSON, and the names of the files it uses. The
    history passed in is left as it is."""
    folder = history_dir(project_path)
    used: set[str] = set()

    def put(xml):
        if isinstance(xml, str) and len(xml) > INLINE_XML_CHARS:
            data = xml.encode("utf-8")
            name = f"{hashlib.sha256(data).hexdigest()[:32]}.xml.gz"
            path = folder / name
            if not path.exists():
                folder.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                tmp.write_bytes(gzip.compress(data, compresslevel=6, mtime=0))
                os.replace(tmp, path)
            xml = {"file": name}
        if isinstance(xml, dict):
            used.add(xml["file"])
        return xml

    entries = [{**e, "patch": _map_xml(e["patch"], put)} for e in history.get("entries", [])]
    return {**history, "entries": entries}, used


def prune(project_path: str, used: set[str]) -> None:
    """Delete this project's history files that no entry names any more."""
    folder = history_dir(project_path)
    if folder.is_dir():
        for f in folder.glob("*.xml.gz"):
            if f.name not in used:
                f.unlink(missing_ok=True)


def load(project_path: str, patch: dict) -> dict:
    """`patch` with its XML read back in."""
    def get(xml):
        if not isinstance(xml, dict):
            return xml
        path = history_dir(project_path) / xml["file"]
        try:
            return gzip.decompress(path.read_bytes()).decode("utf-8")
        except (OSError, EOFError) as e:
            raise ProjectError(
                f"undo/redo is unavailable for this history entry: its file {path} can't be read. "
                "Keep the .undo folder next to the project when you move it.") from e
    return _map_xml(patch, get)
