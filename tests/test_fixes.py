"""P9-2f: every check has a fix entry, and every fix is a real command line.

The check names are read out of the modules that emit findings, so a new
check without a fix entry fails here rather than shipping a finding with no
`fix`. Each command a fix can produce is resolved through the Click tree and
parsed with its real options (parsing only: nothing runs). The controls in
test_lint_p92.py run the fixes for real.
"""

from __future__ import annotations

import ast
import pathlib
import shlex

import click
import pytest

from cli_anything_inkstitch import fixes as F
from cli_anything_inkstitch.cli import root

SRC = pathlib.Path(__file__).resolve().parents[1] / "src" / "cli_anything_inkstitch"
EMITTERS = ["lint.py", "artifact/gate.py", "artifact/engine_gate.py", "cap.py",
            "embroidery/machines.py"]


def _emitted_checks() -> set[str]:
    """The 3rd argument of every `_finding(...)` / `make(...)` call, where it is
    a string or an f-string with no fields."""
    out = set()
    for rel in EMITTERS:
        tree = ast.parse((SRC / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or len(node.args) < 3:
                continue
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else getattr(fn, "attr", "")
            if name not in ("_finding", "make", "finding"):
                continue
            a = node.args[2]
            if isinstance(a, ast.Constant) and isinstance(a.value, str):
                out.add(a.value)
            elif isinstance(a, ast.JoinedStr) and all(isinstance(v, ast.Constant) for v in a.values):
                out.add("".join(v.value for v in a.values))
            elif isinstance(a, ast.JoinedStr):
                # f"{role}_handle_far" in gate.check_fill
                tail = "".join(v.value for v in a.values if isinstance(v, ast.Constant))
                out |= {f"start{tail}", f"end{tail}"}
    return out


def test_every_emitted_check_has_a_fix_entry():
    checks = _emitted_checks()
    assert len(checks) > 30                       # the scan found them at all
    missing = sorted(checks - set(F.FIXES))
    assert missing == [], f"checks with no entry in fixes.FIXES: {missing}"


# a finding of every check, with the data the builders read
SAMPLE = {
    "hoop": {"design_mm": [120, 90], "hoop_mm": [100, 100], "room_mm": 0},
    "hoop_machine": {"design_mm": [300, 300], "hoops_mm": [[100, 100], [130, 180]], "room_mm": 3},
    "cap_height": {"limit_mm": 55},
    "cap_width": {"limit_mm": 120},
    "cap_text_underlay": {"ids": ["c1", "c2"]},
    "cap_text_narrow": {"columns": [{"id": "c1", "suggest_pull_compensation_mm": 0.35}]},
    "jump_untrimmed": {"after": "left"},
    "machine_hoop": {"largest_hoop_mm": [130.0, 180.0]},
    "travel_in_sight": {"after": "A"},
}


def _resolve(args: list[str]):
    cmd: click.Command = root
    names = []
    while isinstance(cmd, click.Group) and args and not args[0].startswith("-"):
        names.append(args[0])
        cmd = cmd.commands[args.pop(0)]
    return " ".join(names), cmd, args


@pytest.mark.parametrize("check", sorted(F.FIXES))
def test_every_fix_is_a_real_command_line(check, tmp_path):
    proj = str(tmp_path / "p.json")
    finding = {"severity": "warning", "object": "elem1", "check": check, "message": "",
               **SAMPLE.get(check, {})}
    got = F.fix_for(finding, F._Ctx(proj, None, None, None))
    assert set(got) == {"fix", "by_hand", "fix_note"} and got["fix_note"]
    assert (got["fix"] is None) == got["by_hand"]
    if got["fix"] is None:
        return
    for part in got["fix"].split(" && "):
        args = shlex.split(part)
        assert args.pop(0) == "cli-anything-inkstitch"
        name, cmd, rest = _resolve(args)
        assert not isinstance(cmd, click.Group), part
        if name != "doctor":                      # doctor checks the install, no project
            assert "--project" in rest and proj in rest
        # parse with the command's real options; params set takes --<param>
        # pairs as extra args, which its own parser checks at run time
        cmd.make_context(name, list(rest))


def test_travel_fix_without_a_neighbour_drops_the_run():
    f = {"object": "branch_travel_1", "check": "travel_in_sight"}
    got = F.fix_for(f, F._Ctx("p.json", None, None, None))
    assert "element delete" in got["fix"] and "branch_travel_1" in got["fix"]


def test_unknown_check_is_by_hand():
    got = F.fix_for({"check": "no_such_check"}, F._Ctx(None, None, None, None))
    assert got == {"fix": None, "by_hand": True,
                   "fix_note": "no fix known for this check; see the message"}
