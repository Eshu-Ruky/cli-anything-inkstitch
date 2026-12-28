"""Realistic preview and cap-front mockup (P7-7). Pure logic, no Click.

Two pieces:

* **The engine's realistic render on a chosen fabric colour.** Ink/Stitch's
  `png_realistic` extension (`lib/extensions/png_realistic.py PngRealistic`)
  renders the stitch plan with the realistic thread filter
  (`lib/svg/rendering.py render_stitch_plan(realistic=True)`), applies the
  document's thread palette (`ThreadCatalog().match_and_apply_palette`) and
  writes a PNG to stdout (`png_simple.py write_png_output`). The background
  is the document's page colour: `png_simple.py generate_png` passes
  `export-background: get_pagecolor(svg.namedview)`, and
  `lib/utils/svg_data.py get_pagecolor` reads `pagecolor` off
  `sodipodi:namedview` (default white). So the fabric colour goes in as
  `pagecolor` on a temporary copy of the document; nothing of ours paints it.
  The export is cropped to the plan layer (`export-id-only`), so the image
  covers the design's bounding box at the requested DPI.

* **A cap-front mockup.** The engine has no notion of caps. We take the
  engine's render, recover its alpha by rendering on black and on white
  (difference matting: a pixel of coverage a over background B reads
  a*C + (1-a)*B, so a = 1 - (white - black)), then wrap it onto a simple
  cap model: a surface of revolution (a 6-panel crown) seen from slightly
  above. Design distances are kept as arc length along the crown, which is
  how a cap frame sews them (the frame turns the cap under the needle). The
  proportions below are drawing proportions for a picture, not sewing
  limits; the sewable box comes from `cap.py limits`.
"""

from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
SODIPODI_NS = "http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"
_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")


class MockupError(ValueError):
    pass


def norm_color(value: str) -> str:
    """'#RRGGBB' from '#rrggbb' or 'rrggbb'. Inkscape takes more (names, rgb()),
    but the mockup needs the numbers, so one spelling is accepted."""
    m = _HEX_RE.match((value or "").strip())
    if not m:
        raise MockupError(f"colour must be #RRGGBB, got {value!r}")
    return "#" + m.group(1).upper()


def hex_rgb(value: str) -> tuple[int, int, int]:
    h = norm_color(value)[1:]
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def set_pagecolor(svg_bytes: bytes, color: str) -> bytes:
    """Return the document with sodipodi:namedview/@pagecolor = color.

    Engine reader: lib/utils/svg_data.py get_pagecolor(svg.namedview), used by
    lib/extensions/png_simple.py generate_png as Inkscape's export-background,
    which png_realistic's write_png_output calls."""
    from lxml import etree
    root = etree.fromstring(svg_bytes, etree.XMLParser(huge_tree=True))
    nv = root.find(f"{{{SODIPODI_NS}}}namedview")
    if nv is None:
        nv = etree.Element(f"{{{SODIPODI_NS}}}namedview", nsmap={"sodipodi": SODIPODI_NS})
        nv.set("id", "namedview_preview")
        root.insert(0, nv)
    nv.set("pagecolor", norm_color(color))
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8")


def check_png(stdout: bytes | None, stderr: str) -> bytes:
    """The engine exits 0 when it renders nothing (no stitchable elements, or
    Inkscape missing for the export step); judge it by its output."""
    if not stdout or not stdout.startswith(PNG_MAGIC):
        detail = (stderr or "").strip().splitlines()
        hint = detail[-1] if detail else "no output"
        raise MockupError(
            "the engine produced no realistic render (" + hint + "). It needs "
            "stitchable elements and Inkscape on PATH for the PNG export.")
    return stdout


def matte(on_black: bytes, on_white: bytes):
    """RGBA image from two renders of the same plan on black and on white.

    Per pixel a = 1 - (W - K)/255 (mean over channels), colour = K / a."""
    import numpy as np
    from PIL import Image
    k = np.asarray(Image.open(io.BytesIO(on_black)).convert("RGB"), dtype=np.float32)
    w = np.asarray(Image.open(io.BytesIO(on_white)).convert("RGB"), dtype=np.float32)
    if k.shape != w.shape:
        raise MockupError(f"the two renders differ in size: {k.shape} vs {w.shape}")
    a = 1.0 - (w - k).mean(axis=2) / 255.0
    a = np.clip(a, 0.0, 1.0)
    rgb = np.where(a[..., None] > 1e-3, k / np.maximum(a[..., None], 1e-3), 0.0)
    rgba = np.dstack([np.clip(rgb, 0, 255), a * 255.0]).round().astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


# ---------------------------------------------------------------- cap model

@dataclass(frozen=True)
class CapModel:
    """A crown as a surface of revolution about the vertical axis, mm.

    radius_mm: horizontal radius of the crown at the bill seam. A 58 cm head
      circumference (a common fitted size, 7 1/4) gives 580 / 2pi = 92 mm.
    height_mm: bill seam to the top button.
    straight_mm: height of the near-vertical front before the crown rounds
      over to the button (a structured buckram front stays upright longer).
    bill_depth_mm: how far the bill sticks out at the centre.
    """
    style: str
    radius_mm: float
    height_mm: float
    straight_mm: float
    bill_depth_mm: float
    bill_droop_mm: float      # how far the bill's ends bend down
    has_bill: bool = True
    mesh_back: bool = False
    panels: int = 6
    shoulder: float = 2.2     # superellipse exponent of the crown's shoulder

    def r_at(self, h):
        """Horizontal radius at height h (numpy-friendly)."""
        import numpy as np
        h = np.asarray(h, dtype=np.float64)
        top = self.height_mm - self.straight_mm
        u = np.clip((h - self.straight_mm) / top, 0.0, 1.0)
        # upright front, then a superellipse shoulder up to the button
        return self.radius_mm * np.power(np.clip(1.0 - u ** self.shoulder, 0.0, 1.0),
                                         1 / self.shoulder)


# Drawing proportions (picture only; tune freely). Crown heights follow the
# usual profile names: high/structured ~4 in, low-profile unstructured ~3.5 in.
CAP_MODELS = {
    "structured": CapModel("structured", 92.0, 105.0, 36.0, 74.0, 26.0),
    "trucker": CapModel("trucker", 92.0, 110.0, 42.0, 74.0, 26.0, mesh_back=True, shoulder=2.6),
    "unstructured": CapModel("unstructured", 92.0, 92.0, 22.0, 70.0, 30.0, shoulder=1.9),
    # beanie: knit cylinder; the design sits on the folded cuff
    "beanie": CapModel("beanie", 86.0, 175.0, 95.0, 0.0, 0.0, has_bill=False, panels=0,
                       shoulder=1.8),
}
BEANIE_CUFF_MM = 70.0
DEFAULT_BILL_GAP_MM = 12.7     # 1/2 in, the top of BERNINA's 3/8-1/2 in range (cap.py)
DEFAULT_ELEVATION_DEG = 12.0
SUPERSAMPLE = 2


class CapProjection:
    """Orthographic view from slightly above: screen_up = Y cos e - Z sin e."""

    def __init__(self, model: CapModel, elevation_deg: float = DEFAULT_ELEVATION_DEG):
        import numpy as np
        self.m = model
        self.e = math.radians(elevation_deg)
        # meridian arc length t(h) along the front (a = 0) profile
        hs = np.linspace(0.0, model.height_mm, 4001)
        rs = model.r_at(hs)
        seg = np.hypot(np.diff(hs), np.diff(rs))
        self.hs = hs
        self.ts = np.concatenate([[0.0], np.cumsum(seg)])

    def t_of_h(self, h):
        import numpy as np
        return np.interp(h, self.hs, self.ts)

    def h_of_t(self, t):
        import numpy as np
        return np.interp(t, self.ts, self.hs)

    def forward(self, s, t):
        """Surface coords (s = arc length across, t = arc length up the front,
        both mm) -> screen (x right, y up), mm."""
        import numpy as np
        h = self.h_of_t(np.asarray(t, dtype=np.float64))
        r = self.m.r_at(h)
        a = np.asarray(s, dtype=np.float64) / np.maximum(r, 1e-6)
        x = r * np.sin(a)
        z = r * np.cos(a)
        return x, h * math.cos(self.e) - z * math.sin(self.e)

    def inverse(self, x, y):
        """Screen (mm) -> (s, t, h, a, on_surface) for the front of the crown.

        Solves y = h cos e - sin e * sqrt(r(h)^2 - x^2) for h by bisection
        (monotone in h on the visible front for small e)."""
        import numpy as np
        x = np.asarray(x, dtype=np.float64)
        y = np.asarray(y, dtype=np.float64)
        ce, se = math.cos(self.e), math.sin(self.e)

        def f(h):
            r = self.m.r_at(h)
            z = np.sqrt(np.clip(r * r - x * x, 0.0, None))
            return h * ce - z * se - y

        lo = np.zeros_like(x)
        hi = np.full_like(x, self.m.height_mm)
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            below = f(mid) < 0
            lo = np.where(below, mid, lo)
            hi = np.where(below, hi, mid)
        h = 0.5 * (lo + hi)
        r = self.m.r_at(h)
        on = (np.abs(x) <= r) & (np.abs(f(h)) < 0.05) & (r > 1e-3)
        a = np.arcsin(np.clip(x / np.maximum(r, 1e-6), -1, 1))
        return r * a, self.t_of_h(h), h, a, on

    def normal(self, h, a):
        """Unit outward normal at (h, a)."""
        import numpy as np
        dh = 0.05
        drdh = (self.m.r_at(h + dh) - self.m.r_at(np.maximum(h - dh, 0))) / (
            dh + np.minimum(h, dh))
        nx, ny, nz = np.sin(a), -drdh, np.cos(a)
        n = np.sqrt(nx * nx + ny * ny + nz * nz)
        return nx / n, ny / n, nz / n


def _shade(proj: CapProjection, h, a):
    """Lambert from upper left front, normalised to 1 at the front centre."""
    import numpy as np
    L = np.array([-0.35, 0.55, 0.76])
    L = L / np.linalg.norm(L)
    nx, ny, nz = proj.normal(h, a)
    d = np.clip(nx * L[0] + ny * L[1] + nz * L[2], 0.0, 1.0)
    ref = float(L[2])
    return 0.42 + 0.58 * d / max(ref, 1e-6)


def _bilinear(img, u, v):
    """Sample an HxWxC float array at fractional pixel coords; outside -> 0."""
    import numpy as np
    hgt, wid = img.shape[:2]
    inside = (u >= 0) & (v >= 0) & (u <= wid - 1) & (v <= hgt - 1)
    u = np.clip(u, 0, wid - 1.001)
    v = np.clip(v, 0, hgt - 1.001)
    u0 = np.floor(u).astype(int)
    v0 = np.floor(v).astype(int)
    fu = (u - u0)[..., None]
    fv = (v - v0)[..., None]
    out = (img[v0, u0] * (1 - fu) * (1 - fv) + img[v0, u0 + 1] * fu * (1 - fv)
           + img[v0 + 1, u0] * (1 - fu) * fv + img[v0 + 1, u0 + 1] * fu * fv)
    return out * inside[..., None]


def render_cap_mockup(design, design_dpi: float, *, style: str = "structured",
                      cap_color: str = "#D8D2C4", bill_gap_mm: float | None = None,
                      px_per_mm: float = 4.0, elevation_deg: float = DEFAULT_ELEVATION_DEG,
                      limit_box_mm: tuple[float, float] | None = None, pad_px: int = 0,
                      background: str = "#F4F4F2"):
    """Compose the cap mockup. `design` is an RGBA PIL image rendered at
    `design_dpi`; its bottom edge sits `bill_gap_mm` above the bill seam
    (beanie: centred on the cuff), centred on the front seam. `pad_px` of
    margin round the design (room for a cast shadow) is not part of its size.

    Returns (PIL RGB image, info dict)."""
    import numpy as np
    from PIL import Image, ImageDraw

    if style not in CAP_MODELS:
        raise MockupError(f"cap style must be one of {', '.join(CAP_MODELS)}, got {style!r}")
    model = CAP_MODELS[style]
    proj = CapProjection(model, elevation_deg)
    cap_rgb = np.array(hex_rgb(cap_color), dtype=np.float64)

    d = np.asarray(design.convert("RGBA"), dtype=np.float64) / 255.0
    dh_px, dw_px = d.shape[:2]
    mm_per_dpx = 25.4 / design_dpi
    dw_mm, dh_mm = (dw_px - 2 * pad_px) * mm_per_dpx, (dh_px - 2 * pad_px) * mm_per_dpx
    if model.has_bill:
        gap = DEFAULT_BILL_GAP_MM if bill_gap_mm is None else float(bill_gap_mm)
    else:
        gap = max(0.0, (BEANIE_CUFF_MM - dh_mm) / 2)

    # canvas: crown width plus the bill below, a margin all round
    pm = px_per_mm * SUPERSAMPLE      # work at 2x, downsample at the end (texture moire, edges)
    margin = 14.0
    half_w = model.radius_mm + (0.5 * model.bill_depth_mm if model.has_bill else 0.0)
    y_top = model.height_mm * math.cos(proj.e) + 4
    y_bot = -(model.radius_mm + model.bill_depth_mm) * math.sin(proj.e) - model.bill_droop_mm - 4
    W = int(round((2 * half_w + 2 * margin) * px_per_mm)) * SUPERSAMPLE
    H = int(round((y_top - y_bot + 2 * margin) * px_per_mm)) * SUPERSAMPLE
    xs = (np.arange(W) + 0.5) / pm - (half_w + margin)
    ys = (y_top + margin) - (np.arange(H) + 0.5) / pm
    X, Y = np.meshgrid(xs, ys)

    bg = np.array(hex_rgb(background), dtype=np.float64)
    out = np.ones((H, W, 3)) * bg

    # soft ground shadow
    sh = np.exp(-(((X / (model.radius_mm * 1.05)) ** 2)
                  + ((Y - y_bot + 2) / 6.0) ** 2))
    out *= (1 - 0.18 * sh)[..., None]

    s, t, h, a, on = proj.inverse(X, Y)
    shade = _shade(proj, h, a)

    # fabric: twill on crowns, ribs on a beanie; follows the surface (s, t)
    if style == "beanie":
        tex = 1 + 0.07 * np.sin(2 * np.pi * s / 2.2) ** 2 * -1
        tex *= np.where(t < BEANIE_CUFF_MM, 1.0, 0.97)
    else:
        tex = 1 + 0.025 * np.sin(2 * np.pi * (s + t) / 1.4)
    crown = cap_rgb * (shade * tex)[..., None]

    # panel seams with topstitching either side
    seam_dark = np.zeros_like(s)
    if model.panels:
        for k in range(-(model.panels // 2), model.panels // 2 + 1):
            sa = k * 2 * np.pi / model.panels
            dist = np.abs(a - sa) * model.r_at(h)
            seam_dark = np.maximum(seam_dark, np.exp(-(dist / 0.35) ** 2) * 0.45)
            for off in (-1.6, 1.6):
                dd = np.abs(dist - abs(off))
                dash = (np.sin(2 * np.pi * t / 2.6) > -0.2)
                seam_dark = np.maximum(seam_dark, np.exp(-(dd / 0.22) ** 2) * 0.22 * dash)
        if model.mesh_back:
            # trucker: foam front panels (|a| < one panel either side of the
            # centre seam), mesh on the side and back panels
            back = np.abs(a) > 2 * np.pi / model.panels + 1e-9
            mesh = (np.sin(2 * np.pi * s / 2.0) * np.sin(2 * np.pi * t / 2.0)) > 0.55
            crown = np.where((back & mesh)[..., None], crown * 0.55, crown)
    if style == "beanie":
        fold = np.exp(-((t - BEANIE_CUFF_MM) / 0.8) ** 2) * 0.35
        seam_dark = np.maximum(seam_dark, fold)
    crown *= (1 - seam_dark)[..., None]

    # the design, sampled by arc length
    u = (s + dw_mm / 2) / mm_per_dpx + pad_px
    v = (dh_mm - (t - gap)) / mm_per_dpx + pad_px
    smp = _bilinear(d, u - 0.5, v - 0.5)
    alpha = smp[..., 3:4] * on[..., None]
    rgb = smp[..., :3] * 255.0 / np.maximum(smp[..., 3:4], 1e-3)
    thread = np.clip(rgb, 0, 255) * shade[..., None]
    crown = crown * (1 - alpha) + thread * alpha

    out = np.where(on[..., None], crown, out)

    def to_px(px, py):
        return ((px + half_w + margin) * pm, (y_top + margin - py) * pm)

    if model.has_bill:
        # bill: a brim in the seam plane, pre-curved (ends bent down). Drawn
        # over the crown: seen from above it lies in front of the crown's base.
        span = math.radians(80)
        lip = 10.0      # the bill reaches a little past the crown at the sides

        def bill_edge(ang, inset):
            depth = (model.bill_depth_mm - lip) * math.cos(ang / span * math.pi / 2) ** 0.55 + lip
            rr = model.radius_mm + max(depth - inset, 0.0)
            bx, bz = rr * math.sin(ang), rr * math.cos(ang)
            # pre-curved bill: the sides fall away as they reach out
            by = -model.bill_droop_mm * (bx / (model.radius_mm + lip)) ** 2 * (
                (rr - model.radius_mm) / model.bill_depth_mm) ** 0.5
            return bx, by * math.cos(proj.e) - bz * math.sin(proj.e)

        pts = []
        for i in range(81):
            ang = -span + 2 * span * i / 80
            x, y = proj.forward(model.radius_mm * ang, 0.0)
            pts.append((float(x), float(y)))
        for i in range(80, -1, -1):
            pts.append(bill_edge(-span + 2 * span * i / 80, 0.0))
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).polygon([to_px(*p) for p in pts], fill=255)
        m = np.asarray(mask, dtype=np.float64)[..., None] / 255.0
        # top of the bill: lit at the centre, falling off where it bends down
        bshade = 0.86 - 0.30 * np.clip(np.abs(X) / (model.radius_mm + 20), 0, 1) ** 2
        # the crown shades the bill just in front of the seam
        y_seam = -np.sqrt(np.clip(model.radius_mm ** 2 - X ** 2, 0, None)) * math.sin(proj.e)
        bshade = bshade * (1 - 0.35 * np.exp(-np.clip(y_seam - Y, 0, None) / 3.5))
        btex = 1 + 0.02 * np.sin(2 * np.pi * (X - Y) / 1.4)
        bill = cap_rgb * (bshade * btex)[..., None]
        out = out * (1 - m) + bill * m
        # stitched rows on the bill, following its front edge
        img = Image.fromarray(np.clip(out, 0, 255).round().astype(np.uint8), "RGB")
        draw = ImageDraw.Draw(img)
        edge = tuple(int(c) for c in np.clip(cap_rgb * 0.55, 0, 255))
        draw.line([to_px(*p) for p in pts[81:]], fill=edge, width=max(1, int(pm * 0.6)))
        draw.line([to_px(*p) for p in pts[:81]], fill=edge, width=max(1, int(pm * 0.5)))
        for row in (4.0, 8.0):
            rp = [to_px(*bill_edge(-span + 2 * span * i / 80, row)) for i in range(4, 77)]
            for j in range(0, len(rp) - 1, 2):
                draw.line([rp[j], rp[j + 1]], fill=edge, width=max(1, int(pm * 0.25)))
        # button on top of the crown
        bxp, byp = to_px(0.0, model.height_mm * math.cos(proj.e)
                         - float(model.r_at(model.height_mm)) * math.sin(proj.e))
        rb = 4.5 * pm
        btn = tuple(int(c) for c in np.clip(cap_rgb * 0.78, 0, 255))
        draw.ellipse([bxp - rb, byp - rb * 0.5, bxp + rb, byp + rb * 0.5], fill=btn)
    else:
        img = Image.fromarray(np.clip(out, 0, 255).round().astype(np.uint8), "RGB")
        draw = ImageDraw.Draw(img)

    info = {"design_mm": [round(dw_mm, 1), round(dh_mm, 1)],
            "bottom_above_seam_mm": round(gap, 1),
            "cap_model": {"style": style, "crown_radius_mm": model.radius_mm,
                          "crown_height_mm": model.height_mm},
            "elevation_deg": elevation_deg, "px_per_mm": px_per_mm,
            "size_px": [W // SUPERSAMPLE, H // SUPERSAMPLE]}

    if limit_box_mm:
        lw, lh = limit_box_mm
        b0 = gap if model.has_bill else max(0.0, (BEANIE_CUFF_MM - lh) / 2)
        n = 160
        ring = ([(-lw / 2 + lw * i / n, b0) for i in range(n + 1)]
                + [(lw / 2, b0 + lh * i / n) for i in range(n + 1)]
                + [(lw / 2 - lw * i / n, b0 + lh) for i in range(n + 1)]
                + [(-lw / 2, b0 + lh - lh * i / n) for i in range(n + 1)])
        pts = [to_px(*map(float, proj.forward(ss_, tt))) for ss_, tt in ring]
        for i in range(0, len(pts) - 1, 2):
            draw.line([pts[i], pts[i + 1]], fill=(214, 40, 40), width=max(1, int(pm * 0.35)))
        info["limit_box_mm"] = [lw, lh]
    img = img.resize((W // SUPERSAMPLE, H // SUPERSAMPLE), Image.LANCZOS)
    return img, info
