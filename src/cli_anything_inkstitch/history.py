"""Undo/redo history — patch types per SPEC.md §1.3.1."""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
from datetime import datetime, timezone

from lxml import etree

from cli_anything_inkstitch.errors import ProjectError

import uuid


def _ulid() -> str:
    # uuid4 is good enough for a 50-entry ring buffer keyed only for human
    # reference; no need for a sortable-ID dependency.
    return f"h_{uuid.uuid4().hex[:26].upper()}"


HISTORY_LIMIT = 50

# The CLI command being run (cli.GroupedCLI.invoke). Entries pushed under the same one become a
# single entry, so one command is one undo however many times it saves on the way. The servers
# (artifact, mcp) start a new one for each edit they take.
_command: ContextVar[str | None] = ContextVar("history_command", default=None)


@contextlib.contextmanager
def one_command():
    token = _command.set(_ulid())
    try:
        yield
    finally:
        _command.reset(token)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---- patch construction helpers ----

def attr_diff(target_xpath: str, before: dict, after: dict) -> dict:
    return {
        "type": "attr_diff",
        "target_xpath": target_xpath,
        "before": before,
        "after": after,
    }


def subtree_replace(target_xpath: str, before_xml: str, after_xml: str) -> dict:
    return {
        "type": "subtree_replace",
        "target_xpath": target_xpath,
        "before_xml": before_xml,
        "after_xml": after_xml,
    }


def document_replace(before_xml: str, after_xml: str) -> dict:
    """Whole-document swap — for binary tools that rewrite the full SVG
    (subtree_replace can't target the root)."""
    return {
        "type": "document_replace",
        "before_xml": before_xml,
        "after_xml": after_xml,
    }


def node_insert(parent_xpath: str, index: int, after_xml: str) -> dict:
    return {
        "type": "node_insert",
        "parent_xpath": parent_xpath,
        "index": index,
        "after_xml": after_xml,
    }


def node_delete(parent_xpath: str, index: int, before_xml: str) -> dict:
    return {
        "type": "node_delete",
        "parent_xpath": parent_xpath,
        "index": index,
        "before_xml": before_xml,
    }


# Session keys whose value is ALSO written into the SVG's <metadata>, where
# the engine reads it (lib/extensions/output.py, density_map.py:41
# ``self.metadata[...]``; lib/metadata.py InkStitchMetadata): session key ->
# metadata item name. Undo, redo and checkpoint materialization must move the
# SVG's copy with the session's, or the engine keeps sewing today's value.
ENGINE_METADATA_KEYS = {
    "collapse_len_mm": "collapse_len_mm",
    "min_stitch_len_mm": "min_stitch_len_mm",
    "thread_palette": "thread-palette",
}


def apply_metadata_to_tree(tree, desired: dict) -> None:
    """Write the engine-read keys of a metadata_diff side into `tree`'s
    <metadata> (None removes the item)."""
    if tree is None:
        return
    from cli_anything_inkstitch.svg.document import set_inkstitch_metadata
    for k, v in desired.items():
        if k in ENGINE_METADATA_KEYS:
            set_inkstitch_metadata(tree, ENGINE_METADATA_KEYS[k], v)


def set_session_keys(session: dict, desired: dict, tree=None) -> None:
    """Set a metadata_diff side on the session (None means "key absent",
    matching attr_diff) and move the engine-read keys into the SVG with it
    (ENGINE_METADATA_KEYS: set-palette, set-collapse-len, set-min-stitch-len
    and set-machine record session diffs the engine reads from <metadata>)."""
    for k, v in desired.items():
        if v is None:
            session.pop(k, None)
        else:
            session[k] = v
    apply_metadata_to_tree(tree, desired)


def step(tree, patch: dict, *, reverse: bool, session: dict | None = None) -> None:
    """THE undo/redo step (M-4 B4): apply or reverse one history patch.

    A metadata_diff goes to the session (when given) and its engine-read keys
    to the tree's <metadata>; a multi holding metadata parts (an MCP batch,
    P9-1b) is stepped part by part, in reverse order when undoing; anything
    else is an SVG patch. `session undo/redo`, the editor's Cmd+Z and
    checkpoint reconstruction (session=None: the SVG side only) all step
    through here, so a set-collapse-len undone in the browser moves the
    engine's setting too."""
    ptype = patch["type"]
    if ptype == "metadata_diff":
        desired = patch.get("before" if reverse else "after") or {}
        if session is not None:
            set_session_keys(session, desired, tree)
        else:
            apply_metadata_to_tree(tree, desired)
        return
    if ptype == "multi" and has_metadata(patch):
        subs = patch["patches"]
        for sub in (reversed(subs) if reverse else subs):
            step(tree, sub, reverse=reverse, session=session)
        return
    if tree is None:
        from cli_anything_inkstitch.errors import UserError
        raise UserError(f"project has no SVG to {'undo' if reverse else 'redo'} against")
    apply_patch(tree, patch, reverse=reverse)


def metadata_diff(before: dict, after: dict) -> dict:
    return {"type": "metadata_diff", "before": before, "after": after}


def multi_patch(patches: list[dict]) -> dict:
    """Bundle several patches into ONE history entry (applied in order,
    reversed in reverse order).  Exists so bulk operations — e.g.
    `params set --ids a,b,c` styling 100 elements — undo atomically and
    occupy one slot of the ring buffer instead of flooding it (a 100-entry
    styling batch once evicted the pre-route snapshot it would have taken
    one undo to recover)."""
    return {"type": "multi", "patches": patches}


def join_patches(patches: list[dict]) -> dict:
    """One patch that does what `patches` do in order. Two whole-document swaps become one, from
    the first's before to the last's after, along with any SVG patch between them. A metadata_diff
    between them keeps them apart: it also sets the session, and its place in the order counts."""
    out: list[dict] = []
    for p in (q for p in patches for q in (p["patches"] if p["type"] == "multi" else [p])):
        if p["type"] == "document_replace":
            for i in range(len(out) - 1, -1, -1):
                if has_metadata(out[i]):
                    break
                if out[i]["type"] == "document_replace":
                    p = {**p, "before_xml": out[i]["before_xml"]}
                    del out[i:]
                    break
        out.append(p)
    return out[0] if len(out) == 1 else multi_patch(out)


def has_metadata(patch: dict) -> bool:
    """True if the patch, or any patch inside a multi, is a metadata_diff
    (applied to the project's session, not the SVG tree)."""
    if patch.get("type") == "metadata_diff":
        return True
    return any(has_metadata(p) for p in patch.get("patches", []))


def fold_new_entries(history: dict, before_ids: set, label: str) -> dict | None:
    """Replace the entries pushed since `before_ids` with ONE multi entry.

    Used by the MCP `batch` tool (P9-1b) so a batch is one undo step. The
    new entries must be the contiguous tail ending at the cursor (nothing was
    undone in between). Metadata entries may be folded: `session undo`
    walks a multi and reverses each part, metadata included. An oversize
    entry (written before M-5a) has no patch to replay, so it is not folded.
    Returns the merged entry, or None if nothing was folded."""
    entries = history.get("entries", [])
    cursor = history.get("cursor", len(entries) - 1)
    live = entries[: cursor + 1]
    new = [e for e in live if e.get("id") not in before_ids]
    if len(new) < 2 or live[-len(new):] != new:
        return None
    if any(e["patch"].get("type") == "oversize" for e in new):
        return None
    scopes = {e.get("scope", "svg") for e in new}
    merged = make_entry(command=label,
                        patch=join_patches([e["patch"] for e in new]),
                        scope=scopes.pop() if len(scopes) == 1 else "mixed")
    history["entries"] = live[: -len(new)]
    history["cursor"] = len(history["entries"]) - 1
    push(history, merged)
    return merged


# ---- entry construction + ring buffer ----

def make_entry(command: str, patch: dict, scope: str = "svg") -> dict:
    return {
        "id": _ulid(),
        "ts": _now_iso(),
        "command": command,
        "scope": scope,
        "patch": patch,
    }


def push(history: dict, entry: dict) -> None:
    """Append entry, truncating any 'redo' branch and enforcing the ring buffer. An entry of the
    same CLI command as the one before it is joined to it (one_command)."""
    cursor = history.get("cursor", -1)
    entries = history.get("entries", [])
    # drop any redo branch past cursor
    if cursor < len(entries) - 1:
        entries = entries[: cursor + 1]
    group = _command.get()
    last = entries[-1] if entries else None
    if group and last and last.get("group") == group:
        entry = {**last, "patch": join_patches([last["patch"], entry["patch"]]),
                 "scope": last["scope"] if last["scope"] == entry["scope"] else "mixed"}
        entries.pop()
    elif group:
        entry = {**entry, "group": group}
    entries.append(entry)
    # ring buffer
    if len(entries) > HISTORY_LIMIT:
        drop = len(entries) - HISTORY_LIMIT
        entries = entries[drop:]
    history["entries"] = entries
    history["cursor"] = len(entries) - 1


def can_undo(history: dict) -> bool:
    return history.get("cursor", -1) >= 0


def can_redo(history: dict) -> bool:
    return history.get("cursor", -1) < len(history.get("entries", [])) - 1


def peek_undo(history: dict) -> dict | None:
    if not can_undo(history):
        return None
    return history["entries"][history["cursor"]]


def peek_redo(history: dict) -> dict | None:
    if not can_redo(history):
        return None
    return history["entries"][history["cursor"] + 1]


# ---- patch apply / reverse against an lxml tree ----

def apply_patch(tree, patch: dict, *, reverse: bool = False) -> None:
    """Apply patch to tree. With reverse=True, undo it instead."""
    ptype = patch["type"]
    if ptype == "attr_diff":
        _apply_attr_diff(tree, patch, reverse=reverse)
    elif ptype == "subtree_replace":
        _apply_subtree_replace(tree, patch, reverse=reverse)
    elif ptype == "document_replace":
        xml = patch["before_xml"] if reverse else patch["after_xml"]
        tree._setroot(etree.fromstring(xml.encode("utf-8")
                                       if isinstance(xml, str) else xml))
    elif ptype == "node_insert":
        _apply_node_insert(tree, patch, reverse=reverse)
    elif ptype == "node_delete":
        _apply_node_delete(tree, patch, reverse=reverse)
    elif ptype == "multi":
        subs = patch["patches"]
        for sub in (reversed(subs) if reverse else subs):
            apply_patch(tree, sub, reverse=reverse)
    elif ptype == "metadata_diff":
        # metadata is on the project, not the SVG tree — caller handles
        pass
    elif ptype == "oversize":
        raise ProjectError(
            "this history entry was made by an older version, which left out a change this large "
            f"({patch.get('xml_bytes', '?')} bytes of XML); undo/redo is unavailable for it. "
            "Use `session reset` to clear history."
        )
    else:
        raise ProjectError(f"unknown patch type: {ptype}")


def _apply_attr_diff(tree, patch: dict, *, reverse: bool) -> None:
    matches = tree.getroot().xpath(patch["target_xpath"])
    if not matches:
        raise ProjectError(f"history patch target missing: {patch['target_xpath']}")
    target = matches[0]
    desired = patch["before"] if reverse else patch["after"]
    for key, value in desired.items():
        if value is None:
            if key in target.attrib:
                del target.attrib[key]
        else:
            target.set(key, value)


def _apply_subtree_replace(tree, patch: dict, *, reverse: bool) -> None:
    matches = tree.getroot().xpath(patch["target_xpath"])
    if not matches:
        raise ProjectError(f"subtree target missing: {patch['target_xpath']}")
    old = matches[0]
    parent = old.getparent()
    if parent is None:
        raise ProjectError("cannot replace root via subtree_replace")
    new_xml = patch["before_xml"] if reverse else patch["after_xml"]
    new = etree.fromstring(new_xml)
    parent.replace(old, new)


def _verify_indexed_node(parent, index: int, xml_str: str, action: str) -> None:
    """Guard index-based deletes: the node at `index` must match the recorded XML.

    Protects against deleting the wrong sibling when the tree was modified
    outside the history chain (e.g. after an external edit forced through).
    """
    expected = etree.fromstring(xml_str)
    node = parent[index]
    expected_id = expected.get("id")
    if node.tag != expected.tag or (expected_id and node.get("id") != expected_id):
        raise ProjectError(
            f"{action}: node at index {index} does not match the recorded patch "
            "(SVG structure changed since this history entry was made)"
        )


def _apply_node_insert(tree, patch: dict, *, reverse: bool) -> None:
    matches = tree.getroot().xpath(patch["parent_xpath"])
    if not matches:
        raise ProjectError(f"insert parent missing: {patch['parent_xpath']}")
    parent = matches[0]
    if reverse:
        # undo of insert == delete the inserted node at index
        if patch["index"] >= len(parent):
            raise ProjectError("insert undo: index out of range")
        _verify_indexed_node(parent, patch["index"], patch["after_xml"], "insert undo")
        del parent[patch["index"]]
    else:
        new = etree.fromstring(patch["after_xml"])
        parent.insert(patch["index"], new)


def _apply_node_delete(tree, patch: dict, *, reverse: bool) -> None:
    matches = tree.getroot().xpath(patch["parent_xpath"])
    if not matches:
        raise ProjectError(f"delete parent missing: {patch['parent_xpath']}")
    parent = matches[0]
    if reverse:
        # undo of delete == reinsert
        new = etree.fromstring(patch["before_xml"])
        parent.insert(patch["index"], new)
    else:
        if patch["index"] >= len(parent):
            raise ProjectError("delete: index out of range")
        _verify_indexed_node(parent, patch["index"], patch["before_xml"], "delete")
        del parent[patch["index"]]
