"""Measurements of engine stitch plans for multi-hoop seams (P7-9c).

CLAUDE.md rule 4a: a measurement of engine output is unverified code until
it has been run against a control; tests/test_multihoop.py::TestMeasure
holds the controls.
"""
from __future__ import annotations

import csv
import itertools
import math

from shapely.geometry import LineString, Point
from shapely.strtree import STRtree


def read_csv_plan(path) -> list[tuple[float, float, str, int]]:
    """Engine CSV (format 'csv', 0.1 mm units, origin-relative) as
    [(x_mm, y_mm, kind, block)]; block counts colour changes."""
    out, block = [], 0
    with open(path, newline="") as fh:
        for row in csv.reader(fh):
            if not row or row[0] != "*":
                continue
            kind = row[2].split()[0]
            if kind == "COLOR_CHANGE":
                block += 1
            out.append((float(row[3]) / 10, float(row[4]) / 10, kind, block))
    return out


def block_colors_from_csv(path) -> list[str]:
    with open(path, newline="") as fh:
        return [row[2] for row in csv.reader(fh) if row and row[0] == "$"]


def block_of(path, color: str) -> int:
    """Colour block index of a thread colour in an engine CSV (its thread
    list is in sewing order, one entry per block)."""
    return [c.lower() for c in block_colors_from_csv(path)].index(color.lower())


def segments(plan):
    """Thread laid on the fabric, in sewing order: consecutive STITCH pairs
    (a JUMP or TRIM between two points lays no thread)."""
    segs = []
    for a, b in itertools.pairwise(plan):
        if a[2] == "STITCH" and b[2] == "STITCH" and (a[0], a[1]) != (b[0], b[1]):
            segs.append(((a[0], a[1]), (b[0], b[1]), b[3]))
    return segs


def exposed_travel(segs, block, row_angle_deg=0.0, tol_deg=12.0, cover_mm=0.4, step_mm=0.5,
                   min_len_mm=1.0):
    """(travel_mm, exposed_mm, exposed_points) for one colour block.

    Travel = thread that runs neither along the rows nor across them (an
    underlay row): more than ``tol_deg`` off both, and at least
    ``min_len_mm`` long. The length floor keeps out the turns between rows,
    which run along the shape's edge: on rows that meet a cut edge at 70
    degrees they are 0.26 mm long, sit on the edge, nothing later covers
    them, and they read as 20 mm of "exposed travel" per hooping without it
    (seen on round_patch with angle 20). Travel is running stitch, ~2.5 mm
    (``running_stitch_length_mm``). It is exposed where no
    stitch sewn later passes within ``cover_mm`` (top rows are ~0.25-0.4 mm
    apart, so a sample under a later fill always has one that close)."""
    lines = [LineString([a, b]) for a, b, _ in segs]
    tree = STRtree(lines)
    tot = exp = 0.0
    pts = []
    for i, (a, b, blk) in enumerate(segs):
        if blk != block:
            continue
        L = math.dist(a, b)
        if L < min_len_mm:
            continue
        ang = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) - row_angle_deg
        ang = abs((ang + 90) % 180 - 90)
        if ang < tol_deg or ang > 90 - tol_deg:
            continue
        tot += L
        n = max(1, int(L / step_mm))
        for k in range(n):
            t = (k + 0.5) / n
            p = Point(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            near = tree.query(p.buffer(cover_mm))
            if not any(j > i + 1 and lines[j].distance(p) <= cover_mm for j in near):
                exp += L / n
                pts.append((p.x, p.y))
    return tot, exp, pts


def row_ends(plan_a, centre_a, block_a, plan_b, centre_b, block_b, y_range, bin_mm=0.5,
             row_tol_mm=0.05):
    """Where horizontal rows stop at a vertical seam: [(y, a_end, b_start)].

    Plans are origin-relative (the hoop centre, lib/output.py get_origin);
    adding the frame centre puts them in design mm. Per ``bin_mm`` band of
    y: the right-most point of plan A's horizontal row stitches and the
    left-most of plan B's (A is left of the seam). b_start - a_end < 0 is
    overlap."""
    def rows(plan, centre, block):
        out = {}
        for (a, b, blk) in segments(plan):
            if blk != block or abs(a[1] - b[1]) > row_tol_mm or abs(a[0] - b[0]) < 0.3:
                continue
            y = a[1] + centre[1]
            if not (y_range[0] <= y <= y_range[1]):
                continue
            k = int((y - y_range[0]) // bin_mm)
            xs = (a[0] + centre[0], b[0] + centre[0])
            lo, hi = out.get(k, (math.inf, -math.inf))
            out[k] = (min(lo, *xs), max(hi, *xs))
        return out
    ra = rows(plan_a, centre_a, block_a)
    rb = rows(plan_b, centre_b, block_b)
    return [(y_range[0] + (k + 0.5) * bin_mm, ra[k][1], rb[k][0])
            for k in sorted(set(ra) & set(rb))]


def edge_ends(plan_a, centre_a, block_a, plan_b, centre_b, block_b, x_range, bin_mm=1.0):
    """Where two fills meet at a horizontal seam: [(x, a_bottom, b_top)].

    Per ``bin_mm`` band of x (design mm, plans placed by their frame
    centres): the lowest needle drop of plan A's block and the highest of
    plan B's (A is above the seam). b_top - a_bottom < 0 is overlap. With
    rows along the seam the outermost row is the edge, so this reads where
    each piece stops across the seam."""
    def drops(plan, centre, block, pick):
        out = {}
        for x, y, kind, blk in plan:
            if kind != "STITCH" or blk != block:
                continue
            X, Y = x + centre[0], y + centre[1]
            if not (x_range[0] <= X < x_range[1]):
                continue
            k = int((X - x_range[0]) // bin_mm)
            out[k] = pick(out.get(k, Y), Y)
        return out
    a = drops(plan_a, centre_a, block_a, max)
    b = drops(plan_b, centre_b, block_b, min)
    return [(x_range[0] + (k + 0.5) * bin_mm, a[k], b[k]) for k in sorted(set(a) & set(b))]
