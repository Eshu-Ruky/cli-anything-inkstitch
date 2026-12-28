"""`editor install`: the shared browser editor written into a site."""
from __future__ import annotations

import json
import re

from click.testing import CliRunner

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.editor_install import APP


def install(*args, ok=True):
    res = CliRunner().invoke(root, ["--json", "editor", "install", *map(str, args)])
    assert (res.exit_code == 0) is ok, res.output
    return json.loads(res.output) if ok else res.output


def site(tmp_path, **more):
    (tmp_path / "logo.svg").write_text("<svg viewBox='0 0 1 1'/>")
    path = tmp_path / "site.json"
    path.write_text(json.dumps({"name": "Thread & Co", "logo": "logo.svg", "theme": {"--sb-accent": "#0a0"}, **more}))
    return path


def test_the_page_finds_its_files_and_has_the_sites_look(tmp_path):
    out = tmp_path / "site"
    install("--out", out, "--base", "embroidery/editor", "--site", site(tmp_path))
    page = (out / "index.html").read_text(encoding="utf-8")
    assert "<title>Design Studio — Thread &amp; Co</title>" in page
    links = re.findall(r'(?:src|href)="(/[^"]+)"', page)
    assert len(links) >= 5
    for link in links:
        assert link.startswith("/embroidery/editor/")
        assert (out / link.removeprefix("/embroidery/editor/")).is_file(), link
    assert '"--sb-accent": "#0a0"' in (out / "site.js").read_text(encoding="utf-8")
    assert (out / "favicon.svg").read_text(encoding="utf-8").startswith("<svg")
    left = [p for p in out.rglob("*") if p.is_file() and b"__EDITOR_BASE__" in p.read_bytes()]
    assert left == []


def test_the_credit_goes_with_it(tmp_path):
    install("--out", tmp_path / "site")
    assert "Anam Ahmed" in (tmp_path / "site" / "NOTICE.md").read_text(encoding="utf-8")
    assert any("tatami.ninja by Anam Ahmed" in p.read_text(encoding="utf-8") for p in (APP / "assets").glob("*.js"))


def test_an_update_removes_only_its_own_old_files(tmp_path):
    out = tmp_path / "site"
    install("--out", out)
    (out / "assets" / "old-1.js").write_text("old")
    record = out / ".editor-files.json"
    record.write_text(json.dumps([*json.loads(record.read_text(encoding="utf-8")), "assets/old-1.js", "../keep.txt"]))
    (out / "robots.txt").write_text("the site's own")
    (tmp_path / "keep.txt").write_text("outside")
    again = install("--out", out)
    assert (again["changed"], again["removed"]) == (0, 1)
    assert not (out / "assets" / "old-1.js").exists()
    assert (out / "robots.txt").exists() and (tmp_path / "keep.txt").exists()


def test_refuses_a_folder_it_did_not_write_and_a_misspelt_setting(tmp_path):
    out = tmp_path / "site"
    out.mkdir()
    (out / "mine.txt").write_text("x")
    assert "did not write" in install("--out", out, ok=False)
    assert "unknown setting(s) colour" in install("--out", tmp_path / "b", "--site", site(tmp_path, colour="red"), ok=False)
    assert not (tmp_path / "b").exists()


def test_a_site_with_a_product_and_its_own_api(tmp_path):
    spots = [{"id": "front", "label": "Front"}]
    out = tmp_path / "a"
    install("--out", out, "--site", site(tmp_path, api="https://api.site.test", upload=False, download="here",
                                         place={"label": "Put on cap", "spots": spots}))
    text = (out / "site.js").read_text(encoding="utf-8")
    assert json.loads(text.removeprefix("EDITOR_SITE = ").rstrip(";\n"))["place"]["spots"] == spots
    for bad in ({"place": {"label": "Put on cap"}}, {"place": {"label": "x", "spots": [{"id": "front"}]}}, {"download": "zip"}):
        said = install("--out", tmp_path / "b", "--site", site(tmp_path, **bad), ok=False)
        assert next(iter(bad)) in said
