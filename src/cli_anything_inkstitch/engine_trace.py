"""Trace one engine export: the element behind every stitch (P9-2h).

This module runs INSIDE an Ink/Stitch source runtime (the `warm_worker.py`
bootstrap: Ink/Stitch v3.3.0 from source, `lib.*` importable). The frozen
binary cannot answer the question, because the engine drops the element as
soon as it has the stitches: `lib/stitch_plan/stitch_group.py StitchGroup`
holds colour, stitches, trim/stop flags and lock settings, and no element.

The one place both are in hand is `lib/extensions/base.py
InkstitchExtension.elements_to_stitch_groups`, which calls
`element.embroider(last_stitch_group, next_element)` once per element, in
stitch order. The trace wraps each element's `embroider` there and tags the
stitches it returns, then lets the engine's own export run unchanged:

* `lib/extensions/output.py Output.effect` builds the plan with
  `stitch_groups_to_stitch_plan` (metadata collapse_len_mm, min_stitch_len_mm)
  and writes the file with `lib/output.py write_embroidery_file`;
* tags survive into the plan because `lib/stitch_plan/stitch.py Stitch.__init__`
  copies the tags of a Stitch it is built from (`ColorBlock.add_stitch` builds
  every plan stitch that way, the tie-in jump included);
* lock stitches are new Stitch objects (`StitchGroup.get_lock_stitches`), so
  each traced group's `get_lock_stitches` is wrapped to tag them too;
* trim / stop / colour-change stitches are built from coordinates only
  (`ColorBlock.add_stitch(trim=True)`), so they carry no tag: they follow the
  group before them, which is where `stitch_groups_to_stitch_plan` adds them.

The machine stream is the one pystitch encodes: `lib/output.py` adds one
pattern stitch per plan stitch (`get_command`, `add_stitch_absolute`; plus a
JUMP before a STOP when there is a stop_position command), and
`pystitch/EmbEncoder.py Transcoder.transcode_main` walks those with
`self.position` while it appends the encoded stitches. Each encoded stitch is
recorded with that position, so it maps back to its plan stitch.

The tag only adds a string to `Stitch.tags`; nothing in the engine reads tags
it does not know. The parity test (tests/test_engine_trace.py) proves it: the
traced file is byte-identical to the binary's export.
"""
from __future__ import annotations

TAG = "cli_anything_element:"
LOCK_TAG = "cli_anything_lock"
TRACE_VERSION = 1


def _element_info(index: int, el) -> dict:
    node = el.node
    label = node.get("{http://www.inkscape.org/namespaces/inkscape}label")

    def safe(fn, default=None):
        try:
            return fn()
        except Exception:  # noqa: BLE001 - a param the element type lacks
            return default
    # The same reads `lib/elements/element.py EmbroideryElement.embroider` and
    # `stitch_groups_to_stitch_plan` make: trim_after |= has_command("trim") or
    # trim_after; min_jump_stitch_length / force_lock_stitches per group.
    return {
        "index": index,
        "id": node.get("id"),
        "label": label,
        "tag": node.tag.split("}")[-1] if isinstance(node.tag, str) else None,
        "type": type(el).__name__,
        "trim_after": bool(safe(lambda: el.trim_after, False)),
        "trim_command": bool(safe(lambda: el.has_command("trim"), False)),
        "stop_after": bool(safe(lambda: el.stop_after, False)),
        "stop_command": bool(safe(lambda: el.has_command("stop"), False)),
        "min_jump_stitch_length_mm": safe(lambda: el.min_jump_stitch_length),
        "force_lock_stitches": bool(safe(lambda: el.force_lock_stitches, False)),
        "groups": 0,
    }


def _tag(stitch, tag: str) -> None:
    # A stitch unpickled from the engine's stitch cache holds its tags as a
    # list (`Stitch.__getstate__` stores list(tags); there is no __setstate__),
    # so Stitch.add_tag would fail on it. Membership tests work on either.
    if not isinstance(stitch.tags, set):
        stitch.tags = set(stitch.tags)
    stitch.add_tag(tag)


def _tag_locks(group, tag: str) -> None:
    original = group.get_lock_stitches

    def get_lock_stitches(pos, disable_ties=False):
        stitches = original(pos, disable_ties)
        for s in stitches or []:
            _tag(s, tag)
            _tag(s, LOCK_TAG)
        return stitches
    group.get_lock_stitches = get_lock_stitches


def _element_index(stitch) -> int | None:
    for t in stitch.tags:
        if t.startswith(TAG):
            return int(t[len(TAG):])
    return None


def trace(svg_path: str, fmt: str = "dst", ids: list[str] | None = None) -> dict:
    """Run the engine's export of `svg_path` as `fmt` and return the trace."""
    import io
    import sys

    import lib.extensions.output as output_ext
    import lib.output as output_lib
    import pystitch
    from lib.extensions.output import Output
    from lib.svg import PIXELS_PER_MM
    from pystitch.EmbEncoder import Transcoder

    elements: list[dict] = []
    seen: dict = {}

    class Traced(Output):
        def elements_to_stitch_groups(self, els):
            for index, el in enumerate(els):
                info = _element_info(index, el)
                elements.append(info)
                original = el.embroider

                def embroider(last_stitch_group, next_element=None,
                              _original=original, _info=info):
                    groups = _original(last_stitch_group, next_element)
                    tag = f"{TAG}{_info['index']}"
                    for g in groups:
                        for s in g.stitches:
                            _tag(s, tag)
                        _tag_locks(g, tag)
                    _info["groups"] += len(groups)
                    return groups
                el.embroider = embroider
            return super().elements_to_stitch_groups(els)

    # plan: the one Output.effect builds
    real_sg2sp = output_ext.stitch_groups_to_stitch_plan

    def capture_plan(*a, **k):
        plan = real_sg2sp(*a, **k)
        seen["plan"] = plan
        seen["plan_kwargs"] = {key: k.get(key) for key in ("collapse_len", "min_stitch_len", "disable_ties")}
        return plan

    # pattern stitch -> plan stitch (lib/output.py: get_command is called once per plan
    # stitch, right before its add_stitch_absolute)
    real_get_command = output_lib.get_command
    real_add_abs = pystitch.EmbPattern.add_stitch_absolute
    pattern_src: list = []          # pattern stitch index -> plan stitch object (or None)
    current = {"stitch": None}

    def get_command(stitch):
        current["stitch"] = stitch
        return real_get_command(stitch)

    def add_stitch_absolute(self, cmd, x=0, y=0):
        if seen.get("pattern") is None:
            seen["pattern"] = self
        if self is seen["pattern"]:
            pattern_src.append(current["stitch"])
        return real_add_abs(self, cmd, x, y)

    # encoded stitch -> pattern stitch (Transcoder.transcode_main's self.position)
    real_transcode = Transcoder.transcode
    encoded_src: list = []

    class _Tracked(list):
        def __init__(self, transcoder):
            super().__init__()
            self._t = transcoder

        def append(self, item):
            super().append(item)
            encoded_src.append(getattr(self._t, "position", None))

    def transcode(self, source_pattern, destination_pattern):
        if source_pattern is destination_pattern:
            source_pattern = destination_pattern.copy()
            destination_pattern.clear()
        destination_pattern.stitches = _Tracked(self)
        seen["encoded"] = destination_pattern
        return real_transcode(self, source_pattern, destination_pattern)

    args = [f"--format={fmt}"] + [f"--id={i}" for i in (ids or [])] + [svg_path]

    class _Keep(io.BytesIO):
        def close(self):
            pass
    raw = _Keep()
    saved_stdout = sys.stdout
    saved_argv = sys.argv[:]
    output_ext.stitch_groups_to_stitch_plan = capture_plan
    output_lib.get_command = get_command
    pystitch.EmbPattern.add_stitch_absolute = add_stitch_absolute
    Transcoder.transcode = transcode
    sys.stdout = io.TextIOWrapper(raw, encoding="utf-8", write_through=True)
    try:
        ext = Traced()
        try:
            ext.run(args=args, output=io.BytesIO())
        except SystemExit:
            pass
        sys.stdout.flush()
    finally:
        sys.stdout = saved_stdout
        sys.argv = saved_argv
        output_ext.stitch_groups_to_stitch_plan = real_sg2sp
        output_lib.get_command = real_get_command
        pystitch.EmbPattern.add_stitch_absolute = real_add_abs
        Transcoder.transcode = real_transcode

    plan = seen.get("plan")
    if plan is None:
        raise RuntimeError("the engine built no stitch plan (no stitchable element?)")

    # ---- plan rows
    plan_rows = []
    index_of = {}
    last_element = None
    for block_index, block in enumerate(plan):
        color = block.color.to_hex_str() if block.color is not None else None
        for s in block:
            if s.trim:
                cmd = "TRIM"
            elif s.stop:
                cmd = "STOP"
            elif s.color_change:
                cmd = "COLOR_CHANGE"
            elif s.jump:
                cmd = "JUMP"
            else:
                cmd = "STITCH"
            element = _element_index(s)
            if cmd in ("TRIM", "STOP", "COLOR_CHANGE"):
                role = cmd.lower()
                element = last_element          # added after the group before it
            elif element is None:
                role = "unknown"
            elif cmd == "JUMP":
                role = "jump"
            elif LOCK_TAG in s.tags:
                role = "lock"
            else:
                role = "stitch"
            if cmd not in ("TRIM", "STOP", "COLOR_CHANGE") and element is not None:
                last_element = element
            index_of[id(s)] = len(plan_rows)
            plan_rows.append({
                "i": len(plan_rows), "block": block_index,
                "color": color,
                "x_mm": round(s.x / PIXELS_PER_MM, 4), "y_mm": round(s.y / PIXELS_PER_MM, 4),
                "cmd": cmd, "role": role, "element": element,
            })

    # ---- machine stream rows
    names = {}
    try:
        from pystitch.EmbFunctions import COMMAND_MASK, get_common_name_dictionary
        names = get_common_name_dictionary()
    except Exception:  # noqa: BLE001
        COMMAND_MASK = 0xFF
    machine_rows = []
    encoded = seen.get("encoded")
    if encoded is not None:
        for j, (x, y, c) in enumerate(encoded.stitches):
            pos = encoded_src[j] if j < len(encoded_src) else None
            src = pattern_src[pos] if pos is not None and pos < len(pattern_src) else None
            plan_i = index_of.get(id(src)) if src is not None else None
            machine_rows.append({
                "i": j, "x_mm": round(x / 10.0, 3), "y_mm": round(y / 10.0, 3),
                "cmd": names.get(c & COMMAND_MASK, str(c & COMMAND_MASK)),
                "plan_i": plan_i,
                "element": plan_rows[plan_i]["element"] if plan_i is not None else None,
            })

    kw = seen.get("plan_kwargs") or {}
    return {
        "trace_version": TRACE_VERSION,
        "format": fmt,
        "collapse_len_mm": float(kw["collapse_len"]) if kw.get("collapse_len") is not None else 3.0,
        "min_stitch_len_mm": kw.get("min_stitch_len"),
        "elements": elements,
        "plan": plan_rows,
        "machine": machine_rows,
        "file_bytes": len(raw.getvalue()),
        "file_hex": raw.getvalue().hex(),
    }
