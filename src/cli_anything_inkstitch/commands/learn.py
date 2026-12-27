"""`learn` command group: the mistakes log, proposed defaults, approval and
rollback (embroidery/learned.py)."""

from __future__ import annotations

from collections import Counter

import click

from cli_anything_inkstitch.embroidery import learned
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit

_log_option = click.option("--log", "log_path", type=click.Path(), default=None,
                           help="The mistakes log (default: the one `artwork fix` writes).")
_min_option = click.option("--min-designs", type=click.IntRange(min=1),
                           default=learned.MIN_DESIGNS, show_default=True,
                           help="Designs a fix must have worked on.")


@click.group("learn")
def learn():
    """Learn starting defaults from the mistakes the artwork check caught."""


def _line(c) -> str:
    w = c.get("width_mm")
    band = "" if not w else (f" {w[0]:g} mm and wider" if w[1] is None else f" {w[0]:g}-{w[1]:g} mm wide")
    return f"{c['param']} = {c['value']} for {c['fabric']} {c['kind']}s{band}"


@learn.command("mistakes")
@_log_option
@click.pass_context
def mistakes(ctx, log_path):
    """What went wrong so far, and how often each fix worked."""
    entries = learned.read_log(log_path)
    tried, worked = Counter(), Counter()
    for e in entries:
        for m in e.get("mistakes", []):
            key = (m.get("mistake"), ", ".join(sorted(m.get("set") or {})) or "shape or colour")
            tried[key] += 1
            worked[key] += bool(m.get("worked"))
    rows = [{"mistake": k[0], "fix": k[1], "tried": n, "worked": worked[k]}
            for k, n in tried.most_common()]
    payload = {"log": str(log_path or learned.log_path() or "off"), "designs": len(entries),
               "mistakes": rows,
               "not_fixed": sum(len(e.get("not_fixed", [])) for e in entries)}

    def human(console):
        console.print(f"{len(entries)} designs logged, {payload['not_fixed']} spots not fixed")
        for r in rows:
            console.print(f"  {r['mistake']}: {r['fix']} worked {r['worked']} of {r['tried']} times")
    emit(ctx, payload, human=human)


@learn.command("propose")
@_log_option
@_min_option
@click.pass_context
def propose(ctx, log_path, min_designs):
    """Defaults the log speaks for. Changes nothing."""
    found = learned.propose(learned.read_log(log_path), min_designs=min_designs)

    def human(console):
        for p in found:
            console.print(f"{p['n']}. {_line(p)}\n   {p['reason']}; average score "
                          f"{p['evidence']['score_before']} → {p['evidence']['score_after']}")
        console.print("approve one with: learn approve N" if found else
                      "nothing to propose yet")
    emit(ctx, {"proposals": found, "note": "a better picture can still sew out worse: "
                                           "sew a sample before approving"}, human=human)


@learn.command("approve")
@click.argument("number", type=int)
@_log_option
@_min_option
@click.option("--by", default=None, help="Who approved it (kept in the history).")
@click.pass_context
def approve(ctx, number, log_path, min_designs, by):
    """Make proposal NUMBER (from `learn propose`) a starting default.

    Writes data/learned_defaults.json; commit it by itself, so its history
    reads one change at a time. `document set-fabric` applies it from now on."""
    found = learned.propose(learned.read_log(log_path), min_designs=min_designs)
    pick = next((p for p in found if p["n"] == number), None)
    if pick is None:
        raise UserError(f"no proposal {number}: run `learn propose` ({len(found)} there now)")
    change = learned.approve(pick, by)
    emit(ctx, {"approved": change, "file": str(learned.defaults_path())},
         human=lambda c: c.print(f"{change['id']}: {_line(change)}"))


@learn.command("list")
@click.pass_context
def list_(ctx):
    """Every default learned so far, the ones rolled back included."""
    changes = learned.load()

    def human(console):
        for c in changes:
            console.print(f"{c['id']} {c['approved'][:10]} {c['status'].replace('_', ' ')}: {_line(c)}"
                          f" ({c['reason']})")
        if not changes:
            console.print("nothing learned yet")
    emit(ctx, {"changes": changes, "file": str(learned.defaults_path())}, human=human)


@learn.command("rollback")
@click.argument("change_id")
@click.option("--reason", default=None, help="Why (kept in the history).")
@click.pass_context
def rollback(ctx, change_id, reason):
    """Switch one learned default off. The others stay in force.

    Designs already made keep their settings; `document set-fabric` on them
    takes the value out again."""
    change = learned.rollback(change_id, reason)
    if change is None:
        raise UserError(f"no change {change_id!r}: see `learn list`")
    emit(ctx, {"rolled_back": change},
         human=lambda c: c.print(f"{change['id']} is off: {_line(change)}"))
