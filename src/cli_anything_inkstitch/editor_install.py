"""Put the shared browser editor on a site (`editor install`).

The editor's source is `editor/` in the repository; its built copy ships in the
package (`editor_app/`). The build is the same for every site: the address it is
served at, the page title and the site's own name, logo, colours and wording are
filled in here, so a site keeps its look when the editor is updated.

The editor is built on tatami.ninja by Anam Ahmed and is not under this
repository's license: see editor/NOTICE.md, which is installed with it.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

APP = Path(__file__).resolve().parent / "editor_app"
MANIFEST = ".editor-files.json"      # what the last install wrote, so an update removes only that
_BASE = b"/__EDITOR_BASE__/"
_TEXT = {".html", ".js", ".css", ".json", ".svg"}
# src/brand.ts SiteProfile, plus the page head's title and description
SITE_KEYS = {"name", "product", "url", "logo", "theme", "notes", "title", "description",
             "api", "upload", "download", "place"}
NOTE_KEYS = {"home", "saving", "tour", "tourChip", "about"}


class EditorError(ValueError):
    pass


def read_site(path: Path) -> dict:
    """The site's profile; `logo` may be SVG markup or an .svg file next to the profile."""
    try:
        site = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise EditorError(f"{path}: {exc}") from exc
    if not isinstance(site, dict):
        raise EditorError(f"{path}: a JSON object is expected")
    unknown = sorted(set(site) - SITE_KEYS) + [f"notes.{k}" for k in sorted(set(site.get("notes") or {}) - NOTE_KEYS)]
    if unknown:
        raise EditorError(f"{path}: unknown setting(s) {', '.join(unknown)}")
    bad = [k for k in site.get("theme") or {} if not k.startswith("--")]
    if bad:
        raise EditorError(f"{path}: theme names start with --: {', '.join(bad)}")
    place = site.get("place")
    if place is not None and not (isinstance(place, dict) and place.get("label") and place.get("spots")
                                  and all(isinstance(s, dict) and s.get("id") and s.get("label") for s in place["spots"])):
        raise EditorError(f'{path}: place needs a label and spots, each with an id and a label')
    if site.get("download", "page") not in ("page", "here"):
        raise EditorError(f'{path}: download is "page" or "here"')
    logo = site.get("logo")
    if logo and not logo.lstrip().startswith("<"):
        file = path.parent / logo
        if not file.is_file():
            raise EditorError(f"{path}: logo {logo} is not there")
        site["logo"] = file.read_text(encoding="utf-8")
    return site


def _files() -> dict[str, bytes]:
    if not (APP / "index.html").is_file():
        raise EditorError("this install has no built editor (editor/README.md says how to build it)")
    return {p.relative_to(APP).as_posix(): p.read_bytes() for p in sorted(APP.rglob("*")) if p.is_file()}


def install(out: Path, base: str = "/studio/", site: dict | None = None, force: bool = False) -> dict:
    """Write the editor for one site into `out`; files of an earlier install that are gone go too."""
    site = dict(site or {})
    base = "/" + base.strip("/") + "/" if base.strip("/") else "/"
    if not re.fullmatch(r"[A-Za-z0-9._~/-]+", base):
        raise EditorError(f"not an address to serve from: {base}")
    files = _files()
    product, name = site.get("product", "Design Studio"), site.get("name")
    title = site.pop("title", None) or (f"{product} — {name}" if name else product)
    description = site.pop("description", None) or "Design your own embroidery in the browser."
    page = files["index.html"].decode("utf-8")
    page = page.replace("%EDITOR_TITLE%", html.escape(title)).replace("%EDITOR_DESCRIPTION%", html.escape(description))
    files["index.html"] = page.encode("utf-8")
    files["site.js"] = ("EDITOR_SITE = " + json.dumps(site, ensure_ascii=False, indent=2, sort_keys=True)
                        + ";\n").encode("utf-8")
    if site.get("logo"):
        files["favicon.svg"] = site["logo"].encode("utf-8")
    files = {k: v.replace(_BASE, base.encode()) if Path(k).suffix in _TEXT else v for k, v in files.items()}

    out = Path(out)
    record = out / MANIFEST
    before = set(json.loads(record.read_text(encoding="utf-8"))) if record.is_file() else None
    if before is None and out.exists() and any(out.iterdir()) and not force:
        raise EditorError(f"{out} has files that `editor install` did not write (use --force to write over them)")
    changed = []
    for rel, data in files.items():
        path = out / rel
        if not path.is_file() or path.read_bytes() != data:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            changed.append(rel)
    removed = []
    for rel in sorted((before or set()) - set(files)):
        path = (out / rel).resolve()
        if path.is_relative_to(out.resolve()) and path.is_file():
            path.unlink()
            removed.append(rel)
    record.write_text(json.dumps(sorted(files), indent=0) + "\n", encoding="utf-8")
    return {"out": str(out), "base": base, "files": len(files), "changed": len(changed), "removed": len(removed),
            "credit": "built on tatami.ninja by Anam Ahmed, used with permission (NOTICE.md)"}
