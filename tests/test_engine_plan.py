"""engine_plan: the one stitch-plan reader (M-4 B3). With visual commands on,
the engine puts a trim/stop command group (a connector path plus a symbol
<use>) beside the stitch paths in the colour block (lib/svg/rendering.py
color_block_to_paths -> lib/commands.py add_commands); every path used to be
counted as stitches."""
from __future__ import annotations

from lxml import etree

from cli_anything_inkstitch.engine_plan import parse_plan_stats, plan_blocks

PLAN = """<svg xmlns="http://www.w3.org/2000/svg"
  xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
  xmlns:xlink="http://www.w3.org/1999/xlink">
  <g id="__inkstitch_stitch_plan__" transform="translate(60, 0)">
    <g id="__color_block_0__">
      <path id="object1" style="stroke: #f07094; fill: none;" d="M10 20 20 20 30 20"/>
      <path id="object2" style="stroke: #f07094; fill: none;" d="M40 20 50 20"/>
      {commands}
    </g>
  </g>
</svg>"""

COMMANDS = """<g id="command_group1">
        <path id="command_connector1" d="M 50,20 55,25"
              inkscape:connection-start="#command_use1" inkscape:connection-end="#object2"/>
        <use id="command_use1" xlink:href="#inkstitch_trim" x="55" y="25"/>
      </g>"""


def _root(commands=""):
    return etree.fromstring(PLAN.format(commands=commands).encode())


def test_visual_commands_add_no_stitches():
    plain = parse_plan_stats(_root(), 800)
    marked = parse_plan_stats(_root(COMMANDS), 800)
    assert plain["stitch_count"] == 5          # control: 3 + 2 needle drops
    assert marked == plain


def test_editor_plan_ignores_the_connector_too():
    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
    data = PLAN.format(commands=COMMANDS).encode()
    out = extract_stitch_blocks(data)
    assert out["total_stitches"] == 5
    assert len(out["blocks"][0]["paths"]) == 2
    assert plan_blocks(_root(COMMANDS))[0]["color"] == "#f07094"
