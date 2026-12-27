"""Plant known faults in good designs and score each one (`artwork check`).

    python docs/evidence/A-1/calibrate.py DESIGN.json=ARTWORK.svg ... > table.md

Each design is planned once by the engine; the faults are then made in the
planned thread, so the whole table takes seconds. A fault is either one a
person would send back (must score under 8) or a difference every good design
has (must score 8 or more). Exit code 1 when any lands on the wrong side.
"""

import copy
import math
import random
import sys
from pathlib import Path

import numpy as np
from lxml import etree
from scipy.ndimage import distance_transform_edt, label

from cli_anything_inkstitch.embroidery import artwork_check as ac
from cli_anything_inkstitch.project import ProjectFile


def every_point(blocks, f):
    return [{**b, "paths": [[f(x, y) for x, y in p] for p in b["paths"]]} for b in blocks]


def shapes_of(result):
    """[(mm², test(x, y))] of the artwork's separate shapes, largest first."""
    im = result.images
    lab, n = label(im["want"], structure=np.ones((3, 3)))
    x0, y0 = im["origin"]
    res = im["res"]
    far, near = distance_transform_edt(lab == 0, return_indices=True)
    grown = np.where(far <= 0.9 / res, lab[near[0], near[1]], 0)       # its thread overlaps the edge
    sizes = np.bincount(lab.ravel()) * res * res

    def inside(i):
        def test(x, y):
            c, r = int((x - x0) / res), int((y - y0) / res)
            return 0 <= r < lab.shape[0] and 0 <= c < lab.shape[1] and grown[r, c] == i
        return test
    return sorted(((sizes[i], inside(i)) for i in range(1, n + 1)), key=lambda s: -s[0])


def without(blocks, test):
    out = []
    for b in blocks:
        paths = []
        for p in b["paths"]:
            run = []
            for q in p:
                if test(*q):
                    if len(run) > 1:
                        paths.append(run)
                    run = []
                else:
                    run.append(q)
            if len(run) > 1:
                paths.append(run)
        out.append({**b, "paths": paths})
    return out


def moved(blocks, test, dx, dy):
    return every_point(blocks, lambda x, y: (x + dx, y + dy) if test(x, y) else (x, y))


def faults(blocks, result):
    """(name, must pass, blocks)"""
    pts = [q for b in blocks for p in b["paths"] for q in p]
    x0, x1 = min(q[0] for q in pts), max(q[0] for q in pts)
    y0, y1 = min(q[1] for q in pts), max(q[1] for q in pts)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    shapes = shapes_of(result)
    rng = random.Random(1)
    yield "as made", True, blocks
    yield "needle wobble of 0.1 mm", True, every_point(
        blocks, lambda x, y: (x + rng.uniform(-.1, .1), y + rng.uniform(-.1, .1)))
    yield "all of it 0.3 mm off the page", True, every_point(blocks, lambda x, y: (x + .3, y))
    slightly = copy.deepcopy(blocks)
    slightly[0]["color"] = "#%02x%02x%02x" % tuple(
        min(255, int(slightly[0]["color"][i:i + 2], 16) + 12) for i in (1, 3, 5))
    yield "a slightly lighter thread", True, slightly
    if len(shapes) > 1:
        yield "a shape missing (median size)", False, without(blocks, shapes[len(shapes) // 2][1])
        yield "the smallest shape missing", False, without(blocks, shapes[-1][1])
        yield "a shape 2 mm out of place", False, moved(blocks, shapes[len(shapes) // 2][1], 0, 2)
    stray = copy.deepcopy(blocks)
    stray[0]["paths"].append([(x0, y0), (x0 + (x1 - x0) * .6, y1 + 2)])
    yield "a loose thread across it", False, stray
    wrong = copy.deepcopy(blocks)
    wrong[0]["color"] = "#00c8c8" if wrong[0]["color"] != "#00c8c8" else "#c80000"
    yield "one colour wrong", False, wrong
    yield "stretched 10% one way", False, every_point(blocks, lambda x, y: (cx + (x - cx) * 1.1, y))
    yield "mirrored", False, every_point(blocks, lambda x, y: (2 * cx - x, y))
    yield "turned by 5 degrees", False, every_point(blocks, lambda x, y: (
        cx + (x - cx) * math.cos(.0873) - (y - cy) * math.sin(.0873),
        cy + (x - cx) * math.sin(.0873) + (y - cy) * math.cos(.0873)))
    inner = [q for q in pts if shapes[0][1](*q)]            # of the biggest shape
    mx = (min(q[0] for q in inner) + max(q[0] for q in inner)) / 2
    yield "a 3 mm band left unsewn", False, without(blocks, lambda x, y: abs(x - mx) < 1.5)
    # no right answer: they show what the pass mark lets through
    yield "a 1.2 mm band left unsewn", None, without(blocks, lambda x, y: abs(x - mx) < .6)
    yield "stretched 3% one way", None, every_point(blocks, lambda x, y: (cx + (x - cx) * 1.03, y))
    yield "one shape 1 mm out of place", None, moved(blocks, shapes[len(shapes) // 2][1], 0, 1)
    yield "a loose thread of 6 mm", None, [{**blocks[0], "paths": blocks[0]["paths"] + [
        [(x0, y0), (x0 - 4.2, y0 - 4.2)]]}] + blocks[1:]


WANTED = {True: "pass", False: "fail", None: "either"}
TURNS = {"mirrored": 0, "turned by 5 degrees": 5}


def same_picture(result, name) -> bool:
    """A round patch turned is the same patch: judged on the artwork alone."""
    from PIL import Image, ImageOps
    im = result.images
    ys, xs = np.nonzero(im["want"])
    a = Image.fromarray(np.where(im["want"][..., None], im["rgb"], 255).astype(np.uint8)).crop(
        (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    b = a.rotate(5, fillcolor=(255, 255, 255)) if TURNS[name] else ImageOps.mirror(a)
    off = np.abs(np.asarray(a).astype(int) - np.asarray(b)).max(axis=-1) > 60
    return off.mean() < 0.02


def main(pairs):
    names, table, bad = [], {}, 0
    for pair in pairs:
        project, art_path = pair.split("=", 1)
        root = etree.parse(ProjectFile.load(project).svg_path).getroot()
        art = ac.load_art(art_path)
        page = ac.page_origin(art, root)
        blocks = ac.project_blocks(project, root)
        first = ac.compare(art, blocks, page_origin_mm=page)
        names.append(Path(project).stem)
        for name, ok, made in faults(blocks, first):
            got = ac.compare(art, made, page_origin_mm=page)
            score = got.payload["score"]
            if name in TURNS and same_picture(first, name):
                table.setdefault((name, ok), {})[names[-1]] = "same picture"
                continue
            wrong = ok is not None and (score >= ac.PASS_SCORE) != ok
            bad += wrong
            table.setdefault((name, ok), {})[names[-1]] = f"**{score}**" if wrong else f"{score}"
    print("| planted | should | " + " | ".join(names) + " |\n|" + "---|" * (len(names) + 2))
    for (name, ok), row in table.items():
        print(f"| {name} | {WANTED[ok]} | " + " | ".join(row.get(n, "") for n in names) + " |")
    print(f"\n{bad} on the wrong side of {ac.PASS_SCORE:g} (bold)")
    return bad > 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
