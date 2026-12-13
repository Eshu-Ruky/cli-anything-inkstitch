from click.testing import CliRunner
from cli_anything_inkstitch.cli import root
import json
NS='xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4='<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
def col(i,d,c="#1565c0"): return f'<path id="{i}" d="{d}" fill="none" stroke="{c}" stroke-width="0.3" inkstitch:satin_column="True"/>'
body=('<rect id="bg" x="4" y="4" width="72" height="52" fill="#e0e0e0"/>'
      '<path id="border" d="M6,6 H74 V54 H6 Z" fill="none" stroke="#333" stroke-width="0.3"/>'
      + col("arc","M12,44 C12,20 48,20 48,44 M17,44 C17,26 43,26 43,44")
      + col("bar","M52,14 L70,14 M52,19 L70,19")
      + col("stem","M58.5,19 L58.5,40 M63.5,19 L63.5,40")
      + col("wide","M52,44 L70,44 M52,53 L70,53"))
open("puff_demo.svg","w").write(f'<svg {NS} width="80mm" height="60mm" viewBox="0 0 80 60">{V4}{body}</svg>')
r=CliRunner().invoke(root,["--json","document","open","--project","/tmp/p81/ev/puff_demo.json","--svg","/tmp/p81/ev/puff_demo.svg"]);assert r.exit_code==0
r=CliRunner().invoke(root,["--json","tools","puff","--project","/tmp/p81/ev/puff_demo.json","--ids","arc,bar,stem,wide"]); print(r.output)
