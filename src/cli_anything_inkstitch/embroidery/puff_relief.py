"""The raised look of 3D puff in a rendered preview (G-1). Pure logic, no Click.

The engine's realistic render is lit flat (``lib/svg/rendering.py
render_stitch_plan(realistic=True)``: one thread filter for every stitch), so
puff over foam looks the same as a flat satin. Given a mask of the puff parts
-- a second engine render of the same plan with the puff elements white and
everything else black, so both pictures share one crop -- this adds what the
eye reads as height: a soft shadow cast down and to the right, light along the
top-left edges and shade along the bottom-right ones.

It is a picture, not a measurement: the shadow does not grow with the foam.
Ported from Digitize Studio's ``puff_relief.py``, which shades its own copy of
``preview realistic``; that is why the shading is opt-in there (``--raised``).
"""

from __future__ import annotations

import io

INSIDE, OUTSIDE = "#FFFFFF", "#000000"
SHIFT_MM = 0.9              # how far the shadow falls
HIGHLIGHT_CEILING = 0.94    # brightest a lit channel may get: pale thread keeps its colour


def puff_ids(session: dict | None) -> list[str]:
    """The elements sewn over the foam: what `tools puff` recorded in the
    project's context (columns and their end caps)."""
    puff = ((session or {}).get("context") or {}).get("puff") or {}
    return list(dict.fromkeys([*(puff.get("ids") or []), *(puff.get("caps") or [])]))


def paint_mask(svg_bytes: bytes, ids) -> tuple[bytes, list[str]]:
    """(the document with the thread of `ids` white and every other thread
    black, the ids found). Only the colours the engine sews with change, and
    only where there is one (svg/cascade.py specified, the engine's own
    resolution), so the plan keeps its shape and the render its crop."""
    from lxml import etree

    from cli_anything_inkstitch.svg.cascade import specified
    from cli_anything_inkstitch.svg.elements import design_elements
    root = etree.fromstring(svg_bytes, etree.XMLParser(huge_tree=True))
    want, found = set(ids), []
    painted = []
    for e in design_elements(etree.ElementTree(root)):
        chain = [e.get("id"), *(a.get("id") for a in e.iterancestors())]
        inside = bool(want & set(chain))
        if inside:
            found += [i for i in chain if i in want]
        props = [p for p in ("fill", "stroke")
                 if specified(e, p, "#000000" if p == "fill" else None) not in (None, "none")]
        painted.append((e, props, INSIDE if inside else OUTSIDE))
    for e, props, colour in painted:
        keep = [d for d in (e.get("style") or "").split(";")
                if d.strip() and d.split(":")[0].strip().lower() not in props]
        e.set("style", ";".join(keep + [f"{p}:{colour} !important" for p in props]))
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8"), list(dict.fromkeys(found))


def mask_from_render(png_bytes: bytes, size: tuple[int, int]):
    """Puff mask (PIL "L") from the white-on-black render, or None when it
    does not line up with the picture it is for."""
    from PIL import Image, ImageFilter
    m = Image.open(io.BytesIO(png_bytes)).convert("L")
    if m.size != tuple(size):
        return None
    # thread sheen renders white thread as streaky grey and lights black thread
    # a little: keep what is clearly white, then close the gaps between rows.
    # The black border stops the filters growing a shape off the crop's edge.
    pad = 12
    solid = Image.new("L", (m.width + 2 * pad, m.height + 2 * pad), 0)
    solid.paste(m.point(lambda v: 255 if v > 110 else 0), (pad, pad))
    solid = solid.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.MinFilter(9))
    solid = solid.filter(ImageFilter.MinFilter(3))      # back off the outline
    solid = solid.crop((pad, pad, pad + m.width, pad + m.height))
    return solid.filter(ImageFilter.GaussianBlur(1.0))


def add_relief(image, mask, px_per_mm: float, fabric: str | None = None):
    """(picture with the raised parts shaded, padding px added on each side).

    `image` is on its fabric colour (`fabric`, #RRGGBB: given for every
    finished picture), or, without `fabric`, the cap mockup's matted RGBA
    thread, where the shadow is laid down as translucent black. The engine
    crops tight to the stitches, so the picture is padded by the shadow's
    reach on every side: the design stays centred."""
    import numpy as np
    from PIL import Image, ImageColor, ImageFilter
    shift = max(3, round(SHIFT_MM * px_per_mm))
    blur = shift * 0.6
    pad = shift + int(np.ceil(3 * blur))
    rgba = fabric is None
    img = image.convert("RGBA" if rgba else "RGB")
    back = (0, 0, 0, 0) if rgba else ImageColor.getrgb(fabric)
    size = (img.width + 2 * pad, img.height + 2 * pad)
    canvas = Image.new(img.mode, size, back)
    canvas.paste(img, (pad, pad))
    mask_p = Image.new("L", size, 0)
    mask_p.paste(mask, (pad, pad))

    arr = np.asarray(canvas, dtype=np.float32) / 255.0
    a, alpha = arr[..., :3].copy(), (arr[..., 3] if rgba else None)
    m = np.asarray(mask_p, dtype=np.float32) / 255.0

    # cast shadow: the mask moved down-right and blurred, outside the raised part
    moved = Image.new("L", size, 0)
    moved.paste(mask_p, (shift, shift))
    shadow = np.asarray(moved.filter(ImageFilter.GaussianBlur(blur)), dtype=np.float32) / 255.0
    shadow = 0.6 * shadow * (1 - m)
    if rgba:
        # black of opacity `shadow` over the thread, over whatever is below
        over = shadow + alpha * (1 - shadow)
        a *= (alpha * (1 - shadow) / np.maximum(over, 1e-4))[..., None]
        alpha = over
    else:
        a *= (1 - shadow)[..., None]

    # the blurred mask rises going into the shape over its top and left edges
    # (those catch the light) and falls over the bottom and right ones
    soft = np.asarray(mask_p.filter(ImageFilter.GaussianBlur(max(1.5, 0.5 * px_per_mm))),
                      dtype=np.float32) / 255.0
    gy, gx = np.gradient(soft)
    light = np.clip((gx + gy) * (4.0 * px_per_mm / 8), -1, 1) * m
    lit, shade = np.clip(light, 0, None), np.clip(light, None, 0)
    # scale the colour (it keeps its hue), dark thread more than pale
    lum = a @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    gain = 1 + (0.45 * lit + 0.08 * m) * (1 - lum)
    brightest = a.max(axis=-1)
    limit = np.maximum(HIGHLIGHT_CEILING, brightest) / np.maximum(brightest, 1e-3)
    a *= np.minimum(gain, limit)[..., None]
    a *= (1 + 0.6 * shade)[..., None]

    out = a if alpha is None else np.dstack([a, alpha])
    out = (np.clip(out, 0, 1) * 255).round().astype(np.uint8)
    return Image.fromarray(out, img.mode), pad
