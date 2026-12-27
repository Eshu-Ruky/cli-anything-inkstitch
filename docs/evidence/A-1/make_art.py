"""The picture a digitized reference design was meant to be: satins filled
between their rails, fills as they are.

    python docs/evidence/A-1/make_art.py DESIGN.svg ARTWORK.svg
"""

import sys

from lxml import etree

from cli_anything_inkstitch.embroidery.coverage import _fill_area, _satin_area
from cli_anything_inkstitch.svg.elements import _style_dict, classify, design_elements
from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d


def main(src, out):
    tree = etree.parse(src)
    root, shapes = tree.getroot(), []
    for e in design_elements(tree):
        if not e.get("d"):
            continue
        d, style = transform_d(e.get("d"), ctm_for(e)), _style_dict(e)
        fill = style.get("fill") or e.get("fill") or "none"
        if classify(e) == "satin_column":
            area, color = _satin_area(d), style.get("stroke") or e.get("stroke")
        elif fill != "none":
            area, color = _fill_area(d), fill
        else:
            print("left out (a line):", e.get("id"))
            continue
        for p in getattr(area, "geoms", [area]):
            rings = " ".join("M" + " L".join("%.3f %.3f" % xy for xy in ring.coords) + "Z"
                             for ring in [p.exterior, *p.interiors])
            shapes.append(f'<path d="{rings}" fill="{color}" fill-rule="evenodd"/>')
    size = " ".join(f'{k}="{root.get(k)}"' for k in ("width", "height", "viewBox"))
    with open(out, "w", encoding="utf-8") as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" {size}>' + "".join(shapes) + "</svg>")


main(*sys.argv[1:])
