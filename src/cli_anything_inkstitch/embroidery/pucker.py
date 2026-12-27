"""Where a design is likely to pull or pucker (`validate pull-risk`).

Pull and puckering happen when thread meets fabric, so no picture of the
stitches can show them. What can be checked is whether the usual causes are
there: fabric that nothing holds (no underlay), edges with nothing added for
the pull, more thread than the fabric carries, big areas sewn in one
direction, and satin stitches long enough to draw the cloth together. This is
a list of risks, not a prediction of a sew-out: only sewing shows that.

The yardstick is the fabric's own settings, the ones `document set-fabric`
applies (fabric_presets.FABRICS, fabric.FILL_FABRICS); density limits are
those of embroidery/density.py, satin limits those of `validate lint`.
Engine defaults, where an element sets nothing (lib/elements):
fill_stitch.py FillStitch.fill_underlay (True), row_spacing (0.25 mm),
pull_compensation_px (0), fill_underlay_angle (across the fill);
satin_column.py SatinColumn.zigzag_spacing (0.4 mm), pull_compensation_px (0),
center_walk_underlay / contour_underlay / zigzag_underlay (off).
"""

from __future__ import annotations

from cli_anything_inkstitch.embroidery import fabric as fb
from cli_anything_inkstitch.embroidery import resize as rz

STRETCH = {"knit", "fleece", "towel"}
# Starting points, not measured on a sew-out: a fill about 5 x 5 cm sews
# thousands of rows that all pull one way; stretch fabric gives sooner.
BIG_FILL_MM2 = {True: 1600.0, False: 2500.0}
PULL_SLACK_MM = 0.05               # below the fabric's compensation by less is the same
CLOSE_ROWS = 0.8                   # rows under this share of the fabric's spacing are too close
SATIN_NEEDS_UNDERLAY_MM = 1.0      # a narrower column has no room for one
SATIN_UNDERLAYS = ("center_walk_underlay", "contour_underlay", "zigzag_underlay")
LEVELS = ("low", "medium", "high")


def _num(value, default: float) -> float:
    """The engine's split floats ("0.2 0.4"): the smaller side is the risk."""
    try:
        return min(float(v) for v in str(value).replace(",", " ").split())
    except (TypeError, ValueError):
        return default


def _finding(level, obj, check, message, fix=None, **data) -> dict:
    return {"level": level, "object": obj, "check": check, "message": message, "fix": fix, **data}


def _param(obj, name, value) -> str:
    return f"params set --id {obj} --{name} {value}"


def element_risks(targets, fabric: str, mm_per_uu: float) -> list[dict]:
    """targets: (element, kind, params) triples, as fabric.apply takes them."""
    from cli_anything_inkstitch.embroidery.fabric_presets import FABRICS
    from cli_anything_inkstitch.embroidery.wide_shapes import satin_advice
    from cli_anything_inkstitch.limits import SATIN_MAX_WIDTH_MM, SATIN_WIDE_WARN_MM
    from cli_anything_inkstitch.svg.attrs import engine_bool
    stretch = fabric in STRETCH
    satin, fill = FABRICS[fabric], fb.FILL_FABRICS.get(fabric, {})
    worse = "high" if stretch else "medium"
    out = []

    def pull(oid, params, want, what):
        have = _num(params.get("pull_compensation_mm"), 0.0)
        if _num(params.get("pull_compensation_percent"), 0.0) <= 0 and have < want - PULL_SLACK_MM:
            out.append(_finding("medium", oid, "pull_comp_low",
                                f"{what} has {have:g} mm of pull compensation; {fabric} fabric "
                                f"usually needs {want:g} mm, so it can sew out narrow",
                                _param(oid, "pull_compensation_mm", f"{want:g}")))

    def close(oid, name, have, want, what):
        if have < CLOSE_ROWS * want:
            out.append(_finding(worse, oid, "too_close",
                                f"{what} are {have:g} mm apart; {fabric} fabric usually takes "
                                f"{want:g} mm, and the extra thread pushes the cloth out",
                                _param(oid, name, f"{want:g}")))

    for elem, kind, params in targets:
        oid = elem.get("id")
        if kind == "satin":
            a = satin_advice(elem, mm_per_uu)
            if a is None:
                continue
            size = rz.satin_size(a)
            if size["median"] >= SATIN_NEEDS_UNDERLAY_MM and not any(
                    engine_bool(params.get(k)) for k in SATIN_UNDERLAYS):
                name = "zigzag_underlay" if size["median"] >= satin["zigzag_from_mm"] \
                    else "center_walk_underlay"
                out.append(_finding(worse, oid, "no_underlay",
                                    f"a {size['median']:g} mm satin with no underlay: nothing holds "
                                    "the fabric while it sews", _param(oid, name, "True")))
            pull(oid, params, rz.pull_comp_for(size["median"], satin["pull_comp_mm"], fabric), "the satin")
            close(oid, "zigzag_spacing_mm", _num(params.get("zigzag_spacing_mm"), 0.4),
                  satin["spacing_mm"] or 0.4, "its stitches")
            split = _num(params.get("max_stitch_length_mm"), 0.0)
            long_mm = min(size["widest"], split) if split > 0 else size["widest"]
            if long_mm > SATIN_WIDE_WARN_MM:
                out.append(_finding("high" if long_mm > SATIN_MAX_WIDTH_MM else "medium", oid,
                                    "long_satin",
                                    f"satin stitches {long_mm:g} mm long draw the fabric together and snag",
                                    _param(oid, "max_stitch_length_mm", "7")))
        elif kind == "fill":
            method = fb.fill_method(params)
            area = fb._fill_geometry(elem)
            mm2 = area.area * mm_per_uu ** 2 if area is not None else 0.0
            big = mm2 >= BIG_FILL_MM2[stretch]
            under = method not in fb.NO_UNDERLAY_METHODS and (
                params.get("fill_underlay") in (None, "") or engine_bool(params["fill_underlay"]))
            if not under and method not in fb.NO_UNDERLAY_METHODS and mm2 >= fb.SMALL_FILL_MM ** 2:
                out.append(_finding("high" if big or stretch else "medium", oid, "no_underlay",
                                    f"a {mm2 / 100:.1f} cm² fill with no underlay: nothing holds the "
                                    "fabric while it sews", _param(oid, "fill_underlay", "True")))
            if method != "tatami_fill":
                continue
            pull(oid, params, float(fill.get("pull_compensation_mm", 0)), "the fill")
            close(oid, "row_spacing_mm", _num(params.get("row_spacing_mm"), 0.25),
                  float(fill.get("row_spacing_mm", 0.25)), "its rows")
            if under and big:
                top = _num(params.get("angle"), 0.0)
                raw = str(params.get("fill_underlay_angle") or "").replace(",", " ").split()
                try:
                    angles = [float(v) for v in raw] or [top + 90]
                except ValueError:
                    angles = [top + 90]           # the engine falls back the same way
                # 0 = along the rows, 90 = square across them
                across = max(min((v - top) % 180, 180 - (v - top) % 180) for v in angles)
                if across < 30:
                    out.append(_finding("high" if stretch else "medium", oid, "one_direction",
                                        f"a {mm2 / 100:.0f} cm² fill whose underlay runs the same way as "
                                        "its rows: every stitch pulls in one direction",
                                        _param(oid, "fill_underlay_angle", '"45 -45"' if stretch
                                               else f"{(top + 90) % 180:g}")))
                else:
                    out.append(_finding("low", oid, "big_fill",
                                        f"a {mm2 / 100:.0f} cm² fill sewn in one direction: its underlay "
                                        "crosses it, but use a firm backing"))
    return out


def risks(root, blocks, uu_per_mm: float, fabric: str | None, skip=frozenset()) -> dict:
    """The whole check. blocks: the engine's plan ({"paths": [...]}, user
    units). skip: ids judged by rules of their own (3D puff columns): they sew
    dense on purpose, so a stack of stitches on them is no finding either."""
    import copy

    from lxml import etree
    from shapely.geometry import box

    from cli_anything_inkstitch.embroidery.density import density_grid, hotspots
    from cli_anything_inkstitch.plan_audit import leaf_footprints
    from cli_anything_inkstitch.svg.elements import sewn_elements
    from cli_anything_inkstitch.svg.units import mm_per_user_unit, scale_design
    known = fabric if fabric in fb.fabrics() else "standard"
    # widths read raw `d`: measure on a baked copy (as document set-fabric)
    work = etree.ElementTree(copy.deepcopy(root))
    scale_design(work, 1.0)
    targets = [(e, kind, {etree.QName(k).localname: v for k, v in e.attrib.items()
                          if k.startswith(rz.NS)}) for e, kind in sewn_elements(work.getroot())
               if e.get("id") not in skip]
    out = element_risks(targets, known, mm_per_user_unit(work.getroot()))
    pts = [q for b in blocks for p in b["paths"]
           for q in (p["points"] if isinstance(p, dict) else p)]
    grid = density_grid(pts, cell_mm=0.5, uu_per_mm=uu_per_mm)
    own = [lf["area"] for lf in leaf_footprints(root, uu_per_mm) if lf["id"] in skip] if skip else []
    for spot in hotspots(grid) if grid else []:
        spot_box = box(*(v * uu_per_mm for v in (spot["x_mm"], spot["y_mm"], spot["x_mm"] + spot["w_mm"],
                                                 spot["y_mm"] + spot["h_mm"])))
        if any(a.distance(spot_box) <= 0.5 * uu_per_mm for a in own):
            continue
        out.append(_finding("high" if spot["severity"] == "error" else "low", "design", "dense_spot",
                            f"{spot['peak_per_mm2']:g} needle holes per mm² near "
                            f"({spot['x_mm']:g}, {spot['y_mm']:g}) mm: layers stack there",
                            "tools knockout" if spot["severity"] == "error" else None,
                            at_mm=[spot["x_mm"], spot["y_mm"], spot["w_mm"], spot["h_mm"]]))
    out.sort(key=lambda f: -LEVELS.index(f["level"]))
    return {"level": out[0]["level"] if out else "low", "fabric": known,
            "fabric_known": fabric in fb.fabrics(), "findings": out,
            "counts": {lv: sum(f["level"] == lv for f in out) for lv in LEVELS}}
