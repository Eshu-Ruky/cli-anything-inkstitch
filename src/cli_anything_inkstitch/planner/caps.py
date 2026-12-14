"""End caps and per-letter outlines.

Import these names through `planner.columns` (it re-exports them); this module
is loaded by it, at its end."""
from __future__ import annotations
from pathlib import Path
import numpy as np
from .columns import (  # noqa: E402  staying names (loaded before this module)
    Cap,
    Letter,
    SATIN_MIN_MM,
    STRAY_MM,
    _ray,
    _read_machine_file,
    word_box,
)


# ---------------------------------------------------------------- end caps and per-letter outlines

CAP_DEPTH_MM = 1.8           # how far the cap reaches into the column from its end edge


CAP_OVERHANG_MM = 0.3        # past the end edge, and past each side of the column


CAP_MEET_MM = 1.0            # where the edge is past the rung, the cap still overlaps the column this much


RUN_SIMPLIFY_MM = 0.1       # outline paths keep the letter's shape this closely (a click is ~0.1 mm)


def end_name(letter: Letter, ci: int, end: str) -> str:
    """How a job names a column end: the letter, its column number from 1, start or end ("N1.end")."""
    return f"{letter.char}{ci + 1}.{end}"


OPEN_REACH_MM = 3.0          # an end whose letter edge is at most this far past its rung is open


EDGE_PROBE_MM = 0.2          # rays to the edge start this far inside the rung's ends


def open_ends(letter: Letter) -> list[tuple[int, str, np.ndarray, np.ndarray, np.ndarray, float]]:
    """Column ends at the letter's edge (not butting another stroke): (column, "start"/"end", left,
    right, unit vector into the column, reach). Left and right are where the letter's edge is, past
    the column's own end rung: an angled terminal (an S) can reach a little past a square rung, and
    `reach` is how far the cap must come in to meet the rung. A butt end looks out through the stroke
    it meets, much further than OPEN_REACH_MM."""
    from shapely.geometry import MultiLineString

    boundary = MultiLineString([np.vstack([c, c[:1]]) for c in letter.outline])
    out = []
    for ci, col in enumerate(letter.columns):
        if col.closed or len(col.pairs) < 2:
            continue
        for end, k, nk in (("start", 0, 1), ("end", -1, -2)):
            L, R = (np.array(p, float) for p in col.pairs[k])
            mid = (L + R) / 2
            w = R - L
            if np.hypot(*w) < 0.5:
                continue
            w /= np.hypot(*w)
            t = np.array([-w[1], w[0]])
            if np.dot(t, np.mean(col.pairs[nk], axis=0) - mid) < 0:
                t = -t
            d_mid = _ray(boundary, mid + t * EDGE_PROBE_MM, -t, 4 * OPEN_REACH_MM)
            if d_mid is None or d_mid - EDGE_PROBE_MM > OPEN_REACH_MM:
                continue
            edge = []
            for P, inward in ((L, w), (R, -w)):
                q = P + inward * EDGE_PROBE_MM + t * EDGE_PROBE_MM
                d = _ray(boundary, q, -t, 4 * OPEN_REACH_MM)
                d = EDGE_PROBE_MM if d is None or d - EDGE_PROBE_MM > OPEN_REACH_MM else d
                edge.append(P - t * (d - EDGE_PROBE_MM))
            Le, Re = edge
            we = (Re - Le) / (np.hypot(*(Re - Le)) or 1)
            te = np.array([-we[1], we[0]])
            if np.dot(te, t) < 0:
                te = -te
            reach = max(float(np.dot(P - E, te)) for P, E in ((L, Le), (R, Re)))
            out.append((ci, end, Le, Re, te, max(reach, 0.0)))
    return out


def plan_caps(letter: Letter, start: tuple[float, float], depth: float = CAP_DEPTH_MM,
              overhang: float = CAP_OVERHANG_MM, skip: set[str] = frozenset()) -> list[Cap]:
    """A cap on each open end not in `skip`, in the order that keeps the jumps short, starting from
    `start` (where the letter's last column ends). Each cap is sewn from its nearer side."""
    todo = []
    for ci, end, L, R, t, reach in open_ends(letter):
        if end_name(letter, ci, end) in skip:
            continue
        w = (R - L) / np.hypot(*(R - L))
        deep = max(depth, reach + CAP_MEET_MM)
        a = (L - w * overhang - t * overhang, L - w * overhang + t * deep)
        b = (R + w * overhang - t * overhang, R + w * overhang + t * deep)
        todo.append((ci, end, a, b, float(np.hypot(*(R - L)) + 2 * overhang)))
    caps, here = [], np.array(start, float)
    while todo:
        def cost(item):
            _, _, a, b, _ = item
            return min(np.hypot(*(np.mean(a, axis=0) - here)), np.hypot(*(np.mean(b, axis=0) - here)))
        item = min(todo, key=cost)
        todo.remove(item)
        ci, end, a, b, width = item
        if np.hypot(*(np.mean(b, axis=0) - here)) < np.hypot(*(np.mean(a, axis=0) - here)):
            a, b = b, a
        caps.append(Cap(ci, end, [tuple(map(tuple, a)), tuple(map(tuple, b))], round(width, 2)))
        here = np.mean(b, axis=0)
    return caps


def plan_runs(letter: Letter, start: tuple[float, float]) -> list[np.ndarray]:
    """The letter's outline as closed paths (outer and counters), each starting at its point nearest
    to where the needle is, nearest contour first."""
    from shapely.geometry import LinearRing

    rings = []
    for c in letter.outline:
        r = LinearRing(c).simplify(RUN_SIMPLIFY_MM)
        pts = np.array(r.coords)[:-1]
        if len(pts) >= 3:
            rings.append(pts)
    out, here = [], np.array(start, float)
    while rings:
        k = min(range(len(rings)), key=lambda i: np.hypot(*(rings[i] - here).T).min())
        ring = rings.pop(k)
        j = int(np.argmin(np.hypot(*(ring - here).T)))
        path = np.vstack([ring[j:], ring[:j], ring[j:j + 1]])
        out.append(path)
        here = path[-1]
    return out


def plan_letter_extras(letters: list[Letter], caps: bool, runs: bool, depth: float = CAP_DEPTH_MM,
                       overhang: float = CAP_OVERHANG_MM, skip: set[str] = frozenset()) -> None:
    """Fill each letter's caps and outline runs, sewn after its columns."""
    for lt in letters:
        last = lt.columns[-1]
        here = tuple(np.mean(last.pairs[-1], axis=0))     # a ring ends at its start, or past it
        lt.caps = plan_caps(lt, here, depth, overhang, skip) if caps else []
        if lt.caps:
            here = tuple(np.mean(lt.caps[-1].pairs[1], axis=0))
        lt.runs = plan_runs(lt, here) if runs else []


def sewing_runs(path: str | Path, letters: list[Letter], at: tuple[float, float] | None = None) -> list[tuple]:
    """What the file sews near the word, in order, as (letter, kind, index, points): kind "column"
    (satin across a column), "cap" (short stitches inside a cap, off the edge) or "outline" (short
    stitches along the letter's edge). Stretches too short to be more than a tie or a pass are left out."""
    import pyembroidery
    from shapely.geometry import MultiLineString, Point
    from shapely.strtree import STRtree

    p = _read_machine_file(path)
    a = np.array([(x / 10.0, -y / 10.0) for x, y, c in p.stitches if (c & pyembroidery.COMMAND_MASK) == pyembroidery.STITCH])
    x0, y0, x1, y1 = word_box(letters)
    if at is None:
        a += [(x0 + x1) / 2 - (a[:, 0].min() + a[:, 0].max()) / 2, (y0 + y1) / 2 - (a[:, 1].min() + a[:, 1].max()) / 2]
    else:
        a -= [at[0] - (x0 + x1) / 2, at[1] - (y0 + y1) / 2]
    seg = np.hypot(*np.diff(a, axis=0).T)
    longest = np.maximum(np.concatenate([[0], seg]), np.concatenate([seg, [0]]))
    col_ids, col_shapes, cap_ids, cap_shapes, cap_dirs = [], [], [], [], []
    for li, lt in enumerate(letters):
        for ci, c in enumerate(lt.columns):
            col_ids.append((li, ci))
            col_shapes.append(c.shape())
        for k, cp in enumerate(lt.caps):
            cap_ids.append((li, k))
            cap_shapes.append(cp.shape().buffer(0.15))
            o, i = (np.array(q) for q in cp.pairs[0])
            cap_dirs.append((i - o) / (np.hypot(*(i - o)) or 1))
    edges = [MultiLineString([np.vstack([c, c[:1]]) for c in lt.outline]) for lt in letters]
    col_tree = STRtree(col_shapes)
    steps = np.diff(a, axis=0)
    labels = []
    for n, (q, ln) in enumerate(zip(a, longest)):
        pt = Point(q)
        lab = None
        if ln >= SATIN_MIN_MM:
            k = col_tree.nearest(pt)
            if col_shapes[k].distance(pt) <= STRAY_MM:
                lab = (col_ids[k][0], "column", col_ids[k][1])
        else:
            # A cap stitch runs along the column, across the end edge; an outline runs along the edge.
            adjacent = [steps[j] for j in (n - 1, n) if 0 <= j < len(steps) and np.hypot(*steps[j]) >= CAP_STITCH_MIN_MM]
            for (cli, k), sh, d in zip(cap_ids, cap_shapes, cap_dirs):
                if sh.contains(pt) and any(abs(np.dot(s, d)) / np.hypot(*s) >= 0.7 for s in adjacent):
                    lab = (cli, "cap", k)
                    break
            if lab is None:
                d_edge = [e.distance(pt) for e in edges]
                li = int(np.argmin(d_edge))
                if d_edge[li] <= OUTLINE_NEAR_MM:
                    lab = (li, "outline", 0)
        labels.append(lab)
    out = []
    for lab in labels:
        lab = lab or (None, None, None)
        if out and tuple(out[-1][:3]) == lab:
            out[-1][3] += 1
        else:
            out.append([*lab, 1])
    keep = [tuple(r) for r in out if r[0] is not None and r[3] >= MIN_POINTS[r[1]]]
    merged = []
    for r in keep:
        if merged and merged[-1][:3] == r[:3]:
            merged[-1] = (*r[:3], merged[-1][3] + r[3])
        else:
            merged.append(r)
    return merged


OUTLINE_NEAR_MM = 0.3      # a short stitch this close to the letter's edge is the outline


CAP_STITCH_MIN_MM = 1.2    # a cap's stitches are about its depth plus overhang long


# Column: as MIN_RUN. A cap is dozens of points (56-94 on a 12.9 mm word); an outline turning a corner beside a
# cap passes a few points along the column inside it, which mustn't count as the cap sewn again.
# An outline is hundreds of points; a column's tie-off and the next one's tie-in on the letter's edge
# (an N's diagonal ending at its corners) are about six.
MIN_POINTS = {"column": 6, "cap": 16, "outline": 12}


def check_letter_order(path: str | Path, letters: list[Letter], at: tuple[float, float] | None = None) -> dict:
    """Per letter: its columns, then its caps (each in one piece, in the planned order), then its
    outline, before the next letter starts."""
    seq = sewing_runs(path, letters, at)
    rows, blocks = [], []
    for li, kind, idx, _ in seq:
        if not blocks or blocks[-1] != li:
            blocks.append(li)
    for li, lt in enumerate(letters):
        mine = [(k, i) for l, k, i, _ in seq if l == li]
        kinds = []
        for k, _ in mine:
            if not kinds or kinds[-1] != k:
                kinds.append(k)
        want = ["column"] + (["cap"] if lt.caps else []) + (["outline"] if lt.runs else [])
        caps_seen = [i for k, i in mine if k == "cap"]
        pieces = {k: caps_seen.count(k) for k in range(len(lt.caps))}
        caps_ok = caps_seen == list(range(len(lt.caps)))
        rows.append({"letter": lt.char, "order": kinds, "caps_sewn": len(set(caps_seen)), "caps": len(lt.caps),
                     "cap_pieces": [pieces[k] for k in range(len(lt.caps))],
                     "ok": kinds == want and caps_ok})
    return {"letters": rows, "letters_one_block_each": blocks == list(range(len(letters))),
            "ok": all(r["ok"] for r in rows) and blocks == list(range(len(letters)))}
