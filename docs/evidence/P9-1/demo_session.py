"""P9-1 evidence: drive a design end to end through `mcp serve` over stdio
with the real MCP client, the way Claude Desktop would.

    python docs/evidence/P9-1/demo_session.py /tmp/mcpdemo

Writes d.svg, p.json, o.dst and sim.png in the given directory and saves the
image the server returned (MCP image content) as from_mcp.png.
"""

import base64
import os
import sys
from pathlib import Path

import anyio
from mcp import Client
from mcp.client.stdio import StdioServerParameters

SVG = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
       'width="40mm" height="40mm" viewBox="0 0 40 40"><metadata><inkstitch_svg_version>4'
       '</inkstitch_svg_version></metadata><path id="sq" d="M5,5 H35 V25 H5 Z" '
       'style="fill:#1565c0;stroke:none"/><circle id="dot" cx="20" cy="32" r="5" '
       'style="fill:#e53935"/></svg>')


async def main(d: Path) -> None:
    d.mkdir(parents=True, exist_ok=True)
    (d / "d.svg").write_text(SVG)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "cli_anything_inkstitch", "--project", str(d / "p.json"), "mcp", "serve"],
        cwd=str(d), env=dict(os.environ))
    async with Client(params) as c:
        for name, args in [
            ("document_open", {"svg": str(d / "d.svg")}),
            ("params_set", {"ids": "sq,dot", "stitch_type": "auto_fill"}),
            # Ruky's review: underlay 1.0 mm rows, 0.2 mm pull comp, 2.0 mm travel
            ("document_set_fabric", {"fabric": "standard"}),
            ("export_file", {"format": "dst", "out": str(d / "o.dst")}),
            ("preview_stitch_sim", {"dst": str(d / "o.dst"), "out": str(d / "sim.png"),
                                    "width": 800, "height": 700}),
        ]:
            r = await c.call_tool(name, args)
            print(name, "error" if r.is_error else "ok", [x.type for x in r.content])
            for x in r.content:
                if x.type == "image":
                    (d / "from_mcp.png").write_bytes(base64.b64decode(x.data))


if __name__ == "__main__":
    anyio.run(main, Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/mcpdemo"))
