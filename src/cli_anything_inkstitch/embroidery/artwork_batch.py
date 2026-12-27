"""Digitize a folder of artwork and report on it (`artwork batch`).

Every step is the CLI's own command, run in a child process: one design that
hangs, crashes or cannot be traced costs its own row in the report and nothing
else. What each design went through is in its folder: the project, the SVG, the
machine file, check.png and result.json.
"""

from __future__ import annotations

import csv
import html
import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ART = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg")
MANIFEST = "designs.csv"
TRACE_PX = 2000


class StepFailed(Exception):
    pass


def find_designs(folder: Path) -> list[dict]:
    """[{file, width_mm?, fabric?, colors?}]: designs.csv's rows, then every
    other artwork file in the folder."""
    rows, seen = [], set()
    manifest = folder / MANIFEST
    if manifest.exists():
        with open(manifest, newline="", encoding="utf-8-sig") as f:
            for n, raw in enumerate(csv.DictReader(f), start=2):
                row = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
                name = row.get("file")
                if not name:
                    raise ValueError(f"{MANIFEST} line {n}: no file")
                if not (folder / name).is_file():
                    raise ValueError(f"{MANIFEST} line {n}: {name} is not in the folder")
                try:
                    width = float(row["width_mm"]) if row.get("width_mm") else None
                    colors = int(row["colors"]) if row.get("colors") else None
                except ValueError:
                    raise ValueError(f"{MANIFEST} line {n}: width_mm and colors must be numbers") from None
                seen.add(name)
                rows.append({"file": name, "width_mm": width, "colors": colors,
                             "fabric": row.get("fabric") or None})
    rows += [{"file": p.name} for p in sorted(folder.iterdir())
             if p.suffix.lower() in ART and p.name not in seen]
    if not rows:
        raise ValueError(f"no artwork in {folder} ({', '.join(e[1:] for e in ART)})")
    return rows


def _cli(args, deadline: float, binary) -> dict:
    left = deadline - time.monotonic()
    if left <= 0:
        raise StepFailed("ran out of time")
    base = [sys.executable, "-m", "cli_anything_inkstitch", "--json"]
    if binary:
        base += ["--binary", binary]
    try:
        done = subprocess.run([*base, *args], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=left)
    except subprocess.TimeoutExpired:
        raise StepFailed(f"{' '.join(args[:4][-2:])}: ran out of time") from None
    try:
        out = json.loads(done.stdout)
    except ValueError:
        out = {}
    if done.returncode or "error" in out:
        why = (out.get("error") or {}).get("message") if isinstance(out.get("error"), dict) else None
        lines = done.stderr.strip().splitlines()
        raise StepFailed(why or (lines[-1] if lines else f"exit code {done.returncode}"))
    return out


def run_design(art: Path, home: Path, *, width_mm: float, colors: int, fabric: str | None,
               target: float, tries: int, fmt: str, timeout: int, log_path, binary) -> dict:
    """One design, start to machine file. Never raises."""
    started = time.monotonic()
    deadline = started + timeout
    row = {"file": art.name, "width_mm": width_mm, "fabric": fabric or "standard", "folder": home.name}
    step = "start"
    try:
        home.mkdir(parents=True, exist_ok=True)
        project = str(home / "design.json")
        source = art
        if art.suffix.lower() == ".svg":
            step = "draw the SVG"
            import resvg_py
            source = home / f"{home.name}.png"     # the log names the design after it
            source.write_bytes(bytes(resvg_py.svg_to_bytes(svg_path=str(art), width=TRACE_PX, dpi=96)))
        step = "trace"
        _cli(["document", "import-image", "--project", project, "--image", str(source),
              "--width-mm", f"{width_mm:g}", "--colors", str(colors), "--force"], deadline, binary)
        step = "set the fabric"
        _cli(["--project", project, "document", "set-fabric", fabric or "standard"], deadline, binary)
        step = "make satins"
        _cli(["--project", project, "tools", "shapes-to-satin"], deadline, binary)
        step = "compare and fix"
        got = _cli(["--project", project, "artwork", "fix", "--art", str(source),
                    "--target", f"{target:g}", "--tries", str(tries), "--out", str(home / "check.png"),
                    *(["--log", str(log_path)] if log_path else [])], deadline, binary)
        step = "export"
        out = _cli(["--project", project, "export", "file", "--format", fmt,
                    "--out", str(home / f"{_slug(art.stem)}.{fmt}")], deadline, binary)
        row.update(
            status=got["status"], score=got["score"], score_before=got["score_before"],
            review=got["review"], pull_risk=got["pull_risk"]["level"],
            fixed=[f"{c.get('element') or ''}: {c['did']}".lstrip(": ")
                   for r in got["rounds"] if r["kept"] for c in r["changes"]],
            left=[{k: sp[k] for k in ("kind", "area_mm2", "bbox_mm")} for sp in got["spots"]],
            rounds=len(got["rounds"]), stitches=out.get("stitches"),
            machine_file=f"{home.name}/{_slug(art.stem)}.{fmt}", picture=f"{home.name}/check.png")
    except Exception as e:  # noqa: BLE001 - one design must not stop the night
        row.update(status="failed", failed_at=step, error=str(e))
    row["seconds"] = round(time.monotonic() - started, 1)
    if home.is_dir():
        (home / "result.json").write_text(json.dumps(row, indent=2), encoding="utf-8")
    return row


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("._") or "design"


def run_batch(folder: Path, out: Path, *, width_mm: float, colors: int, fabric, target: float,
              tries: int, fmt: str, limit, jobs, timeout: int, log_path=None, binary=None) -> dict:
    designs = find_designs(folder)[:limit]
    out.mkdir(parents=True, exist_ok=True)
    jobs = jobs or max(1, (os.cpu_count() or 2) // 2)
    names: dict[str, int] = {}
    work = []
    for d in designs:
        slug = _slug(Path(d["file"]).stem)
        names[slug] = names.get(slug, 0) + 1
        work.append((folder / d["file"], out / (slug if names[slug] == 1 else f"{slug}-{names[slug]}"),
                     {"width_mm": d.get("width_mm") or width_mm, "colors": d.get("colors") or colors,
                      "fabric": d.get("fabric") or fabric}))
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        rows = list(pool.map(lambda w: run_design(
            w[0], w[1], **w[2], target=target, tries=tries, fmt=fmt, timeout=timeout,
            log_path=log_path, binary=binary), work))
    report = {
        "designs": len(rows),
        **{s: sum(r["status"] == s for r in rows) for s in ("passed", "needs_review", "failed")},
        "passed_first_time": sum(r["status"] == "passed" and not r["fixed"] for r in rows),
        "minutes": round((time.monotonic() - started) / 60, 1), "target": target,
        "report": str(out / "report.html"), "results": rows,
    }
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (out / "report.html").write_text(report_html(report), encoding="utf-8")
    return report


_STATUS = {"passed": "Passed", "needs_review": "Needs a look", "failed": "Failed"}


def report_html(report: dict) -> str:
    """The report page: what needs a person first, then the rest by score."""
    e = html.escape
    order = {"failed": 0, "needs_review": 1, "passed": 2}
    rows = sorted(report["results"], key=lambda r: (order[r["status"]], r.get("score") or 0))
    cards = []
    for r in rows:
        def items(title, lines):
            return (f"<h3>{title}</h3><ul>" + "".join(f"<li>{e(str(x))}</li>" for x in lines[:12])
                    + (f"<li>and {len(lines) - 12} more</li>" if len(lines) > 12 else "")
                    + "</ul>") if lines else ""
        if r["status"] == "failed":
            body = f"<p>Stopped at “{e(r['failed_at'])}”: {e(r['error'])}</p>"
            score = ""
        else:
            score = f"<b>{r['score']}</b><span>was {r['score_before']}</span>"
            body = (f"<img src=\"{e(r['picture'])}\" alt=\"Artwork, stitches and differences of "
                    f"{e(r['file'])}\" loading=\"lazy\">"
                    + items("Look at", r["review"]) + items("Fixed", r["fixed"])
                    + f"<p class=m>{e(r['fabric'])}, {r['width_mm']:g} mm wide, "
                      f"{r['stitches'] or '?'} stitches, pull risk {r['pull_risk']}, "
                      f"{r['seconds']:g} s, <a href=\"{e(r['machine_file'])}\">machine file</a></p>")
        cards.append(f"<article class={r['status']}><header><h2>{e(r['file'])}</h2>"
                     f"<em>{_STATUS[r['status']]}</em><div>{score}</div></header>{body}</article>")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Stitching report</title><style>
body{{font:16px/1.5 system-ui,sans-serif;margin:0 auto;max-width:1100px;padding:24px;color:#1b1b1b;background:#f6f6f4}}
h1{{font-size:26px;margin:0}} h2{{font-size:18px;margin:0;overflow-wrap:anywhere}} h3{{font-size:14px;margin:12px 0 2px}}
article{{background:#fff;border:1px solid #ddd;border-radius:8px;padding:16px;margin:16px 0}}
header{{display:flex;gap:12px;align-items:baseline;flex-wrap:wrap}} header div{{margin-left:auto}}
header b{{font-size:24px;margin-right:8px}} header span,.m{{color:#5c5c5c;font-size:14px}}
em{{font-style:normal;font-size:13px;padding:2px 8px;border-radius:99px;background:#dff0e2;color:#17502a}}
.needs_review em{{background:#fdeccb;color:#6b4300}} .failed em{{background:#f8d9d7;color:#7c1a14}}
img{{width:100%;height:auto;margin-top:12px}} ul{{margin:0;padding-left:20px}}
</style></head><body><h1>Stitching report</h1>
<p>{report['designs']} designs in {report['minutes']:g} minutes. {report['passed']} passed
({report['passed_first_time']} without a fix), {report['needs_review']} need a look,
{report['failed']} failed. {report['target']:g} of 10 passes.</p>
{''.join(cards)}</body></html>
"""
