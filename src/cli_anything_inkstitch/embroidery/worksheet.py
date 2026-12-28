"""Production worksheet (P7-6): the sheet that goes to the machine with the file.

One page for the operator: which threads to load in which order, how many
stitches and trims, the sewn size, the hoop or cap frame, the fabric and the
backing. Every number on it is read from the engine or from the machine file
the engine writes, never recomputed from the SVG (CLAUDE.md "No write without
a read" applies to reads too: a size measured from our own geometry would
disagree with the stitch file on any design with pull compensation).

Sources, each one the engine's own output:

* **Thread order, names, numbers, manufacturer, colours, sewn size, plan
  stitch count** -- the engine's Thread List extension,
  ``lib/extensions/thread_list.py ThreadList.effect`` / ``get_threadlist``.
  It builds the stitch plan with the document's own ``collapse_len_mm`` /
  ``min_stitch_len_mm`` metadata and matches every colour block to the
  ``thread-palette`` metadata (``ThreadCatalog.match_and_apply_palette``),
  the same matching the PES/JEF writers get, so the names here are the names
  the machine file and the engine's own threadlist .txt carry. The text is
  parsed by line shape, not by its labels: the labels go through ``_()`` and
  are translated in a non-English locale.
* **Stitches, trims, colour changes and stitches per thread as sewn** -- the
  machine file ``output`` writes in the project's machine format, decoded by
  pyembroidery (``engine_output.py``). This is the count the machine shows:
  it includes lock stitches and the long stitches a format splits, so it is
  not the plan count, and both are reported.

Hoop, fabric and thread weight are our own project facts (``session.hoop``,
``session.context``, embroidery/thread_weight.py); the engine has no notion of
them.
"""

from __future__ import annotations

import re
from datetime import date

# lib/extensions/thread_list.py get_threadlist, one line per colour block:
#   f"{i + 1} {thread.name} #{thread.number} - {thread.manufacturer} (#{hex_digits.lower()})"
# name, number and manufacturer may be empty (a colour with no palette match
# keeps only its hex), so every group but the index and hex may be "".
_THREAD_LINE = re.compile(
    r"^(?P<index>\d+) (?P<name>.*?) ?#(?P<number>[^#]*?) - (?P<manufacturer>.*?) ?"
    r"\(#(?P<hex>[0-9a-fA-F]{6})\)$")
# f"{label} (mm): {width} x {height}" -- the only header line with two numbers
_SIZE_LINE = re.compile(r":\s*(?P<w>[0-9.]+) x (?P<h>[0-9.]+)\s*$")
_INT_LINE = re.compile(r":\s*(?P<n>\d+)\s*$")


def _field(v: str) -> str:
    """A thread with no palette match has name/number/manufacturer None
    (lib/threads/color.py ThreadColor.__init__ defaults), and the f-string
    prints the word "None"."""
    v = v.strip()
    return "" if v == "None" else v


def parse_threadlist(text: str) -> dict:
    """The engine's threadlist text -> {width_mm, height_mm, stitches, colors, threads}.

    Layout (get_threadlist): a title, the "Design Details" block (title,
    size, stitches, colours, in that order), "Thread Order" (one numbered
    line per colour block), then "Thread Used" (the same threads,
    de-duplicated, unnumbered). Only the numbered lines are colour blocks.
    """
    out = {"width_mm": None, "height_mm": None, "stitches": None, "colors": None,
           "threads": []}
    ints = []
    for line in text.splitlines():
        line = line.rstrip()
        m = _THREAD_LINE.match(line)
        if m:
            out["threads"].append({
                "index": int(m["index"]),
                "name": _field(m["name"]),
                "number": _field(m["number"]),
                "manufacturer": _field(m["manufacturer"]),
                "hex": "#" + m["hex"].lower(),
            })
            continue
        if out["width_mm"] is None:
            m = _SIZE_LINE.search(line)
            if m:
                out["width_mm"], out["height_mm"] = float(m["w"]), float(m["h"])
                continue
        if out["width_mm"] is not None and len(ints) < 2 and not out["threads"]:
            m = _INT_LINE.search(line)
            if m:
                ints.append(int(m["n"]))
    if len(ints) == 2:
        out["stitches"], out["colors"] = ints
    # "Thread Used" lines have no index, so they never match; the numbered
    # ones must run 1..n in order or the parse has gone wrong
    if [t["index"] for t in out["threads"]] != list(range(1, len(out["threads"]) + 1)):
        raise ValueError("thread list numbering is not 1..n")
    return out


def machine_summary(pattern) -> dict:
    """Counts from a decoded machine file, per colour block and in total.

    A block ends at a COLOR_CHANGE (or NEEDLE_SET); a change before the first
    stitch opens no block (NEEDLE_SET formats announce the first needle). A
    STOP does not start a block: it pauses the machine on the same thread
    (engine_output.decode_machine_file counts them apart). Coordinates are
    pyembroidery's 0.1 mm.
    """
    from cli_anything_inkstitch import stitch_stream

    stream = stitch_stream.from_pattern(pattern)
    key = {"STITCH": "stitches", "TRIM": "trims", "JUMP": "jumps", "STOP": "stops"}
    totals = {"stitches": 0, "trims": 0, "jumps": 0, "color_changes": 0, "stops": 0}
    for cmd, _x, _y in stream:
        if cmd == "END":
            break
        if cmd in key:
            totals[key[cmd]] += 1
    blocks = []
    for recs in stitch_stream.color_blocks(stream):
        b = {"stitches": 0, "trims": 0, "jumps": 0}
        for cmd, _x, _y in recs:
            if key.get(cmd) in b:
                b[key[cmd]] += 1
        blocks.append(b)
    totals["color_changes"] = max(len(blocks) - 1, 0)
    return {**totals, "blocks": blocks}


# context keys, in the order the sheet shows them. "fabric" is the fabric
# preset (P7-1, commands/tools.py FABRICS); the rest are `document
# set-context` fields.
FABRIC_KEYS = (("fabric", "Fabric preset"), ("material", "Material"),
               ("stretch", "Stretch"), ("thread", "Thread type"),
               ("hoop_tension", "Hooping"))


def frame_of(session: dict) -> dict:
    """The hoop or cap frame the design sews in.

    A cap on a cap driver (cap_frame wide-angle / standard) is not hooped:
    the frame is the cap frame, with cap.py's limits for it. Hooped flat
    (cap_frame flat, or no cap) uses session.hoop.
    """
    from cli_anything_inkstitch import cap

    ctx = session.get("context") or {}
    lim = cap.limits(ctx)
    if lim and lim.get("cap_frame") in ("wide-angle", "standard"):
        return {"kind": "cap frame", "name": f"{lim['cap_frame']} cap frame, sewing area",
                "width_mm": lim["max_width_mm"], "height_mm": lim["max_height_mm"],
                "cap_style": lim.get("cap_style")}
    hoop = session.get("hoop") or {}
    return {"kind": "hoop", "name": hoop.get("name") or "custom",
            "width_mm": hoop.get("width_mm"), "height_mm": hoop.get("height_mm"),
            "cap_style": lim.get("cap_style") if lim else None}


KNOCKDOWN_LABEL = "Knockdown (match fabric)"


def laydown_thread(root) -> dict | None:
    """The laydown's thread (P7-5): its colour, and whether it is a colour
    block of its own (the first block, since it sews first) or shares the
    first art element's thread. None when the design has no laydown."""
    from cli_anything_inkstitch.embroidery.sequence import is_laydown, paints
    from cli_anything_inkstitch.svg.elements import classify
    lay = art = None
    for e in root.iter():
        if not isinstance(e.tag, str) or not e.get("d"):
            continue
        if any(isinstance(a.tag, str) and a.tag.split("}")[-1] in ("defs", "metadata")
               for a in e.iterancestors()):
            continue
        if is_laydown(e):
            if lay is None and paints(e):
                lay = paints(e)[0]
        elif lay is not None and classify(e) != "unassigned" and paints(e):
            art = paints(e)[0]
            break
    if lay is None:
        return None
    return {"color": lay, "own_block": art is None or art.lower() != lay.lower()}


def build(threadlist: dict, machine: dict, session: dict, *, title: str, fmt: str,
          spm: int, laydown: dict | None = None, weights: dict | None = None) -> dict:
    """The worksheet data: everything the PDF prints, and the JSON payload.

    ``weights``: thread_weight.sheet_advice. A thread's hex is the document's
    own colour, also with a palette (lib/threads/catalog.py
    ThreadCatalog.apply_palette renames a block, it does not recolour it)."""
    ctx = session.get("context") or {}
    threads = [dict(t) for t in threadlist["threads"]]
    if laydown and threads:
        # P7-9 review: an operator reading "#ffffff" may sew white mesh on a dark
        # towel; the laydown is sewn in whatever thread matches the garment
        if laydown["own_block"] and threads[0]["hex"].lower() == laydown["color"].lower():
            threads[0]["role"] = "knockdown"
        else:
            threads[0]["role"] = "knockdown+art"
    blocks = machine["blocks"]
    notes = []
    aligned = len(blocks) == len(threads)
    if aligned:
        for t, b in zip(threads, blocks):
            # per-thread trims are not reported: a format may store the trim
            # that ends one thread after the colour change that starts the next
            t["stitches"] = b["stitches"]
    else:
        notes.append(f"The {fmt} file has {len(blocks)} colour block(s), the engine's "
                     f"thread list {len(threads)}; per-thread counts left out")
    if threads and threads[0].get("role") == "knockdown":
        notes.append("Thread 1 is the knockdown (laydown) under the design: sew it in a "
                     "thread that matches the garment, whatever colour is shown")
    elif threads and threads[0].get("role") == "knockdown+art":
        notes.append("The knockdown sews first in thread 1, the same thread as the first "
                     "art: it shows past the design in that colour")
    if threads and not any(t["name"] for t in threads):
        notes.append(NO_PALETTE_NOTE)
    frame = frame_of(session)
    w, h = threadlist["width_mm"], threadlist["height_mm"]
    fits = None
    if w is not None and frame.get("width_mm") and frame.get("height_mm"):
        fw, fh = float(frame["width_mm"]), float(frame["height_mm"])
        if frame["kind"] == "cap frame":
            fits = w <= fw and h <= fh
        else:
            # a hoop takes the design either way round
            fits = (w <= fw and h <= fh) or (w <= fh and h <= fw)
        if not fits:
            notes.append(f"Design {w:g} x {h:g} mm does not fit the {frame['kind']} "
                         f"\"{frame['name']}\" ({fw:g} x {fh:g} mm)")
    fabric = [(label, ctx[k]) for k, label in FABRIC_KEYS if ctx.get(k)]
    if frame.get("cap_style"):
        fabric.append(("Cap", frame["cap_style"]))
    missing = [name for name, present in (("fabric", bool(fabric)),
                                          ("backing", bool(ctx.get("stabilizer"))))
               if not present]
    thread_use = _thread_use(threads, weights, session)
    minutes = machine["stitches"] / max(spm, 1)
    return {
        "title": title,
        "date": date.today().isoformat(),
        "format": fmt,
        "width_mm": w, "height_mm": h,
        "stitches": machine["stitches"],
        "plan_stitches": threadlist["stitches"],
        "trims": machine["trims"],
        "color_changes": machine["color_changes"],
        "stops": machine["stops"],
        "jumps": machine["jumps"],
        "spm": spm,
        "run_minutes": round(minutes, 1),
        "thread_palette": session.get("thread_palette"),
        "threads": threads,
        "thread_use": thread_use,
        "frame": {**frame, "fits": fits},
        "fabric": [{"label": k, "value": v} for k, v in fabric],
        "backing": ctx.get("stabilizer"),
        "intent": ctx.get("intent"),
        "missing": missing,
        "notes": notes,
    }


def _thread_use(threads: list[dict], weights: dict | None, session: dict) -> dict | None:
    """Puts "weight" on every thread and returns what the sheet says up top."""
    from cli_anything_inkstitch.embroidery import thread_weight as tw
    if weights is None or not threads:
        return None
    fallback = weights["choice"] if weights["choice"] != "auto" else tw.STANDARD
    for t in threads:
        t["weight"] = (weights["colors"].get(t["hex"].lower()) or {}).get("weight", fallback)
    used = sorted({t["weight"] for t in threads})
    if len(used) == 1:
        text = f"{used[0]} weight" + (" for every thread" if len(threads) > 1 else "")
    else:
        text = ", ".join(
            f"{w} weight for thread{'s' if len(n) > 1 else ''} {_and(n)}"
            for w in used for n in [[t["index"] for t in threads if t["weight"] == w]])
    out = {"text": text, "needle": tw.needle_for(used),
           "density_planned": weights["density_planned"], "warnings": weights["warnings"],
           "reasons": {c: r["reason"] for c, r in weights["colors"].items()}}
    if "metal" in str(session.get("thread_palette") or "").lower():
        # Madeira gives metallic thread larger needles, by product
        out["needle"] = None
    return out


def _and(numbers: list[int]) -> str:
    s = [str(n) for n in numbers]
    return s[0] if len(s) == 1 else ", ".join(s[:-1]) + " and " + s[-1]


# --- PDF ------------------------------------------------------------------

# The JSON note tells whoever runs the CLI what to do; the printed sheet goes to people who don't.
NO_PALETTE_NOTE = ("No thread matched a palette, so only colours are listed: "
                   "`document set-palette` prints thread names and numbers")
NO_NAME_LABEL = "match the colour"


def _printed(note: str) -> str:
    """A note as the sheet prints it, without the command it names."""
    if note == NO_PALETTE_NOTE:
        return "Thread names are not listed: match the colour swatch"
    return note


def _rgb(hex_: str):
    from reportlab.lib.colors import HexColor
    return HexColor(hex_)


def _thread_label(t: dict) -> str:
    if t.get("role") == "knockdown":
        return KNOCKDOWN_LABEL + (f" - {t['name']}" if t["name"] else "")
    if t.get("role") == "knockdown+art":
        return (t["name"] or NO_NAME_LABEL) + " + knockdown"
    return t["name"] or NO_NAME_LABEL


def render_pdf(data: dict, segments: list[list[tuple]], out: str) -> None:
    """One A4 page. `segments`: per thread block, [((x0, y0), (x1, y1)), ...]
    in mm, the thread as sewn (needle_path.thread_blocks, stitches only)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas

    pw, ph = A4
    margin = 14 * mm
    c = canvas.Canvas(out, pagesize=A4)
    c.setTitle(f"Production worksheet - {data['title']}")
    c.setAuthor("cli-anything-inkstitch")

    # header
    y = ph - margin
    c.setFont("Helvetica-Bold", 17)
    c.drawString(margin, y - 6 * mm, data["title"])
    c.setFont("Helvetica", 9)
    c.setFillColor(colors.HexColor("#555555"))
    c.drawRightString(pw - margin, y - 2.5 * mm, "PRODUCTION WORKSHEET")
    c.drawRightString(pw - margin, y - 6.5 * mm, data["date"])
    c.setFillColor(colors.black)
    y -= 10 * mm
    c.setStrokeColor(colors.HexColor("#999999"))
    c.setLineWidth(0.6)
    c.line(margin, y, pw - margin, y)

    if data.get("thread_use"):
        y = _draw_thread_use(c, data["thread_use"], margin, y - 4 * mm, pw - 2 * margin)

    # left: design picture inside its frame; right: key facts
    top = y - 5 * mm
    pic_w = pic_h = 86 * mm
    _draw_design(c, data, segments, margin, top - pic_h, pic_w, pic_h)

    fx = margin + pic_w + 8 * mm
    fy = top
    frame = data["frame"]
    rows = [
        ("Size", f"{data['width_mm']:g} x {data['height_mm']:g} mm"
                 f"   ({data['width_mm'] / 25.4:.2f} x {data['height_mm'] / 25.4:.2f} in)"),
        ("Stitches", f"{data['stitches']:,}"),
        ("Colours", f"{len(data['threads'])}  ({data['color_changes']} colour change"
                    f"{'' if data['color_changes'] == 1 else 's'})"),
        ("Trims", f"{data['trims']}"),
        ("Run time", f"about {_minutes(data['run_minutes'])} at {data['spm']} spm"),
        ("File", f".{data['format']}"),
        (frame["kind"].capitalize(), _frame_text(frame)),
    ]
    rows += [(f["label"], str(f["value"])) for f in data["fabric"]] or [("Fabric", None)]
    rows.append(("Backing", data["backing"]))
    if data.get("thread_palette"):
        rows.append(("Palette", data["thread_palette"]))
    label_w = 26 * mm
    value_w = pw - margin - fx - label_w
    for label, value in rows:
        c.setFont("Helvetica-Bold", 9.5)
        c.setFillColor(colors.HexColor("#444444"))
        c.drawString(fx, fy - 4 * mm, label)
        c.setFillColor(colors.black)
        if value is None:
            # not recorded: a line for the operator to write on
            c.setStrokeColor(colors.HexColor("#bbbbbb"))
            c.line(fx + label_w, fy - 4.6 * mm, pw - margin, fy - 4.6 * mm)
            fy -= 7 * mm
            continue
        c.setFont("Helvetica", 9.5)
        for i, part in enumerate(_wrap(c, value, value_w, "Helvetica", 9.5)):
            c.drawString(fx + label_w, fy - 4 * mm - i * 4.2 * mm, part)
            if i:
                fy -= 4.2 * mm
        fy -= 7 * mm
    if frame.get("fits") is False:
        c.setFillColor(colors.HexColor("#b00020"))
        c.setFont("Helvetica-Bold", 9.5)
        c.drawString(fx, fy - 4 * mm, "Design does not fit this frame")
        c.setFillColor(colors.black)
        fy -= 7 * mm

    # thread table
    y = min(top - pic_h, fy) - 9 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(margin, y, "Thread order")
    y -= 3 * mm
    cols = [("#", 8), ("", 10), ("Thread", 46), ("Weight", 16), ("No.", 18), ("Brand", 34),
            ("Hex", 18), ("Stitches", 18), ("Position", 14)]
    xs = [margin]
    for _n, wmm in cols:
        xs.append(xs[-1] + wmm * mm)
    row_h = 7 * mm
    c.setFont("Helvetica-Bold", 8.5)
    c.setFillColor(colors.HexColor("#eeeeee"))
    c.rect(margin, y - row_h, xs[-1] - margin, row_h, stroke=0, fill=1)
    c.setFillColor(colors.black)
    for (name, _w), x in zip(cols, xs):
        c.drawString(x + 1.5 * mm, y - 4.7 * mm, name)
    y -= row_h
    c.setFont("Helvetica", 9)
    c.setStrokeColor(colors.HexColor("#cccccc"))
    for t in data["threads"]:
        if y - row_h < margin + 14 * mm:
            c.showPage()
            y = ph - margin
            c.setFont("Helvetica", 9)
            c.setStrokeColor(colors.HexColor("#cccccc"))
        c.line(margin, y - row_h, xs[-1], y - row_h)
        c.setFillColor(colors.black)
        c.drawString(xs[0] + 1.5 * mm, y - 4.7 * mm, str(t["index"]))
        c.setFillColor(_rgb(t["hex"]))
        c.setStrokeColor(colors.HexColor("#666666"))
        c.rect(xs[1] + 1.5 * mm, y - 5.8 * mm, 6.5 * mm, 4.6 * mm, stroke=1, fill=1)
        c.setStrokeColor(colors.HexColor("#cccccc"))
        c.setFillColor(colors.black)
        cells = [_thread_label(t), f"{t['weight']} wt" if "weight" in t else "",
                 t["number"] or "", t["manufacturer"] or "", t["hex"],
                 f"{t['stitches']:,}" if "stitches" in t else ""]
        for text, x, (_n, wmm) in zip(cells, xs[2:], cols[2:]):
            c.drawString(x + 1.5 * mm, y - 4.7 * mm,
                         _fit(c, text, wmm * mm - 3 * mm, "Helvetica", 9))
        # position: which needle bar holds this thread, for the operator
        c.rect(xs[8] + 2 * mm, y - 5.8 * mm, 7 * mm, 4.6 * mm, stroke=1, fill=0)
        y -= row_h

    # notes + sign-off
    y -= 6 * mm
    notes = [_printed(n) for n in data["notes"]]
    if data.get("intent"):
        notes.insert(0, f"Design for: {data['intent']}")
    c.setFont("Helvetica", 8.5)
    for n in notes:
        for part in _wrap(c, n, pw - 2 * margin, "Helvetica", 8.5):
            c.drawString(margin, y, part)
            y -= 4.2 * mm
    # ruled lines for the operator's own notes, down to the sign-off
    y -= 4 * mm
    c.setFont("Helvetica-Bold", 11)
    c.drawString(margin, y, "Notes")
    c.setStrokeColor(colors.HexColor("#dddddd"))
    ly = y - 8 * mm
    while ly > margin + 26 * mm:
        c.line(margin, ly, pw - margin, ly)
        ly -= 8 * mm
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.HexColor("#777777"))
    c.drawString(margin, margin, f"Counts read from the .{data['format']} file the engine "
                 f"writes; size and thread names from Ink/Stitch's thread list.")
    c.setFillColor(colors.black)
    c.setStrokeColor(colors.HexColor("#999999"))
    sx = pw - margin - 70 * mm
    c.setFont("Helvetica", 8.5)
    c.drawString(sx, margin + 16 * mm, "Sewn by")
    c.line(sx + 15 * mm, margin + 15.6 * mm, pw - margin, margin + 15.6 * mm)
    c.drawString(sx, margin + 9 * mm, "Date")
    c.line(sx + 15 * mm, margin + 8.6 * mm, pw - margin, margin + 8.6 * mm)
    c.save()


def _draw_thread_use(c, use: dict, x: float, top: float, w: float) -> float:
    """The box that says which thread weight and needle to use; returns its bottom."""
    from reportlab.lib import colors
    from reportlab.lib.units import mm
    rows = [("Thread weight", use["text"]),
            ("Needle size", f"{use['needle']} for the whole design" if use["needle"]
             else "metallic thread: see the thread maker's needle size")]
    label_w = 40 * mm
    lines = [(label, _wrap(c, text, w - label_w - 6 * mm, "Helvetica-Bold", 13))
             for label, text in rows]
    h = sum(len(t) for _l, t in lines) * 6.5 * mm + 3 * mm
    c.setFillColor(colors.HexColor("#fff6d6"))
    c.setStrokeColor(colors.HexColor("#c9a227"))
    c.setLineWidth(1)
    c.rect(x, top - h, w, h, stroke=1, fill=1)
    c.setFillColor(colors.black)
    y = top - 6 * mm
    for label, text in lines:
        c.setFont("Helvetica", 11)
        c.drawString(x + 3 * mm, y, label)
        c.setFont("Helvetica-Bold", 13)
        for part in text:
            c.drawString(x + label_w, y, part)
            y -= 6.5 * mm
    return top - h


def _draw_design(c, data, segments, x0, y0, w, h):
    """The sewn thread, to scale inside the frame outline (frame centred on
    the design, the way a design is hooped)."""
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    c.setFillColor(colors.HexColor("#f3f1ec"))
    c.setStrokeColor(colors.HexColor("#d8d4cc"))
    c.rect(x0, y0, w, h, stroke=1, fill=1)
    pts = [p for block in segments for seg in block for p in seg]
    if not pts:
        return
    minx = min(p[0] for p in pts)
    maxx = max(p[0] for p in pts)
    miny = min(p[1] for p in pts)
    maxy = max(p[1] for p in pts)
    cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
    dw, dh = max(maxx - minx, 1e-3), max(maxy - miny, 1e-3)
    frame = data["frame"]
    fw, fh = frame.get("width_mm"), frame.get("height_mm")
    # show the frame when the design fills a sensible part of it; a tiny
    # design in a big hoop would draw as a speck
    show_frame = bool(fw and fh) and max(dw / fw, dh / fh) > 0.2
    if show_frame and frame["kind"] == "hoop" and (dw > fw or dh > fh) \
            and dw <= fh and dh <= fw:
        fw, fh = fh, fw       # hooped the other way round
    span_w = max(dw, fw) if show_frame else dw
    span_h = max(dh, fh) if show_frame else dh
    pad = 7 * mm
    s = min((w - 2 * pad) / span_w, (h - 2 * pad) / span_h)
    ox, oy = x0 + w / 2, y0 + h / 2

    def tx(p):            # mm (y down) -> page points (y up)
        return ox + (p[0] - cx) * s, oy - (p[1] - cy) * s

    if show_frame:
        c.setStrokeColor(colors.HexColor("#8a8170"))
        c.setLineWidth(0.8)
        c.setDash(3, 2)
        c.rect(ox - fw * s / 2, oy - fh * s / 2, fw * s, fh * s, stroke=1, fill=0)
        c.setDash()
        c.setFont("Helvetica", 7)
        c.setFillColor(colors.HexColor("#8a8170"))
        # under the frame, outside it, so it never sits on the design
        c.drawCentredString(ox, oy - fh * s / 2 - 3.5 * mm,
                            f"{frame['name']}  {fw:g} x {fh:g} mm")
        # centre marks
        c.setDash()
        c.setLineWidth(0.4)
        for d in (-1, 1):
            c.line(ox + d * fw * s / 2, oy, ox + d * (fw * s / 2 - 3 * mm), oy)
            c.line(ox, oy + d * fh * s / 2, ox, oy + d * (fh * s / 2 - 3 * mm))
    # a thread is ~0.4 mm wide (lib/svg/rendering.py); never thinner than a hairline
    c.setLineWidth(max(0.4 * s, 0.25))
    c.setLineCap(1)
    for block, t in zip(segments, data["threads"] + [None] * len(segments)):
        hex_ = t["hex"] if t else "#333333"
        col = _rgb(hex_)
        # white thread on a light panel: outline it faintly so it shows
        if _luma(hex_) > 0.9:
            c.setStrokeColor(colors.HexColor("#b9b4aa"))
            c.setLineWidth(max(0.4 * s, 0.25) + 0.5)
            p = c.beginPath()
            for a, b in block:
                p.moveTo(*tx(a))
                p.lineTo(*tx(b))
            c.drawPath(p, stroke=1, fill=0)
            c.setLineWidth(max(0.4 * s, 0.25))
        c.setStrokeColor(col)
        p = c.beginPath()
        for a, b in block:
            p.moveTo(*tx(a))
            p.lineTo(*tx(b))
        c.drawPath(p, stroke=1, fill=0)
    c.setLineWidth(1)


def _luma(hex_: str) -> float:
    h = hex_.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _frame_text(frame: dict) -> str | None:
    if not frame.get("width_mm"):
        return frame.get("name")
    return f"{frame['name']}  ({frame['width_mm']:g} x {frame['height_mm']:g} mm)"


def _minutes(m: float) -> str:
    if m < 1:
        return "1 min"
    if m < 60:
        return f"{round(m)} min"
    return f"{int(m // 60)} h {round(m % 60)} min"


def _fit(c, text: str, width: float, font: str, size: float) -> str:
    if c.stringWidth(text, font, size) <= width:
        return text
    while text and c.stringWidth(text + "…", font, size) > width:
        text = text[:-1]
    return text + "…"


def _wrap(c, text: str, width: float, font: str, size: float) -> list[str]:
    words, lines, cur = str(text).split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if c.stringWidth(trial, font, size) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]
