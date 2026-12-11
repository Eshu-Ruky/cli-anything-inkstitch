import sys
from click.testing import CliRunner
from cli_anything_inkstitch.cli import root
NS='xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4='<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
body=('<rect id="box" x="5" y="5" width="30" height="20" fill="#2e7d32"/>'
      '<path id="col" d="M45,8 L75,8 M45,14 L75,14" fill="none" stroke="#1565c0" stroke-width="0.3" inkstitch:satin_column="True"/>'
      '<circle id="dot" cx="20" cy="15" r="5" fill="#000"/>'
      '<path id="leaf" d="M5,40 C20,30 40,50 75,38" fill="none" stroke="#6d4c41" stroke-width="0.3"/>'
      '<path id="col2" d="M45,22 L75,22 M45,28 L75,28" fill="none" stroke="#c62828" stroke-width="0.3" inkstitch:satin_column="True"/>')
open("tex.svg","w").write(f'<svg {NS} width="80mm" height="50mm" viewBox="0 0 80 50">{V4}{body}</svg>')
def cli(*a):
    r=CliRunner().invoke(root,["--json",*a]); print(r.output[:600]); return r
cli("document","open","--project","/tmp/p85/tex.json","--svg","/tmp/p85/tex.svg")
cli("tools","carve","--project","/tmp/p85/tex.json","--ids","box","--emboss","dot","--angle","45","--spacing-mm","3")
cli("tools","carve","--project","/tmp/p85/tex.json","--ids","col","--angle","0","--spacing-mm","1.5")
cli("tools","hand-stitch","--project","/tmp/p85/tex.json","--ids","leaf,col2")
